"""Fils de lecture : préchargement, abandon, budget."""
import os
import random
import threading
import time

import fabrique
import numpy as np
import pytest
from conftest import attendre
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from depoli import noyau
from depoli.lecture import chargeur, erreurs, fichier, memoire
from outils import touche


@pytest.fixture
def dix(ecrire):
    for k in range(10):
        ecrire(f'd/{k}.png', np.full((600, 800, 3), 20 * k, np.uint8))
    return ecrire('d/10.png', np.full((600, 800, 3), 200, np.uint8)).parent


def test_voisines_prechargees(fenetre, qtbot, dix):
    w = fenetre(dix / '3.png')
    assert all(w.navigation.chargeur.en_memoire(str(dix / f'{k}.png')) for k in (2, 3, 4))
    lus = []
    w.navigation.chargeur._lire = lambda c, a: lus.append(c) or fichier.charger(c, a)
    touche(w, Qt.Key_Right)
    assert w.vue.image is not None and w.vue.image.chemin == str(dix / '4.png')    # sans attendre
    attendre(qtbot, w)
    # la voisine suivante était déjà dans la réserve du dossier, au même contenu : complète sans relecture
    assert w.navigation.chargeur.en_memoire(str(dix / '5.png')) and lus == []


def test_fichier_reecrit_relu(fenetre, qtbot, ecrire, tmp_path):
    chemin = tmp_path / 'r.png'
    fabrique.ecrire(chemin, np.full((10, 10, 3), 1, np.uint8))
    w = fenetre(chemin)
    fabrique.ecrire(chemin, np.full((20, 20, 3), 2, np.uint8))
    w.ouvrir(str(chemin))
    qtbot.waitUntil(lambda: w.vue.image.largeur == 20, timeout=3000)


def test_chargement_inutile_abandonne(qtbot, dix):
    abandonnes, commences = [], []

    def lire(chemin, abandon):
        commences.append(chemin)
        if abandon.wait(5 if chemin.endswith('0.png') else .01):
            abandonnes.append(chemin)
            raise erreurs.Annule
        return fichier.charger(chemin, abandon)

    c = chargeur.Chargeur(lire=lire)
    recus = []
    c.charge.connect(lambda chemin, image: recus.append(chemin), Qt.QueuedConnection)
    c.demander(str(dix / '0.png'))
    qtbot.waitUntil(lambda: commences == [str(dix / '0.png')])
    c.demander(str(dix / '5.png'))
    qtbot.waitUntil(lambda: recus == [str(dix / '5.png')] and not c.occupe())
    assert abandonnes == [str(dix / '0.png')]
    c.arreter()


def test_lecture_interruptible(ecrire):
    chemin = ecrire('a.tif', fabrique.hasard(200, 200), compression='deflate')
    abandon = threading.Event()
    abandon.set()
    with pytest.raises(erreurs.Annule):
        fichier.charger(chemin, abandon)


@pytest.mark.parametrize('graine', [1, 2])
def test_defiler_vite(fenetre, qtbot, dix, graine):
    hasard = random.Random(graine)

    def lire(chemin, abandon):
        time.sleep(hasard.random() * .02)
        return fichier.charger(chemin, abandon)

    w = fenetre(dix / '0.png', lire=lire, budget=4_000_000)

    def coherent():
        image = w.vue.image
        if image is not None:
            assert os.path.basename(image.chemin) == w.haut.nom.complet
            assert image.valeurs[0, 0, 0] == 20 * int(w.haut.nom.complet.split('.')[0])

    for _ in range(60):
        touche(w, hasard.choice([Qt.Key_Right, Qt.Key_Right, Qt.Key_Left, Qt.Key_End]))
        coherent()
        for _ in range(hasard.randrange(4)):
            time.sleep(.004)
            QApplication.processEvents()
            coherent()
    attendre(qtbot, w)
    coherent()
    assert w.vue.image is not None


def test_resultat_perime_ignore(fenetre, dix):
    w = fenetre(dix / '0.png')
    affichee = w.vue.image
    w.navigation._recu(str(dix / '7.png'), fichier.charger(dix / '7.png'))
    w.navigation._recu(str(dix / '7.png'), erreurs.Illisible('x'))
    assert w.vue.image is affichee and w.vue.message == ''


def test_budget_en_octets(fenetre, qtbot, dix):
    une = 800 * 600 * 3 + 400 * 300 * 3 * 2    # image et son niveau 1/2 en 16 bits
    for budget, gardees in ((10, 1), (2 * une, 2), (3 * une, 3), (100 * une, 3)):
        w = fenetre(dix / '3.png', budget=budget)
        assert w.navigation.chargeur.en_memoire(str(dix / '3.png'))
        assert sum(w.navigation.chargeur.en_memoire(str(dix / f'{k}.png')) for k in range(11)) == gardees
        assert w.navigation.chargeur.octets() == gardees * une
    w = fenetre(dix / '0.png', budget=3 * une)
    for _ in range(6):
        touche(w, Qt.Key_Right)
        attendre(qtbot, w)
        assert w.navigation.chargeur.octets() <= 3 * une


def test_budget_par_defaut():
    total = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    assert memoire.budget_defaut() == min(total // 4, 8 << 30)
    permis = len(os.sched_getaffinity(0))    # tous jusqu'à 4 coeurs, les trois quarts au-delà (E14.4)
    assert noyau.FILS == max(min(permis, 4), permis * 3 // 4)
