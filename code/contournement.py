"""
contournement.py - Contourner l'obstacle du Lab 1 avec Theta*, comme au Lab 1.

Quand la tortue arrive pres de l'obstacle en avancant, au lieu de s'arreter on planifie un
chemin vers un point situe DE L'AUTRE COTE, dans la direction ou elle allait. Le
planificateur (planif.thetastar, via chemin_sans_nav2.planifier_chemin) est reutilise sans
modification ; l'obstacle est GONFLE de la marge (en cellules) pour que le chemin reste a
l'ecart. Les chemins sont calcules sur la grille du Lab 1 ; les positions turtlesim s'y
ramenent par  x_grille = x_turtlesim / echelle.
"""

from __future__ import annotations

import math
from typing import Any, Callable

from ihr_ros.backends.base import Twist
from obstacle import Rectangle, distance_au_rectangle


def gonfler_obstacle(monde: Any, rayon_cellules: int) -> None:
    """Marque comme occupees les cellules a moins de `rayon_cellules` de l'obstacle."""
    base = list(monde.cellules_obstacle())
    voisines = {
        (c + dc, l + dl)
        for (c, l) in base
        for dc in range(-rayon_cellules, rayon_cellules + 1)
        for dl in range(-rayon_cellules, rayon_cellules + 1)
        if monde.est_dans_la_grille((c + dc, l + dl))
    }
    monde.definir_occupation(voisines, True)


def point_but(x: float, y: float, theta: float, rect: Rectangle, marge: float,
              canvas: float, pas: float = 0.05) -> tuple[float, float] | None:
    """
    Premier point, sur la droite que suivait la tortue, situe apres l'obstacle : on entre
    dans la zone de marge, puis on en ressort de 0.4. None si un mur arrive avant.
    """
    entre = False
    d = 0.0
    while d <= 2.0 * canvas:
        px = x + d * math.cos(theta)
        py = y + d * math.sin(theta)
        if not (0.3 <= px <= canvas - 0.3 and 0.3 <= py <= canvas - 0.3):
            return None
        dist = distance_au_rectangle(px, py, rect)
        if dist < marge:
            entre = True
        elif entre and dist >= marge + 0.4:
            return (px, py)
        d += pas
    return None


def planifier_contournement(x: float, y: float, theta: float, rect: Rectangle,
                            marge: float, canvas: float, monde: Any, echelle: float,
                            nom_planificateur: str,
                            planifier_chemin: Callable[..., list[tuple[float, float]]]
                            ) -> list[tuple[float, float]] | None:
    """
    Chemin (points de passage en unites turtlesim) qui contourne l'obstacle, ou None si
    aucun contournement n'est possible. `monde` doit etre un World NEUF : il est modifie.
    """
    but = point_but(x, y, theta, rect, marge, canvas)
    if but is None:
        return None
    gonfler_obstacle(monde, int(marge / echelle))
    depart = monde.vers_cellule((x / echelle, y / echelle))
    if monde.est_occupee(depart):
        monde.definir_occupation([depart], False)   # la tortue est deja dans la marge
    try:
        points = planifier_chemin((x / echelle, y / echelle),
                                  (but[0] / echelle, but[1] / echelle),
                                  monde, nom_planificateur)
    except (KeyError, ValueError):
        return None
    return [(px * echelle, py * echelle) for px, py in points]


def _cellule(valeur: Any) -> tuple[int, int]:
    """Cellule (colonne, ligne) a partir d'un tuple ou d'un dict {colonne, ligne}."""
    if isinstance(valeur, dict):
        return (int(valeur["colonne"]), int(valeur["ligne"]))
    return (int(valeur[0]), int(valeur[1]))


def planifier_mission(monde: Any, echelle: float, marge: float, nom_planificateur: str,
                      planifier_chemin: Callable[..., list[tuple[float, float]]]):
    """
    Chemin du DEPART au BUT du Lab 1 (planif_config.json), obstacle gonfle de la marge.
    Rend (chemin, depart, but) en unites turtlesim, ou None si aucun chemin n'existe.
    `monde` doit etre un World NEUF : il est modifie.
    """
    depart, but = _cellule(monde.depart), _cellule(monde.but)
    gonfler_obstacle(monde, int(marge / echelle))
    d, b = monde.vers_unites(depart), monde.vers_unites(but)
    try:
        points = planifier_chemin(d, b, monde, nom_planificateur)
    except (KeyError, ValueError):
        return None
    return ([(x * echelle, y * echelle) for x, y in points],
            (d[0] * echelle, d[1] * echelle), (b[0] * echelle, b[1] * echelle))


class Contournement:
    """Suit un chemin de points de passage, un point apres l'autre."""

    def __init__(self, chemin: list[tuple[float, float]], cap_final: float | None = None,
                 tolerance: float = 0.12, autonome: bool = False):
        self.chemin = list(chemin)
        self.cap_final = cap_final      # cap a retrouver apres le dernier point
        # Tolerance d'arrivee propre au contournement : les points du chemin sont a une
        # cellule (0.17) l'un de l'autre, goal_tolerance (0.5) les sauterait presque tous.
        self.tolerance = tolerance
        self.autonome = autonome        # mission : pas de commande a attendre
        self.index = 0

    @property
    def fini(self) -> bool:
        return self.index >= len(self.chemin)

    def suivre(self, pose: Any, settings: dict[str, Any], calculer: Callable[..., Any]):
        """Twist qui mene au point courant ; None quand tout le chemin est parcouru."""
        while self.index < len(self.chemin):
            consigne = calculer(pose, self.chemin[self.index],
                                {**settings, "goal_tolerance": self.tolerance})
            if consigne.arrivee:
                self.index += 1
                continue
            return consigne.twist
        if self.cap_final is not None:
            erreur = math.atan2(math.sin(self.cap_final - pose.theta),
                                math.cos(self.cap_final - pose.theta))
            if abs(erreur) > 0.05:      # ~3 degres : on tourne sur place
                return Twist(0.0, max(-1.5, min(1.5, 2.0 * erreur)))
        return None
