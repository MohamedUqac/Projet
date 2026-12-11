import pytest

from destinations import (POINTS_NOMMES, cible_turtlesim, demander_destination,
                          destination_en_attente, planifier_vers,
                          reconnaitre_destination)
from obstacle import distance_au_rectangle, rectangle_turtlesim
from planif.world import World
from chemin_sans_nav2 import planifier_chemin

CANVAS = 11.088
ECHELLE = CANVAS / 64
MARGE = 0.6


@pytest.mark.parametrize("texte,attendu", [
    ("va à A", "A"), ("aller à B", "B"), ("avance C", "C"), ("Avance à C.", "C"),
    ("rejoins le point B", "B"), ("avance", None), ("tourne à gauche", None),
    ("va à D", None), ("A", None), ("stop", None), ("", None),
])
def test_reconnaissance(texte, attendu):
    assert reconnaitre_destination(texte) == attendu


def test_boite_aux_lettres():
    assert destination_en_attente() is None
    demander_destination("B")
    assert destination_en_attente() == "B"
    assert destination_en_attente() is None


@pytest.mark.parametrize("point", sorted(POINTS_NOMMES))
def test_chemin_vers_le_point_contourne_l_obstacle(point):
    rect = rectangle_turtlesim(World(), CANVAS)
    cible = cible_turtlesim(point, World(), ECHELLE)
    chemin = planifier_vers(0.5, 0.5, cible, MARGE, ECHELLE, World(), "theta_star",
                            planifier_chemin)
    assert chemin
    assert abs(chemin[-1][0] - cible[0]) < 0.2 and abs(chemin[-1][1] - cible[1]) < 0.2
    for (x1, y1), (x2, y2) in zip(chemin, chemin[1:]):
        for i in range(21):
            t = i / 20
            assert distance_au_rectangle(x1 + t * (x2 - x1), y1 + t * (y2 - y1), rect) >= 0.5
