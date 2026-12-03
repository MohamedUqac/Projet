"""
scene_turtlesim.py - Prepare la scene turtlesim : place la tortue, efface la trace, dessine l'obstacle du Lab 1.

Turtlesim n'a aucune API de dessin : seul le crayon d'une tortue allume des pixels. On
fait donc apparaitre une tortue auxiliaire 'dessin', qui remplit en noir le rectangle de
l'obstacle (lu dans le World du Lab 1, converti par obstacle.rectangle_turtlesim), puis
on la supprime. C'est un trace visuel : la logique d'arret est dans obstacle.py.

Appele automatiquement par projet_turtle.py avec le backend ROS ; utilisable aussi seul :
    python code/dessiner_obstacle.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(_ICI))
sys.path.insert(0, str(_ICI.parent.parent / "Lab1" / "code"))

PIXELS_FENETRE = 500.0   # la fenetre turtlesim fait 500 x 500 pixels
EPAISSEUR_PX = 4         # epaisseur du crayon, en pixels
NOM = "dessin"


def _appeler(rclpy, noeud, client, requete):
    if not client.wait_for_service(timeout_sec=5.0):
        raise RuntimeError(f"service {client.srv_name} introuvable : turtlesim tourne-t-il ?")
    futur = client.call_async(requete)
    rclpy.spin_until_future_complete(noeud, futur, timeout_sec=5.0)
    return futur.result()


def dessiner(rect, canvas: float, noeud) -> None:
    """Remplit `rect` (unites turtlesim) en noir avec la tortue auxiliaire, puis la supprime."""
    import rclpy
    from turtlesim.srv import Kill, SetPen, Spawn, TeleportAbsolute

    xmin, ymin, xmax, ymax = rect
    u = canvas / PIXELS_FENETRE            # unites turtlesim par pixel
    demi = EPAISSEUR_PX * u / 2.0
    x0, x1 = xmin + demi, xmax - demi
    lignes_y = []
    y = ymin + demi
    while y < ymax - demi:
        lignes_y.append(y)
        y += (EPAISSEUR_PX - 1) * u         # 1 pixel de recouvrement entre lignes
    lignes_y.append(ymax - demi)

    _appeler(rclpy, noeud, noeud.create_client(Spawn, "/spawn"),
             Spawn.Request(x=x0, y=lignes_y[0], theta=0.0, name=NOM))
    _appeler(rclpy, noeud, noeud.create_client(SetPen, f"/{NOM}/set_pen"),
             SetPen.Request(r=0, g=0, b=0, width=EPAISSEUR_PX, off=0))
    aller = noeud.create_client(TeleportAbsolute, f"/{NOM}/teleport_absolute")
    x_courant = x0
    for y in lignes_y:
        _appeler(rclpy, noeud, aller, TeleportAbsolute.Request(x=x_courant, y=y, theta=0.0))
        x_courant = x1 if x_courant == x0 else x0
        _appeler(rclpy, noeud, aller, TeleportAbsolute.Request(x=x_courant, y=y, theta=0.0))
    _appeler(rclpy, noeud, noeud.create_client(Kill, "/kill"), Kill.Request(name=NOM))


def dessiner_si_ros(rect, canvas: float) -> bool:
    """
    Dessine l'obstacle si ROS est deja initialise dans ce processus (backend ros2).
    Ne leve jamais : un echec est signale et le programme continue. Rend vrai si dessine.
    """
    try:
        import rclpy
    except ImportError:
        return False
    if rect is None or not rclpy.ok():
        return False
    noeud = rclpy.create_node("dessiner_obstacle")
    try:
        dessiner(rect, canvas, noeud)
        return True
    except Exception as exc:  # noqa: BLE001 - purement visuel, ne doit pas arreter le Projet
        print(f"[robot] obstacle non dessine dans turtlesim : {exc}", flush=True)
        return False
    finally:
        noeud.destroy_node()


def _executer(action) -> bool:
    """Execute `action(rclpy, noeud)` si ROS est initialise ici. Ne leve jamais."""
    try:
        import rclpy
    except ImportError:
        return False
    if not rclpy.ok():
        return False
    noeud = rclpy.create_node("scene_turtlesim")
    try:
        action(rclpy, noeud)
        return True
    except Exception as exc:  # noqa: BLE001 - la scene est visuelle, le Projet continue
        print(f"[robot] scene turtlesim : {exc}", flush=True)
        return False
    finally:
        noeud.destroy_node()


def effacer_si_ros() -> bool:
    """Efface la trace des tortues (service /clear)."""
    def action(rclpy, noeud):
        from std_srvs.srv import Empty
        _appeler(rclpy, noeud, noeud.create_client(Empty, "/clear"), Empty.Request())
    return _executer(action)


def placer_si_ros(x: float, y: float, theta: float, nom: str = "turtle1") -> bool:
    """Place la tortue `nom` en (x, y, theta). Le crayon trace un trait : appeler /clear apres."""
    def action(rclpy, noeud):
        from turtlesim.srv import TeleportAbsolute
        client = noeud.create_client(TeleportAbsolute, f"/{nom}/teleport_absolute")
        _appeler(rclpy, noeud, client,
                 TeleportAbsolute.Request(x=float(x), y=float(y), theta=float(theta)))
    return _executer(action)


def main() -> int:
    import rclpy
    from ihr_ros import config
    from planif.world import World
    from obstacle import rectangle_turtlesim

    canvas = float(config.section("turtlesim")["canvas_width"])
    rect = rectangle_turtlesim(World(), canvas)
    if rect is None:
        print("Aucun obstacle a dessiner.")
        return 0
    rclpy.init()
    try:
        if dessiner_si_ros(rect, canvas):
            print(f"Obstacle dessine : x {rect[0]:.3f} a {rect[2]:.3f}, y {rect[1]:.3f} a {rect[3]:.3f}")
    finally:
        rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
