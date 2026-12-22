"""« Garder » : zoom, position et réglages d'une image à l'autre."""
import fabrique
import pytest
from conftest import attendre
from PySide6.QtCore import Qt

from depoli.interface.pictogrammes import TRACES
from outils import touche


@pytest.fixture
def paire(ecrire):
    ecrire('p/b.tif', fabrique.hasard(3000, 1000, graine=1))
    return ecrire('p/a.tif', fabrique.hasard(1500, 2000))


def test_garder(fenetre, qtbot, paire):
    w = fenetre(paire)
    touche(w, Qt.Key_K)
    assert w.bas.b_garder.isChecked()
    w.vue.un_pour_un()
    w.vue.zoomer(2)
    w.vue.deplacer(150, -90)
    touche(w, Qt.Key_R)
    touche(w, Qt.Key_N)
    w.bas.exposition.setValue(7)
    (cx, cy), (L, H) = w.vue.centre(), w.vue.dims()
    etat = w.vue.zoom(), w.vue.pose, w.vue.reglages
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.navigation.courant.endswith('b.tif') and w.vue.dims() == (3000, 1000) != (L, H)
    assert (w.vue.zoom(), w.vue.pose, w.vue.reglages) == etat
    assert w.vue.centre() == pytest.approx((cx / L * 3000, cy / H * 1000))
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert w.vue.centre() == pytest.approx((cx, cy))


def test_sans_garder_image_entiere_sans_reglage(fenetre, qtbot, paire):
    w = fenetre(paire)
    w.vue.un_pour_un()
    for cle in (Qt.Key_R, Qt.Key_H, Qt.Key_N, Qt.Key_M, Qt.Key_G):
        touche(w, cle)
    w.bas.contraste.setValue(20)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.ajuste and not w.vue.modifie and w.vue.grille    # la grille n'est pas un réglage
    assert w.bas.contraste.value() == 0 and not w.flottants.puce.isVisible()


def test_garder_a_travers_un_fichier_illisible(fenetre, qtbot, ecrire, tmp_path):
    ecrire('s/a.png', fabrique.hasard(900, 900))
    (tmp_path / 's' / 'b.png').write_bytes(b'rien')
    ecrire('s/c.png', fabrique.hasard(900, 900))
    w = fenetre(tmp_path / 's' / 'a.png')
    touche(w, Qt.Key_K)
    w.vue.un_pour_un()
    touche(w, Qt.Key_N)
    centre = w.vue.centre()
    for _ in range(2):
        touche(w, Qt.Key_Right)
        attendre(qtbot, w)
    assert w.navigation.courant.endswith('c.png') and w.vue.zoom() == 1 and w.vue.reglages.negatif
    assert w.vue.centre() == centre


def test_e13_03_garder_est_une_punaise():
    """Le cadenas ne sert qu'à lier."""
    assert TRACES['garder'] not in TRACES['cadenas']
