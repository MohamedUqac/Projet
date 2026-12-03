"""
obstacle.py - L'obstacle du Lab 1 (planif.world) vu depuis le Projet.

Le Projet ne recopie aucun obstacle : il lit les cellules occupees du World du Lab 1
(planif_config.json, obstacle_initial) et les convertit en rectangle turtlesim avec
l'echelle  canvas_width / largeur_cellules  (meme conversion que Devoir2/grille_view.py).
"""

from __future__ import annotations

import math
from typing import Any

Rectangle = tuple[float, float, float, float]  # xmin, ymin, xmax, ymax (unites turtlesim)


def rectangle_turtlesim(monde: Any, canvas_width: float) -> Rectangle | None:
    """Rectangle englobant les cellules occupees, en unites turtlesim ; None si aucun obstacle."""
    cellules = monde.cellules_obstacle()
    if not cellules:
        return None
    echelle = float(canvas_width) / monde.largeur_cellules
    colonnes = [c[0] for c in cellules]
    lignes = [c[1] for c in cellules]
    return (min(colonnes) * echelle, min(lignes) * echelle,
            (max(colonnes) + 1) * echelle, (max(lignes) + 1) * echelle)


def distance_au_rectangle(x: float, y: float, rect: Rectangle) -> float:
    """Distance du point (x, y) au rectangle (0 si le point est dedans)."""
    xmin, ymin, xmax, ymax = rect
    dx = max(xmin - x, 0.0, x - xmax)
    dy = max(ymin - y, 0.0, y - ymax)
    return math.hypot(dx, dy)


def bloque(x: float, y: float, theta: float, linear_x: float, rect: Rectangle | None,
           marge: float, horizon_s: float, angular_z: float = 0.0, pas: int = 5) -> bool:
    """
    Vrai si le mouvement a (linear_x, angular_z) pendant `horizon_s` rapproche la tortue de
    l'obstacle et la met a moins de `marge` de lui. Le mouvement est simule en `pas` petits
    pas (la rotation est donc prise en compte : une courbe ne contourne pas l'arret).
    S'eloigner ou tourner sur place reste permis, ce qui permet de se degager.
    """
    if rect is None or linear_x == 0.0:
        return False
    avant = distance_au_rectangle(x, y, rect)
    dt = horizon_s / pas
    px, py, cap = x, y, theta
    for _ in range(pas):
        px += linear_x * math.cos(cap) * dt
        py += linear_x * math.sin(cap) * dt
        cap += angular_z * dt
        apres = distance_au_rectangle(px, py, rect)
        if apres < marge and apres < avant:
            return True
    return False
