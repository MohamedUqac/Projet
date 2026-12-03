"""
deliberation.py - Deliberation par AXE entre les commandes valides du Projet.

arbiter.py retient UNE commande (priorite puis recence) et ses tests fournis figent ce
comportement. Au-dessus de lui, ce module combine les commandes AXE PAR AXE :

  - URGENCE : arret total, devant tout.
  - OBJET : modalite faible ; elle cede des qu'une commande de geste ou de voix existe.
  - Geste et voix se combinent : l'axe lineaire (avancer / reculer) et l'axe angulaire
    (tourner) sont decides separement, sur les composantes NON nulles.
  - Sur un meme axe : meme sens -> la plus recente ; sens opposes -> ARRET de cet axe
    (securite) tant que le conflit dure.
  - Une commande nulle plus recente que toute commande de mouvement = arret explicite.
  - Aucune commande valide -> arret.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from ihr_ros.backends.base import Twist

MODALITE_FAIBLE = "objet"


@dataclass(frozen=True)
class Deliberation:
    """Decision finale : la consigne, pourquoi, et les axes en conflit."""

    twist: Twist
    motif: str
    conflits: tuple[str, ...] = ()


def _axe(commandes: list, composante: Callable) -> tuple[float, bool, str]:
    """(valeur, conflit, auteur) pour un axe, sur les composantes non nulles."""
    non_nulles = [(c, composante(c)) for c in commandes if composante(c) != 0.0]
    if not non_nulles:
        return 0.0, False, ""
    if len({valeur > 0 for _, valeur in non_nulles}) > 1:
        return 0.0, True, ""
    commande, valeur = max(non_nulles, key=lambda cv: cv[0].instant)
    return valeur, False, commande.modalite


def deliberer(commandes: Iterable, modalite_faible: str = MODALITE_FAIBLE) -> Deliberation:
    """Combine les commandes VALIDES (voir Arbitre.valides) en une seule consigne."""
    commandes = list(commandes)
    if not commandes:
        return Deliberation(Twist(0.0, 0.0), "sans commande valide")

    urgentes = [c for c in commandes if c.urgence]
    if urgentes:
        return Deliberation(Twist(0.0, 0.0), f"URGENCE : {urgentes[0].motif}")

    humaines = [c for c in commandes if c.modalite != modalite_faible]
    if not humaines:
        faible = max(commandes, key=lambda c: c.instant)
        return Deliberation(faible.twist, f"{faible.modalite} seul : {faible.motif}")

    recente = max(humaines, key=lambda c: c.instant)
    if recente.twist.linear_x == 0.0 and recente.twist.angular_z == 0.0:
        return Deliberation(Twist(0.0, 0.0), f"arret explicite ({recente.modalite})")

    lineaire, conflit_l, auteur_l = _axe(humaines, lambda c: c.twist.linear_x)
    angulaire, conflit_a, auteur_a = _axe(humaines, lambda c: c.twist.angular_z)
    conflits = tuple(n for n, flag in (("lineaire", conflit_l), ("angulaire", conflit_a)) if flag)
    parties = []
    if auteur_l:
        parties.append(f"lineaire <- {auteur_l}")
    if auteur_a:
        parties.append(f"angulaire <- {auteur_a}")
    if conflits:
        parties.append("CONFLIT " + "+".join(conflits) + " : arret de l'axe")
    return Deliberation(Twist(lineaire, angulaire), " ; ".join(parties) or "aucun mouvement", conflits)
