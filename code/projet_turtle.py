"""
projet_turtle.py - Projet de session : commander la tortue par objet, geste et voix.

Integration des trois travaux du cours :

    Lab1     -> socle ihr_ros : configuration, geometrie, dorsale ROS2 ou substitut
    Devoir 1 -> thumb_detector, reutilise tel quel pour les gestes
    Devoir 2 -> llm_interpreter et state_machine, reutilises pour la voix
    Projet   -> YOLO, asservissement, et surtout l'ARBITRAGE entre les trois

Ce que le Projet ajoute aux rendus etudiants
---------------------------------------------
Les trois rendus melangeaient deux modalites au plus, par un `if/elif` implicite.
Ici, les modalites sont trois, elles sont declarees dans la configuration avec leur
priorite et leur duree de validite, l'arbitrage est visible a l'ecran, et un geste
d'arret d'urgence l'emporte sur tout.

La voix tourne dans un FIL SEPARE. C'est necessaire : la reconnaissance vocale bloque
plusieurs secondes, et la mettre dans la boucle video gelerait l'image et le suivi
d'objet. Le fil ne commande jamais la tortue directement, il depose une commande
horodatee dans l'arbitre, qui reste seul a decider.

Usage :
    python Projet/code/projet_turtle.py
    python Projet/code/projet_turtle.py --classes banana fork
    python Projet/code/projet_turtle.py --no-voice --backend sim
    python Projet/code/projet_turtle.py --headless --max-frames 60 --json
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

_ICI = Path(__file__).resolve().parent
_RACINE = _ICI.parent.parent
sys.path.insert(0, str(_ICI))
sys.path.insert(0, str(_RACINE / "Devoir1" / "code"))
sys.path.insert(0, str(_RACINE / "Devoir2" / "code"))
sys.path.insert(0, str(_RACINE / "Lab1" / "code"))

from ihr_ros import config  # noqa: E402
from ihr_ros.backends.base import Twist  # noqa: E402
from ihr_ros.hands import HandTracker, hand_connections  # noqa: E402
from ihr_ros.overlay import AMBER, CYAN, GREEN, RED, WHITE, draw_box, draw_hand, draw_lines, put_text  # noqa: E402
from ihr_ros.turtle_io import open_turtle  # noqa: E402

import gesture_commands  # noqa: E402
from arbiter import Arbitre, Commande, JournalArbitrage  # noqa: E402
from deliberation import deliberer  # noqa: E402
from scene_turtlesim import dessiner_si_ros, effacer_si_ros, placer_si_ros  # noqa: E402
from navigator import LisseurCible, calculer_consigne  # noqa: E402
from obstacle import bloque, distance_au_rectangle, rectangle_turtlesim  # noqa: E402
from planif.world import World, load_config as charger_config_planif  # noqa: E402
from grille_projet import VueGrilleProjet  # noqa: E402
from contournement import Contournement, planifier_contournement, planifier_mission  # noqa: E402
from destinations import (  # noqa: E402
    PREFIXE_ACTION, cible_turtlesim, demander_destination, destination_en_attente,
    plan_destination, planifier_vers, reconnaitre_destination)
from chemin_sans_nav2 import planifier_chemin  # noqa: E402
from object_tracker import ObjectTracker  # noqa: E402


def configure_streams() -> None:
    """Forcer utf-8 sur stdout et stderr, sans jamais lever (console cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            try:
                reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


class FilVocal(threading.Thread):
    """
    Modalite vocale, dans son propre fil.

    Reutilise le Devoir 2 sans le modifier. Le fil ne touche JAMAIS a la tortue : il
    depose une commande horodatee dans l'arbitre. Une modalite qui commanderait
    directement court-circuiterait l'arbitrage et l'arret d'urgence.
    """

    def __init__(self, arbitre: Arbitre, settings: dict[str, Any],
                 entree: Any):
        super().__init__(name="ihr-voix", daemon=True)
        self._arbitre = arbitre
        self._cfg = settings
        self._entree = entree
        self._stop = threading.Event()
        self.erreur: str = ""
        self.commandes_emises: list[str] = []

    @staticmethod
    def _dire(transition: Any) -> Any:
        """Afficher le message du dialogue : le fil vocal ne disait rien du tout."""
        if transition.message:
            print(f"[robot] {transition.message}", flush=True)
        return transition

    def demander_arret(self) -> None:
        """Demander l'arret du fil. Il se termine apres l'ecoute en cours."""
        self._stop.set()

    def run(self) -> None:  # pragma: no cover - teste par ses parties, pas en fil
        try:
            from llm_interpreter import LlmInterpreter
            from state_machine import Etat, MachineDialogue

            entree = self._entree
            interprete = LlmInterpreter(self._cfg)
            machine = MachineDialogue(
                mots_accord=self._cfg["affirmative_words"],
                mots_refus=self._cfg["negative_words"],
                mots_sortie=self._cfg["quit_words"],
                confirmer_plan=False,
            )

            while not self._stop.is_set() and machine.etat is not Etat.ARRET:
                etat = machine.etat
                if etat is Etat.ECOUTE:
                    self._dire(machine.entendu(entree.ecouter("Commande ?")))
                elif etat in (Etat.CONFIRMATION_COMMANDE, Etat.CONFIRMATION_ACTION):
                    self._dire(machine.repondu(entree.ecouter("oui ou non ?")))
                elif etat is Etat.INTERPRETATION:
                    point = reconnaitre_destination(machine.commande)
                    if point is not None:
                        self._dire(machine.interprete(plan_destination(point)))
                        continue
                    resultat = interprete.interpreter(machine.commande)
                    if resultat.ok:
                        self._dire(machine.interprete(resultat.plan))
                    else:
                        self._dire(machine.echec_interpretation(resultat.erreur))
                elif etat is Etat.EXECUTION:
                    # Chaque etape dure `duree_s` (angle ou distance demandes),
                    # puis un arret explicite : sans lui la commande resterait
                    # valable toute la validite de la voix et le robot depasserait.
                    for action in machine.plan.etapes:
                        if action.nom.startswith(PREFIXE_ACTION):
                            demander_destination(action.nom[len(PREFIXE_ACTION):])
                            self.commandes_emises.append(action.nom)
                            continue
                        fin = time.monotonic() + max(float(action.duree_s), 0.0)
                        while not self._stop.is_set():
                            self._arbitre.soumettre(Commande(
                                modalite="voix",
                                twist=Twist(action.linear, action.angular),
                                instant=time.monotonic(),
                                motif=f"commande vocale « {action.nom} »",
                            ))
                            reste = fin - time.monotonic()
                            if reste <= 0.0:
                                break
                            self._stop.wait(min(0.2, reste))
                        self._arbitre.soumettre(Commande(
                            modalite="voix",
                            twist=Twist(0.0, 0.0),
                            instant=time.monotonic(),
                            motif=f"fin de « {action.nom} »",
                        ))
                        self.commandes_emises.append(action.nom)
                    self._dire(machine.execute())
            entree.close()
        except Exception as exc:
            self.erreur = f"{type(exc).__name__}: {exc}"


def construire_lignes(arbitrage, geste, detection, consigne, fps: float,
                      pose) -> list[tuple[str, tuple[int, int, int]]]:
    """
    --------------------------------------------------------------------------
    Purpose:
        Composer l'affichage tete haute. La modalite retenue ET les modalites
        ecartees y figurent : c'est ce que le rendu Projet2 ne montrait pas, et
        c'est ce qui rend l'arbitrage comprehensible pendant la demonstration.

    Inputs:
        arbitrage (Arbitrage): decision de l'arbitre
        geste (Geste | None): geste reconnu sur la trame
        detection (Detection | None): objet suivi sur la trame
        consigne (Consigne | None): consigne de navigation
        fps (float): cadence mesuree
        pose (Pose): pose courante de la tortue

    Outputs:
        lignes (list): couples (texte, couleur BGR)
    --------------------------------------------------------------------------
    """
    couleur = RED if arbitrage.modalite == "aucune" else GREEN
    if geste is not None and geste.urgence:
        couleur = RED

    lignes = [
        (f"arbitrage : {arbitrage.describe()}", couleur),
        (f"tortue    : x={pose.x:5.2f} y={pose.y:5.2f} th={pose.theta:+6.3f}   "
         f"{fps:4.1f} ips", WHITE),
    ]
    lignes.append((f"geste     : {geste.describe() if geste else 'aucun'}",
                   CYAN if geste else WHITE))
    lignes.append((f"objet     : {detection.describe() if detection else 'aucun'}",
                   AMBER if detection else WHITE))
    if consigne is not None:
        lignes.append((f"navigation: {consigne.describe()}", WHITE))
    return lignes


def run(args: argparse.Namespace) -> dict[str, Any]:
    """
    --------------------------------------------------------------------------
    Purpose:
        Boucle principale du Projet : percevoir, arbitrer, commander, afficher.

    Inputs:
        args (Namespace): arguments de la ligne de commande

    Outputs:
        resume (dict): trames, cadence, journal d'arbitrage, modalites vues
    --------------------------------------------------------------------------
    """
    import cv2

    devoir1_cfg = config.section("devoir1")
    devoir2_cfg = config.section("devoir2")
    projet_cfg = config.section("projet")
    camera_cfg = config.section("camera")

    # --- perception ------------------------------------------------------------
    source: str | int = args.source if args.source else int(
        args.camera_index if args.camera_index is not None else camera_cfg["index"]
    )
    capture = cv2.VideoCapture(source)
    if isinstance(source, int):
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, int(camera_cfg["frame_width"]))
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, int(camera_cfg["frame_height"]))
    if not capture.isOpened():
        raise SystemExit(
            f"ERREUR : source '{source}' impossible a ouvrir. "
            "Verifier avec : python Lab1/code/check_env.py --camera"
        )

    if args.classes:
        classes = [str(c) for c in args.classes]
    elif args.toutes_classes:
        classes = [str(projet_cfg["target_class"])] + [
            str(c) for c in projet_cfg["fallback_classes"]
        ]
    else:
        classes = [str(projet_cfg["target_class"])]

    tracker_mains = HandTracker(
        max_hands=int(devoir1_cfg["max_num_hands"]),
        min_detection_confidence=float(devoir1_cfg["min_detection_confidence"]),
        min_tracking_confidence=float(devoir1_cfg["min_tracking_confidence"]),
    )
    tracker_objets = ObjectTracker(projet_cfg, classes=classes)
    connexions = hand_connections()

    # --- decision --------------------------------------------------------------
    arbitre = Arbitre(projet_cfg)
    journal = JournalArbitrage()
    lisseur = LisseurCible(projet_cfg)

    turtle = open_turtle(args.backend, node_name="projet_turtle",
                         with_window=not args.no_window)

    fil_voix: FilVocal | None = None
    entree_vocale = None
    if not args.no_voice:
        from voice import ouvrir_entree
        # La fenetre de saisie (tkinter) doit etre creee ET animee par le fil principal.
        entree_vocale = ouvrir_entree(args.input or "clavier", devoir2_cfg, args.phrases)
        fil_voix = FilVocal(arbitre, devoir2_cfg, entree_vocale)
        fil_voix.start()

    print(f"Projet - classes suivies : {', '.join(classes)}")
    print(f"Modalites (priorite decroissante) : {', '.join(arbitre.modalites)}")
    print(f"Voix : {'active' if fil_voix else 'desactivee'}")

    quit_keys = {int(code) for code in devoir1_cfg["quit_key_codes"]}
    frames = 0
    started = time.monotonic()
    fps = 0.0
    dernier_arbitrage = None
    rect_obstacle = rectangle_turtlesim(
        World(), float(config.section("turtlesim")["canvas_width"]))
    marge_obstacle = float(projet_cfg.get("marge_obstacle", 0.6))
    horizon_obstacle = float(projet_cfg.get("horizon_obstacle_s", 0.3))
    obstacle_signale = False
    print(f"Obstacle Lab1 (unites turtlesim xmin,ymin,xmax,ymax) : {rect_obstacle}")
    canvas_turtlesim = float(config.section("turtlesim")["canvas_width"])
    echelle_grille = canvas_turtlesim / World().largeur_cellules
    planificateur = str(projet_cfg.get("planificateur_defaut", "theta_star"))
    patience_contour = float(projet_cfg.get("contournement_patience_s", 0.5))
    contour = None
    dernier_avant = time.monotonic()
    dernier_debug = 0.0
    derniere_deliberation = ""
    vue_grille = None
    if not args.headless and not getattr(args, "no_grille", False):
        vue_grille = VueGrilleProjet(
            World(), charger_config_planif()["affichage"], canvas_turtlesim,
            marge_obstacle)
        vue_grille.construire()
    mission = None
    # La tortue demarre toujours au depart du Lab 1, hors de l'obstacle.
    if projet_cfg.get("placer_au_depart", True) or getattr(args, "mission_lab1", False):
        import math
        mission = planifier_mission(World(), echelle_grille, marge_obstacle,
                                    planificateur, planifier_chemin)
        if mission is not None:
            premier, depart_m = mission[0][0], mission[1]
            placer_si_ros(depart_m[0], depart_m[1],
                          math.atan2(premier[1] - depart_m[1], premier[0] - depart_m[0]))
    effacer_si_ros()
    if dessiner_si_ros(rect_obstacle, canvas_turtlesim):
        print("[robot] obstacle du Lab 1 dessine dans turtlesim", flush=True)
    if getattr(args, "mission_lab1", False):
        if mission is None:
            print("[robot] mission Lab1 : aucun chemin entre le depart et le but", flush=True)
        else:
            chemin_m, depart_m, but_m = mission
            contour = Contournement(chemin_m, autonome=True)
            print(f"[robot] mission Lab1 : {len(chemin_m)} points, de "
                  f"({depart_m[0]:.2f}, {depart_m[1]:.2f}) a ({but_m[0]:.2f}, {but_m[1]:.2f})",
                  flush=True)
            if vue_grille is not None:
                vue_grille.afficher_plan(depart_m, but_m, chemin_m)

    try:
        while True:
            affichage = getattr(entree_vocale, "affichage", None)
            if affichage is not None:
                affichage.pump()
            ok, frame = capture.read()
            if not ok or frame is None:
                if args.source:
                    break
                continue
            if bool(camera_cfg["flip_horizontal"]) and not args.source:
                frame = cv2.flip(frame, 1)

            maintenant = time.monotonic()
            height, width = frame.shape[:2]

            # --- modalite GESTE ------------------------------------------------
            mains = tracker_mains.process(frame)
            geste = gesture_commands.reconnaitre(
                [m.landmarks for m in mains], width, height, devoir1_cfg, projet_cfg
            )
            if geste is not None:
                arbitre.soumettre(Commande(
                    modalite="geste", twist=geste.twist, instant=maintenant,
                    motif=geste.describe(), urgence=geste.urgence,
                ))
            else:
                arbitre.retirer("geste")

            # --- modalite OBJET ------------------------------------------------
            detection = tracker_objets.suivre(frame)
            consigne = None
            if detection is not None:
                cible = lisseur.mettre_a_jour(detection.centre_turtlesim)
                turtle.spin_once(0.0)
                consigne = calculer_consigne(turtle.pose(), cible, projet_cfg)
                arbitre.soumettre(Commande(
                    modalite="objet", twist=consigne.twist, instant=maintenant,
                    motif=f"{detection.classe} -> {consigne.phase}",
                ))
            else:
                lisseur.reset()
                arbitre.retirer("objet")

            # --- arbitrage et commande -----------------------------------------
            # Horodatage RELU ici, et non celui pris en haut de la trame : entre les
            # deux, MediaPipe et YOLO ont consomme plusieurs dizaines de
            # millisecondes, pendant lesquelles le fil vocal a pu deposer une
            # commande. Arbitrer avec un instant perime la ferait paraitre venue du
            # futur. C'est la moitie applicative du defaut mesure le 2026-09-18,
            # l'autre moitie etant corrigee dans arbiter.arbitrer.
            instant_decision = time.monotonic()
            arbitrage = arbitre.arbitrer(instant_decision)
            dernier_arbitrage = arbitrage
            if journal.observer(instant_decision, arbitrage):
                print(f"[arbitrage] {arbitrage.describe()}")

            valides, _ = arbitre.valides(instant_decision)
            decision = deliberer(valides)
            if decision.motif != derniere_deliberation:
                derniere_deliberation = decision.motif
                print(f"[robot] delib : {decision.motif}", flush=True)
            lineaire = decision.twist.linear_x
            angulaire = decision.twist.angular_z
            pose_actuelle = turtle.pose()
            point_demande = destination_en_attente()
            if point_demande is not None:
                cible = cible_turtlesim(point_demande, World(), echelle_grille)
                chemin_d = planifier_vers(
                    pose_actuelle.x, pose_actuelle.y, cible, marge_obstacle,
                    echelle_grille, World(), planificateur, planifier_chemin)
                if chemin_d:
                    contour = Contournement(chemin_d, autonome=True)
                    print(f"[robot] je vais au point {point_demande} : "
                          f"{len(chemin_d)} points de passage", flush=True)
                    if vue_grille is not None:
                        vue_grille.afficher_plan((pose_actuelle.x, pose_actuelle.y),
                                                 cible, chemin_d)
                else:
                    print(f"[robot] point {point_demande} : aucun chemin possible", flush=True)
            if lineaire > 0.0:
                dernier_avant = time.monotonic()
            if contour is not None:
                if ("URGENCE" in arbitrage.describe()
                        or (not contour.autonome
                            and time.monotonic() - dernier_avant > patience_contour)):
                    print(f"[robot] contournement annule : {arbitrage.describe()}", flush=True)
                    contour = None
                else:
                    twist_c = contour.suivre(pose_actuelle, projet_cfg, calculer_consigne)
                    if twist_c is None:
                        print("[robot] contournement termine", flush=True)
                        contour = None
                    else:
                        lineaire, angulaire = twist_c.linear_x, twist_c.angular_z
            elif bloque(pose_actuelle.x, pose_actuelle.y, pose_actuelle.theta, lineaire,
                        rect_obstacle, marge_obstacle, horizon_obstacle,
                        angular_z=angulaire):
                chemin_c = planifier_contournement(
                    pose_actuelle.x, pose_actuelle.y, pose_actuelle.theta, rect_obstacle,
                    marge_obstacle, canvas_turtlesim, World(), echelle_grille,
                    planificateur, planifier_chemin)
                if chemin_c:
                    contour = Contournement(chemin_c, cap_final=pose_actuelle.theta)
                    if vue_grille is not None:
                        vue_grille.afficher_plan((pose_actuelle.x, pose_actuelle.y),
                                                 chemin_c[-1], chemin_c)
                    print("[robot] obstacle devant, je le contourne", flush=True)
                elif not obstacle_signale:
                    print("[robot] obstacle devant, contournement impossible : arret",
                          flush=True)
                    obstacle_signale = True
                lineaire = 0.0
            else:
                obstacle_signale = False
            turtle.drive(linear=lineaire, angular=angulaire)
            dist_obstacle = (distance_au_rectangle(pose_actuelle.x, pose_actuelle.y,
                                                   rect_obstacle)
                             if rect_obstacle else 99.0)
            if ((contour is not None or dist_obstacle < 0.9)
                    and time.monotonic() - dernier_debug > 0.25):
                dernier_debug = time.monotonic()
                print(f"[debug] x={pose_actuelle.x:.2f} y={pose_actuelle.y:.2f} "
                      f"th={pose_actuelle.theta:+.2f} dist={dist_obstacle:.2f} "
                      f"contour={'oui' if contour is not None else 'non'} "
                      f"lin={lineaire:+.2f} ang={angulaire:+.2f} "
                      f"arb={arbitrage.modalite}", flush=True)
            if vue_grille is not None:
                vue_grille.maj_tortue(pose_actuelle.x, pose_actuelle.y)
                vue_grille.pomper()
            turtle.spin_once(0.0)

            frames += 1
            ecoule = time.monotonic() - started
            if ecoule > 0:
                fps = frames / ecoule

            if not args.headless:
                for main in mains:
                    draw_hand(frame, main.landmarks, connexions)
                if detection is not None:
                    x1, y1, x2, y2 = detection.boite
                    draw_box(frame, x1, y1, x2, y2,
                             f"{detection.classe} {detection.confiance:.2f}")
                draw_lines(frame, construire_lignes(arbitrage, geste, detection,
                                                    consigne, fps, turtle.pose()))
                put_text(frame, "q / Echap : quitter", (12, height - 14), WHITE, 0.45, 1)
                cv2.imshow("Projet - objet, geste et voix", frame)
                if (cv2.waitKey(1) & 0xFF) in quit_keys:
                    break

            if args.max_frames and frames >= args.max_frames:
                break
    finally:
        if fil_voix is not None:
            fil_voix.demander_arret()
        if vue_grille is not None:
            vue_grille.fermer()
        tracker_mains.close()
        capture.release()
        if not args.headless:
            cv2.destroyAllWindows()
        turtle.close()

    return {
        "trames": frames,
        "ips": round(fps, 2),
        "classes_suivies": classes,
        "modalites_declarees": list(arbitre.modalites),
        "derniere_modalite": dernier_arbitrage.modalite if dernier_arbitrage else "aucune",
        "journal_arbitrage": [(round(t - started, 2), m, r) for t, m, r in journal.entrees],
        "commandes_vocales": fil_voix.commandes_emises if fil_voix else [],
        "erreur_fil_vocal": fil_voix.erreur if fil_voix else "",
    }


def main(argv: list[str] | None = None) -> int:
    configure_streams()
    parser = argparse.ArgumentParser(
        description="Projet - commander la tortue par objet, geste et voix."
    )
    parser.add_argument("--camera-index", type=int, default=None)
    parser.add_argument("--source", default=None, help="fichier video au lieu de la camera")
    parser.add_argument("--classes", nargs="*", default=None,
                        help="classes YOLO suivies (defaut : projet.target_class)")
    parser.add_argument("--toutes-classes", action="store_true",
                        help="suivre aussi les classes de repli de la configuration")
    parser.add_argument("--backend", default=None, choices=["ros2", "sim", "auto"])
    parser.add_argument("--no-window", action="store_true",
                        help="ne pas ouvrir la fenetre du substitut de tortue")
    parser.add_argument("--mission-lab1", action="store_true",
                        help="aller du depart au but du Lab 1 en contournant l'obstacle (Theta*)")
    parser.add_argument("--no-grille", action="store_true",
                        help="ne pas afficher la grille du Lab 1")
    parser.add_argument("--no-voice", action="store_true",
                        help="desactiver la modalite vocale")
    parser.add_argument("--input", default=None,
                        choices=["micro", "clavier", "script", "auto"],
                        help="source des phrases pour la modalite vocale")
    parser.add_argument("--phrases", nargs="*", default=None,
                        help="phrases du mode script de la modalite vocale")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    resume = run(args)

    if args.json:
        print(json.dumps(resume, indent=2, ensure_ascii=False))
    else:
        print(f"\n{resume['trames']} trames, {resume['ips']} ips, "
              f"derniere modalite : {resume['derniere_modalite']}")
        for instant, modalite, motif in resume["journal_arbitrage"]:
            print(f"  {instant:6.2f}s  {modalite:8s} {motif}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
