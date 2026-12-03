"""Tests de obstacle.py et contournement.py : obstacle du Lab 1, arret et contournement."""

import math
from types import SimpleNamespace

import pytest

from ihr_ros.backends.base import Twist
from planif.world import World

import obstacle as o
from chemin_sans_nav2 import planifier_chemin
from contournement import (Contournement, gonfler_obstacle, planifier_contournement,
                           planifier_mission, point_but)

CANVAS = 11.088
ECHELLE = CANVAS / 64
MARGE = 0.6


@pytest.fixture
def rect():
    return o.rectangle_turtlesim(World(), CANVAS)


def test_rectangle_turtlesim_couvre_les_cellules_31_a_33_du_lab1(rect):
    assert rect == pytest.approx((31 * ECHELLE, 31 * ECHELLE, 34 * ECHELLE, 34 * ECHELLE))


def test_distance_est_nulle_dedans_et_euclidienne_dehors(rect):
    xmin, ymin, xmax, ymax = rect
    assert o.distance_au_rectangle((xmin + xmax) / 2, (ymin + ymax) / 2, rect) == 0.0
    assert o.distance_au_rectangle(xmin - 1.0, ymin + 0.1, rect) == pytest.approx(1.0)


def test_bloque_loin_de_lobstacle_nest_pas_declenche(rect):
    assert o.bloque(2.0, 5.631, 0.0, 2.0, rect, MARGE, 0.3) is False


def test_bloque_en_approchant_de_la_marge(rect):
    assert o.bloque(4.5, 5.631, 0.0, 2.0, rect, MARGE, 0.3) is True
    assert o.bloque(4.9, 5.631, 0.0, 2.0, rect, MARGE, 0.3) is True


def test_reculer_pour_se_degager_reste_permis(rect):
    assert o.bloque(4.9, 5.631, 0.0, -2.0, rect, MARGE, 0.3) is False


def test_obstacle_derriere_la_tortue_avancer_nest_pas_bloque(rect):
    assert o.bloque(6.5, 5.631, 0.0, 2.0, rect, MARGE, 0.3) is False
    assert o.bloque(6.5, 5.631, 0.0, -2.0, rect, MARGE, 0.3) is True


def test_tourner_sur_place_nest_jamais_bloque(rect):
    assert o.bloque(4.9, 5.631, 0.0, 0.0, rect, MARGE, 0.3, angular_z=1.5) is False


def test_une_courbe_vers_lobstacle_est_bloquee(rect):
    assert o.bloque(4.9, 5.0, 0.6, 2.0, rect, MARGE, 0.3, angular_z=1.0) is True


def test_sans_obstacle_rien_nest_bloque():
    assert o.bloque(4.9, 5.631, 0.0, 2.0, None, MARGE, 0.3) is False


def test_gonfler_obstacle_ajoute_trois_cellules_tout_autour():
    monde = World()
    gonfler_obstacle(monde, 3)
    assert len(monde.cellules_obstacle()) == 81      # 9 x 9


def test_point_but_est_sur_la_ligne_de_l_autre_cote_de_lobstacle(rect):
    but = point_but(4.7, 5.631, 0.0, rect, MARGE, CANVAS)
    assert but is not None
    assert but[1] == pytest.approx(5.631)
    assert but[0] > rect[2] + MARGE


def test_point_but_est_none_si_un_mur_arrive_avant(rect):
    assert point_but(4.7, 5.631, math.pi, rect, MARGE, CANVAS) is None


def test_le_contournement_reste_hors_de_la_marge_et_finit_au_but(rect):
    chemin = planifier_contournement(4.7, 5.631, 0.0, rect, MARGE, CANVAS, World(), ECHELLE,
                                     "theta_star", planifier_chemin)
    assert chemin
    points = [(4.7, 5.631)] + chemin
    proche = min(
        o.distance_au_rectangle(a[0] + (b[0] - a[0]) * t / 20, a[1] + (b[1] - a[1]) * t / 20, rect)
        for a, b in zip(points, points[1:]) for t in range(21)
    )
    assert proche >= MARGE - 0.02
    assert chemin[-1] == pytest.approx((6.9, 5.631), abs=0.2)


def test_la_mission_va_du_depart_au_but_du_lab1(rect):
    chemin, depart, but = planifier_mission(World(), ECHELLE, MARGE, "theta_star", planifier_chemin)
    assert depart == pytest.approx((1.5 * ECHELLE, 1.5 * ECHELLE))
    assert but == pytest.approx((62.5 * ECHELLE, 62.5 * ECHELLE))
    assert chemin[-1] == pytest.approx(but)


def _calculer_arrive_au_premier_point(pose, cible, settings):
    arrivee = cible == (1.0, 1.0)
    return SimpleNamespace(arrivee=arrivee, twist=Twist(1.0, 0.0))


def test_contournement_passe_au_point_suivant_et_utilise_sa_propre_tolerance():
    c = Contournement([(1.0, 1.0), (2.0, 2.0)], tolerance=0.12)
    vus = []

    def calculer(pose, cible, settings):
        vus.append(settings["goal_tolerance"])
        return _calculer_arrive_au_premier_point(pose, cible, settings)

    twist = c.suivre(SimpleNamespace(theta=0.0), {"goal_tolerance": 0.5}, calculer)
    assert twist == Twist(1.0, 0.0)
    assert c.index == 1
    assert set(vus) == {0.12}


def test_contournement_retrouve_le_cap_dorigine_avant_de_finir():
    c = Contournement([(1.0, 1.0)], cap_final=1.0)
    termine = lambda pose, cible, settings: SimpleNamespace(arrivee=True, twist=Twist(0.0, 0.0))
    twist = c.suivre(SimpleNamespace(theta=0.0), {}, termine)
    assert twist.linear_x == 0.0 and twist.angular_z > 0.0
    assert c.suivre(SimpleNamespace(theta=1.0), {}, termine) is None
