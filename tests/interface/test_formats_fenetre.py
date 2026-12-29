"""Lot 20 à l'écran : barre d'état, pipette, analyse, différence, infos, préchargement."""
import numpy as np
import pytest
from conftest import pret
from interface.test_pipette import ouvrir, releve, viser
from PySide6.QtCore import QPointF

from depoli import textes
from depoli.interface.vue import DIFFERENCE
from depoli.lecture import fichier
from depoli.lecture.charge import alleger


@pytest.fixture
def flottant(ecrire):
    a = np.linspace(-5, 20, 120 * 160, dtype=np.float32).reshape(120, 160)
    a[0, 0] = np.nan
    return ecrire('f.tif', a), a


def test_e20_5_barre_etat_et_pipette(fenetre, qtbot, flottant):
    chemin, a = flottant
    w = ouvrir(fenetre, chemin, cote=3)
    pret(qtbot, w)
    viser(w.vue, 10, 20)
    pret(qtbot, w)
    from outils import pos_du_pixel
    lu = w.vue.lire(QPointF(pos_du_pixel(w.vue, 10, 20)))
    w.etat.survoler(lu)
    assert lu['valeurs'] == [a[20, 10]]
    texte = releve(w)
    zone = a[19:22, 9:12].astype(float)
    assert textes.nombre(float(zone.mean())) in texte and textes.LAB_ORIGINE in texte and '32 bits flottants' in texte
    assert textes.nombre(float(a[20, 10])) in w.etat.pixel.text()
    assert w.etat.dimensions.text() == '160 × 120, 32 bits flottants'
    assert w.vue.image.origine.mention in w.etat.mentions.text()


def test_e20_5_pas_d_histogramme_ni_d_ecretage(fenetre, qtbot, flottant):
    w = fenetre(flottant[0])
    w.vue.ecreter(True)
    pret(qtbot, w)
    assert w.vue.image.marques is None and w.vue.image.histogramme is None


@pytest.mark.parametrize('facteur, refus', [(2, textes.DIFF_ETALEMENTS), (1, '')])
def test_e20_5_difference_refusee_si_etalements_differents(fenetre, qtbot, ecrire, facteur, refus):
    a = np.linspace(0, 9, 100 * 100, dtype=np.float32).reshape(100, 100)
    premiere, autre = ecrire('a.tif', a), ecrire('b.tif', a * facteur)
    w = fenetre(premiere)
    w.comparer(str(autre))
    pret(qtbot, w)
    w.disposer(DIFFERENCE)
    assert w.vue.refus_difference() == refus


def test_e20_6_canal_non_propose(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('c.tif', np.full((100, 100, 4), 40, np.uint8), photometric='separated', extrasamples=None))
    w.vue.isoler(0)
    assert w.vue.aides[w.vue.actif].filtres.canal is None


def test_e20_9_allegee_garde_la_mention(ecrire):
    chemin = ecrire('g.tif', np.linspace(0, 5, 3000 * 2000, dtype=np.float32).reshape(2000, 3000))
    petite = alleger(fichier.charger(chemin), 2)
    assert petite.origine.valeurs is None and petite.origine.mention and petite.valeur(0, 0) is None
    assert petite.octets < 2_000_000
