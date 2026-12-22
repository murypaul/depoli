"""Image trop grande : refus chiffré avant toute allocation."""
import os

import fabrique
import pytest
from conftest import GRAND, attendre
from PySide6.QtCore import Qt

from depoli import systeme
from depoli.lecture import erreurs, fichier, memoire, segments, zones
from outils import touche


def test_message_chiffre(monkeypatch):
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: int(2e9) + memoire.RESERVE)
    with pytest.raises(erreurs.Illisible, match='^Image de 3,2 Go, mémoire disponible 2,0 Go$'):
        memoire.exiger(int(3.2e9))
    memoire.exiger(int(1.9e9))


@pytest.mark.parametrize(('nom', 'direct'), [('a.tif', False), ('a.tif', True), ('a.png', False), ('a.jpg', False)])
def test_refus_avant_allocation(ecrire, monkeypatch, nom, direct):
    import imagecodecs
    import tifffile
    from PIL import Image

    chemin = ecrire(nom, fabrique.hasard(300, 400))
    monkeypatch.setattr(fichier, 'DIRECT', 0 if direct else GRAND)
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 1000)

    def interdit(*a, **k):
        raise AssertionError('décodage malgré la mémoire insuffisante')

    for objet, methode in ((tifffile.TiffPage, 'asarray'), (segments.Plan, 'lire'),
                           (imagecodecs, 'png_decode'), (Image.Image, 'load')):
        monkeypatch.setattr(objet, methode, interdit)
    # un TIFF dit en plus sa taille, la cause et la copie qui reste possible (E12.3)
    attendu = ('^Image de 400 × 300 pixels, TIFF sans tuiles ni pyramide\n'
               'Mémoire nécessaire : .* Go, disponible : .* Go\n'
               'Une copie avec « Ouverture rapide » s\'affiche$' if nom == 'a.tif'
               else '^Image de .* Go, mémoire disponible .* Go$')
    with pytest.raises(erreurs.Illisible, match=attendu):
        fichier.charger(chemin)


def test_fleches_utilisables(fenetre, qtbot, ecrire, monkeypatch):
    ecrire('a.png', fabrique.hasard(30, 30))
    ecrire('b.png', fabrique.hasard(300, 400))
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 100_000)
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image is None and 'mémoire disponible' in w.vue.message
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert w.vue.image is not None


def test_les_prechargees_cedent_la_place(fenetre, qtbot, ecrire, monkeypatch):
    for k in range(3):
        ecrire(f'{k}.png', fabrique.hasard(300, 400, graine=k))
    w = fenetre(ecrire('3.png', fabrique.hasard(1000, 1000)).parent / '1.png')
    w.navigation.chargeur._cache.pop(str(os.path.dirname(w.navigation.courant) + '/3.png'), None)

    def disponible():
        chargeur_, dossier_ = w.navigation.chargeur, os.path.dirname(w.navigation.courant)
        autres = sum(chargeur_.en_memoire(f'{dossier_}/{k}.png') for k in range(3))
        return memoire.RESERVE + (100_000 if autres > 1 else 10_000_000)

    monkeypatch.setattr(systeme, 'memoire_disponible', disponible)
    touche(w, Qt.Key_End)
    attendre(qtbot, w)
    assert w.vue.image is not None and w.vue.image.largeur == 1000


def test_au_dela_du_budget_sans_pyramide(fenetre, ecrire):
    """Une image en bandes plus grande que le budget, mais qui tient en mémoire, s'ouvre en entier."""
    w = fenetre(ecrire('a.tif', fabrique.hasard(600, 800)), budget=1000)
    assert w.vue.image is not None and not isinstance(w.vue.image, zones.ImageZones)
