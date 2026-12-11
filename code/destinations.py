"""
Destinations nommees du Projet : « va a A », « avance C ».

Les points sont des cellules (colonne, ligne) de la grille du Lab 1. La phrase est
reconnue ici, sans passer par le modele de langage : plus rapide et deterministe.
Le fil vocal depose le nom du point dans une boite aux lettres ; la boucle principale
le recupere, planifie le chemin (obstacle gonfle) et le suit.
"""
from __future__ import annotations

import queue
import re
import unicodedata
from typing import Any, Callable

from contournement import gonfler_obstacle

# Cellules (colonne, ligne) de la grille 64x64 du Lab 1. A est derriere l'obstacle
# (cellules 31..33), pour que le contournement se voie.
POINTS_NOMMES: dict[str, tuple[int, int]] = {
    "A": (55, 55),
    "B": (10, 50),
    "C": (50, 10),
}

VERBES = {"va", "vas", "aller", "allez", "avance", "avancer", "rejoins",
          "rejoindre", "direction", "vers", "point"}

PREFIXE_ACTION = "aller au point "

_boite: "queue.SimpleQueue[str]" = queue.SimpleQueue()


def _mots(texte: str) -> list[str]:
    sans_accent = "".join(c for c in unicodedata.normalize("NFD", texte)
                          if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", sans_accent.lower())


def reconnaitre_destination(texte: str) -> str | None:
    """Nom du point vise (« A »), ou None. Le DERNIER mot doit etre un point, et un
    verbe de deplacement doit le preceder : « tourne a gauche » n'est pas une destination."""
    mots = _mots(texte or "")
    if len(mots) < 2 or mots[-1].upper() not in POINTS_NOMMES:
        return None
    return mots[-1].upper() if any(m in VERBES for m in mots[:-1]) else None


def plan_destination(point: str):
    """Plan a une etape factice qui porte la destination dans le dialogue du Devoir 2
    (vitesses nulles : l'execution est faite par la boucle principale)."""
    from state_machine import Action, Plan
    return Plan((Action(nom=f"{PREFIXE_ACTION}{point}", linear=0.0, angular=0.0,
                        duree_s=0.0),))


def demander_destination(point: str) -> None:
    _boite.put(point)


def destination_en_attente() -> str | None:
    try:
        return _boite.get_nowait()
    except queue.Empty:
        return None


def cible_turtlesim(point: str, monde: Any, echelle: float) -> tuple[float, float]:
    """Centre de la cellule du point, en unites turtlesim."""
    cx, cy = monde.vers_unites(POINTS_NOMMES[point])
    return (cx * echelle, cy * echelle)


def planifier_vers(x: float, y: float, cible: tuple[float, float], marge: float,
                   echelle: float, monde: Any, nom_planificateur: str,
                   planifier_chemin: Callable[..., list[tuple[float, float]]]
                   ) -> list[tuple[float, float]] | None:
    """Chemin (unites turtlesim) de (x, y) a `cible` en contournant l'obstacle gonfle,
    ou None. `monde` doit etre un World NEUF : il est modifie."""
    gonfler_obstacle(monde, int(marge / echelle))
    depart = monde.vers_cellule((x / echelle, y / echelle))
    if monde.est_occupee(depart):
        monde.definir_occupation([depart], False)   # deja dans la marge
    try:
        points = planifier_chemin((x / echelle, y / echelle),
                                  (cible[0] / echelle, cible[1] / echelle),
                                  monde, nom_planificateur)
    except (KeyError, ValueError):
        return None
    return [(px * echelle, py * echelle) for px, py in points]
