"""Tests de deliberation.py : un test par scenario valide, plus Arbitre.valides."""

from ihr_ros.backends.base import Twist

from arbiter import Arbitre, Commande
from deliberation import deliberer


def cmd(modalite, lin=0.0, ang=0.0, t=0.0, urgence=False):
    return Commande(modalite=modalite, twist=Twist(lin, ang), instant=t,
                    motif=modalite, urgence=urgence)


def test_voix_avance_et_geste_tourne_se_combinent():
    d = deliberer([cmd("voix", lin=1.0, t=0.0), cmd("geste", ang=0.8, t=0.1)])
    assert (d.twist.linear_x, d.twist.angular_z) == (1.0, 0.8)
    assert d.conflits == ()


def test_meme_sens_sur_un_axe_la_plus_recente_gagne():
    d = deliberer([cmd("voix", lin=1.0, t=0.0), cmd("geste", lin=2.0, t=1.0)])
    assert d.twist.linear_x == 2.0


def test_sens_opposes_sur_laxe_lineaire_arretent_cet_axe_seulement():
    d = deliberer([cmd("voix", lin=1.0, t=0.0), cmd("geste", lin=-1.0, ang=0.5, t=0.5)])
    assert d.twist.linear_x == 0.0
    assert d.twist.angular_z == 0.5
    assert d.conflits == ("lineaire",)


def test_rotations_opposees_arretent_laxe_angulaire():
    d = deliberer([cmd("voix", ang=1.0, t=0.0), cmd("geste", ang=-1.0, t=0.5)])
    assert d.twist.angular_z == 0.0
    assert d.conflits == ("angulaire",)


def test_urgence_arrete_tout_meme_face_a_des_commandes_plus_recentes():
    d = deliberer([cmd("geste", lin=1.0, ang=1.0, t=5.0), cmd("geste", urgence=True, t=1.0)])
    assert (d.twist.linear_x, d.twist.angular_z) == (0.0, 0.0)
    assert d.motif.startswith("URGENCE")


def test_lobjet_cede_au_geste_ou_a_la_voix():
    d = deliberer([cmd("objet", lin=1.0, ang=0.5, t=5.0), cmd("geste", ang=0.3, t=0.0)])
    assert (d.twist.linear_x, d.twist.angular_z) == (0.0, 0.3)


def test_lobjet_pilote_quand_il_est_seul():
    d = deliberer([cmd("objet", lin=1.0, ang=0.5)])
    assert (d.twist.linear_x, d.twist.angular_z) == (1.0, 0.5)


def test_sans_commande_valide_la_tortue_sarrete():
    d = deliberer([])
    assert (d.twist.linear_x, d.twist.angular_z) == (0.0, 0.0)


def test_commande_nulle_la_plus_recente_est_un_arret_explicite():
    d = deliberer([cmd("voix", lin=1.0, t=1.0), cmd("geste", t=2.0)])
    assert (d.twist.linear_x, d.twist.angular_z) == (0.0, 0.0)
    assert "arret explicite" in d.motif


def test_commande_nulle_plus_ancienne_nempeche_pas_le_mouvement():
    d = deliberer([cmd("geste", t=1.0), cmd("voix", lin=1.0, t=2.0)])
    assert d.twist.linear_x == 1.0


def test_arbitre_valides_separe_les_commandes_fraiches_des_perimees(projet_cfg):
    arbitre = Arbitre(projet_cfg)
    arbitre.soumettre(cmd("geste", lin=1.0, t=10.0))
    arbitre.soumettre(cmd("voix", lin=1.0, t=1.0))
    valides, perimees = arbitre.valides(10.2)
    assert [c.modalite for c in valides] == ["geste"]
    assert perimees == ["voix"]
