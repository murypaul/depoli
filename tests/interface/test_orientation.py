"""Rotations et retournements : pixels, gestes et centre dans le repère de l'écran."""
import fabrique
import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt

from depoli.orientation import MIROIR_H
from outils import glisser, molette, touche, zone_image


def pixel_central(w):
    """Pixel du fichier affiché au centre de la fenêtre."""
    v = w.vue
    d = v.devicePixelRatioF()
    return v.pixel_sous(QPoint(int(v.width() * d / 2 / d), int(v.height() * d / 2 / d)))

GESTES = {'R': (Qt.Key_R, Qt.NoModifier, lambda a: np.rot90(a, -1)),
          'r': (Qt.Key_R, Qt.ShiftModifier, lambda a: np.rot90(a, 1)),
          'H': (Qt.Key_H, Qt.NoModifier, lambda a: a[:, ::-1]),
          'V': (Qt.Key_V, Qt.NoModifier, lambda a: a[::-1])}


# les huit orientations, et deux chemins qui passent d'un retournement à un quart de tour
SUITES = ['R', 'RR', 'r', 'H', 'V', 'HR', 'VR', 'HRV', 'RHr']


def _faire(w, suite, a):
    for lettre in suite:
        cle, mods, numpy = GESTES[lettre]
        touche(w, cle, mods)
        a = numpy(a)
    return a






@pytest.mark.parametrize('taille', [(801, 601), (900, 700), (901, 700), (900, 701)])
def test_rotations_et_retournements_au_pixel(fenetre, ecrire, taille):
    a = fabrique.hasard(90, 131)
    w = fenetre(ecrire('a.png', a), taille=taille)
    for suite in SUITES:
        touche(w, Qt.Key_Backspace)
        attendu = _faire(w, suite, a)
        capture, (ox, oy, L, H) = zone_image(w)
        assert (L, H) == attendu.shape[1::-1] and w.vue.zoom() == 1, suite
        assert np.array_equal(capture[oy:oy + H, ox:ox + L], attendu), suite


@pytest.mark.parametrize('suite', SUITES)
@pytest.mark.parametrize('taille', [(801, 601), (900, 700)])
def test_un_pour_un_et_valeur_lue_dans_toute_orientation(fenetre, ecrire, suite, taille):
    a = fabrique.hasard(1500, 2000)
    w = fenetre(ecrire('a.tif', a), taille=taille)
    attendu = _faire(w, suite, a)
    v = w.vue
    vise = v.rect().center() + QPoint(-90, -60)
    avant = v.pixel_sous(vise)
    v.un_pour_un(vise)
    assert v.zoom() == 1 and pixel_central(w) == avant    # le point cliqué est passé au centre
    capture, (ox, oy, L, H) = zone_image(w)
    haut, large = capture.shape[:2]
    y, x = slice(max(oy, 0), min(oy + H, haut)), slice(max(ox, 0), min(ox + L, large))
    assert np.array_equal(capture[y, x], attendu[y.start - oy:y.stop - oy, x.start - ox:x.stop - ox])
    for pos in (QPoint(0, 0), QPoint(31, 57), QPoint(large - 1, haut - 1)):
        lu = v.lire(pos)
        if lu is not None:
            assert lu['valeurs'] == list(a[lu['y'], lu['x']]) == list(capture[pos.y(), pos.x()])


@pytest.mark.parametrize('suite', ['R', 'r', 'H', 'V', 'HR'])
def test_gestes_dans_le_repere_de_l_ecran(fenetre, ecrire, suite):
    w = fenetre(ecrire('a.tif', fabrique.hasard(1500, 2000)))
    _faire(w, suite, np.zeros((2, 2)))
    v = w.vue
    largeur, hauteur = v.dims()
    assert v.zoom() == pytest.approx(min((v.taille()[0] - 24) / largeur, (v.taille()[1] - 24) / hauteur))
    pos = QPoint(211, 133)
    avant = v.point_image(pos)
    molette(v, pos, 4)
    assert v.point_image(pos) == pytest.approx(avant, abs=1.01 / v.zoom())    # le point reste sous le pointeur
    v.un_pour_un()
    cible = v.pixel_sous(QPoint(300, 200))
    glisser(v, QPoint(300, 200), QPoint(340, 230))
    assert v.pixel_sous(QPoint(340, 230)) == cible    # l'image suit la main
    cx, cy = v.centre()
    touche(w, Qt.Key_Right, Qt.ShiftModifier)
    assert v.centre()[0] > cx and v.centre()[1] == cy
    touche(w, Qt.Key_0, Qt.ControlModifier)
    assert v.ajuste


def test_le_centre_reste_en_tournant(fenetre, ecrire):
    w = fenetre(ecrire('a.tif', fabrique.hasard(1500, 2000)))
    w.vue.un_pour_un(w.vue.rect().center() + QPoint(-90, -60))
    centre, origine = pixel_central(w), w.vue.origine()
    for cle in (Qt.Key_R, Qt.Key_H, Qt.Key_R, Qt.Key_V, Qt.Key_R, Qt.Key_R):
        touche(w, cle)
        assert pixel_central(w) == centre
    touche(w, Qt.Key_Backspace)
    assert w.vue.origine() == origine and not w.vue.modifie


def test_reduit_retourne(fenetre, ecrire):
    """À 50 %, le retournement est le miroir exact de l'image réduite, sans décalage d'échantillon."""
    w = fenetre(ecrire('a.tif', fabrique.hasard(800, 1200)), taille=(900, 700))
    w.vue.zoomer(.5 / w.vue.zoom())
    capture, (ox, oy, L, H) = zone_image(w)
    droit = capture[oy:oy + H, ox:ox + L]
    w.vue.tourner(MIROIR_H)
    capture, _ = zone_image(w)
    assert np.array_equal(capture[oy:oy + H, ox:ox + L], droit[:, ::-1])
