"""1:1, image entière, zoom, déplacement et valeur sous le pointeur."""
import fabrique
import numpy as np
import pytest
from conftest import attendre
from PySide6.QtCore import QEvent, QPoint, Qt

from depoli.interface import menus
from depoli.interface.vue import FOND_MOYEN
from outils import coords, couleur_centrale, glisser, molette, pixels, pos_du_pixel, souris, touche


def test_le_point_vise_passe_au_centre(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    for i, j in ((700, 400), (3, 2), (1996, 1497)):
        v.tout()
        pos = pos_du_pixel(v, i, j)
        visee = v.pixel_sous(pos)
        souris(v, QEvent.MouseButtonPress, pos)
        souris(v, QEvent.MouseButtonRelease, pos)
        assert v.zoom() == 1 and not v.ajuste
        assert v.pixel_sous(QPoint(v.width() // 2, v.height() // 2)) == visee
        assert tuple(map(int, coords(couleur_centrale(w)))) == visee
    # près du bord, le fond apparaît
    assert pixels(v.grab())[-1, -1].tolist() == [FOND_MOYEN] * 3


def test_menu_et_touche_depuis_un_autre_zoom(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    for action in ('menu', 'touche'):
        v.tout()
        v.zoomer(6)
        assert v.zoom() > 1
        pos = QPoint(120, 80)
        visee = v.pixel_sous(pos)
        if action == 'menu':
            menus.menu_image(w, pos).actions()[0].trigger()
        else:
            souris(v, QEvent.MouseMove, pos, Qt.NoButton)
            touche(w, Qt.Key_1)
        assert v.zoom() == 1
        assert tuple(map(int, coords(couleur_centrale(w)))) == visee


def test_bouton_garde_le_centre(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    v.zoomer(3, QPoint(100, 100))
    centre = v.centre()
    w.bas.b_un.click()
    assert v.zoom() == 1 and v.centre() == centre and w.bas.b_un.isChecked()
    souris(v, QEvent.MouseButtonPress, QPoint(10, 10))
    souris(v, QEvent.MouseButtonRelease, QPoint(10, 10))
    assert v.ajuste and w.bas.b_ajuster.isChecked()
    touche(w, Qt.Key_1)
    touche(w, Qt.Key_1)
    assert v.ajuste


def test_image_entiere(fenetre, qtbot, grande, ecrire):
    w = fenetre(grande)
    v = w.vue
    attendu = min((v.width() - 24) / 2000, (v.height() - 24) / 1500)
    for retour in (lambda: touche(w, Qt.Key_0, Qt.ControlModifier), lambda: touche(w, Qt.Key_0),
                   w.bas.b_ajuster.click, lambda: menus.menu_image(w, QPoint()).actions()[1].trigger()):
        v.zoomer(9, QPoint(5, 5))
        retour()
        assert v.ajuste and v.zoom() == pytest.approx(attendu)
    for taille in ((50, 40), (v.width(), v.height())):
        w.ouvrir(str(ecrire(f'petit/{taille[0]}.png', fabrique.hasard(taille[1], taille[0]))))
        attendre(qtbot, w)
        assert v.zoom() == 1 and w.bas.zoom.text() == '100 %'
        x, y = v.origine()
        assert np.array_equal(pixels(v.grab())[y:y + taille[1], x:x + taille[0]],
                              np.asarray(v.image.valeurs, int))


def test_zoom_et_deplacement(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    v.un_pour_un()
    for pos in (QPoint(63, 47), QPoint(500, 333)):
        avant = v.point_image(pos)
        for crans in (1, 1, 1, -1, 2):
            molette(v, pos, crans)
            apres = v.point_image(pos)
            tolerance = .5 / v.zoom() + .5 / 1.0 + 1e-9    # un demi-pixel d'écran par pas
            assert abs(apres[0] - avant[0]) <= tolerance and abs(apres[1] - avant[1]) <= tolerance
        v.un_pour_un()
    z = v.zoom()
    touche(w, Qt.Key_Plus)
    assert v.zoom() == pytest.approx(z * 1.25)
    touche(w, Qt.Key_Minus)
    assert v.zoom() == 1
    ox, oy = v.origine()
    glisser(v, QPoint(200, 200), QPoint(231, 187))
    assert v.origine() == (ox + 31, oy - 13) and not v.ajuste
    ox, oy = v.origine()
    largeur, hauteur = v.taille()
    touche(w, Qt.Key_Right, Qt.ShiftModifier)    # on va vers la droite : l'image glisse à gauche
    assert abs(v.origine()[0] - (ox - .15 * largeur)) <= 1
    touche(w, Qt.Key_Down, Qt.ShiftModifier)
    assert abs(v.origine()[1] - (oy - .15 * hauteur)) <= 1
    assert w.haut.nom.complet == 'g.tif'


@pytest.mark.parametrize('taille', [(801, 601), (640, 480), (1003, 707)])
def test_valeur_du_pixel_affiche(fenetre, grande, taille):
    w = fenetre(grande, taille=taille)
    v = w.vue
    for zoom in (None, 1, 3.7, .63):
        v.tout()
        if zoom:
            v.un_pour_un(QPoint(211, 133))
            v.zoomer(zoom)
        image = pixels(v.grab())
        for x, y in ((0, 0), (1, 1), (317, 203), (v.width() // 2, v.height() // 2), (v.width() - 1, v.height() - 1)):
            p = v.lire(QPoint(x, y))
            if p is None:
                assert image[y, x].tolist() == [FOND_MOYEN] * 3
                continue
            assert p['couleur'] == int(sum(int(c) << s for c, s in zip(image[y, x], (16, 8, 0), strict=True)))
            assert tuple(map(int, coords(np.array(p['valeurs'])))) == (p['x'], p['y'])
            if v.zoom() >= 1:
                assert tuple(map(int, coords(image[y, x]))) == (p['x'], p['y'])
