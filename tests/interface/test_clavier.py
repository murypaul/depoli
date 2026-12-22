"""Clavier : touches par position, accès sans souris, aucune touche qui écrit."""
import pytest
from conftest import RACINE
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QPushButton

from depoli.interface import bureau
from outils import touche


@pytest.mark.parametrize('cle, mods', [(Qt.Key_Menu, Qt.NoModifier), (Qt.Key_F10, Qt.ShiftModifier)])
def test_menu_au_clavier(fenetre, grande, cle, mods):
    w = fenetre(grande)
    touche(w, cle, mods)
    assert w.dernier_menu.isVisible()
    w.dernier_menu.close()


@pytest.mark.parametrize('cle, code', [(Qt.Key_Ampersand, 10), (Qt.Key_1, 10), (Qt.Key_Exclam, 10), (Qt.Key_1, 87)])
def test_touche_un(fenetre, grande, cle, code):
    w = fenetre(grande)
    touche(w, cle, code=code)
    assert w.vue.zoom() == 1 and not w.vue.ajuste


@pytest.mark.parametrize('cle, code', [(Qt.Key_Agrave, 19), (Qt.Key_0, 19), (Qt.Key_0, 90)])
@pytest.mark.parametrize('mods', [Qt.NoModifier, Qt.ControlModifier])
def test_touche_zero(fenetre, grande, cle, code, mods):
    w = fenetre(grande)
    w.vue.un_pour_un()
    touche(w, cle, mods, code)
    assert w.vue.ajuste


def test_pave_sans_verrouillage(fenetre, grande):
    assert {10, 87} <= bureau.CODES_UN
    w = fenetre(grande)
    touche(w, Qt.Key_End, code=87)    # sans verrouillage numérique, la touche reste Fin
    assert w.vue.ajuste


def test_suppr_sans_effet_ni_animation(fenetre, grande):
    w = fenetre(grande)
    avant = sorted(grande.parent.iterdir()), w.vue.zoom(), w.navigation.courant
    for cle in (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_F2, Qt.Key_R, Qt.Key_N, Qt.Key_S):
        for mods in (Qt.NoModifier, Qt.ShiftModifier, Qt.ControlModifier):
            touche(w, cle, mods)
    assert (sorted(grande.parent.iterdir()), w.vue.zoom(), w.navigation.courant) == avant and grande.exists()
    source = ''.join(f.read_text() for f in (RACINE / 'depoli').rglob('*.py'))
    assert not any(m in source for m in ('QPropertyAnimation', 'QVariantAnimation', 'QTimeLine', 'transition'))


def test_aucun_bouton_inactif_ni_annonce(fenetre, grande):
    w = fenetre(grande)
    boutons = w.findChildren(QPushButton)
    assert all(b.isEnabled() and b.accessibleName() for b in boutons)
    annonces = ' '.join(f'{b.text()} {b.accessibleName()} {b.toolTip()}' for b in boutons)
    assert not any(mot in annonces for mot in ('mise à jour', 'Windows'))


def test_tout_au_clavier_et_boutons_nommes(fenetre, qtbot, grande):
    w = fenetre(grande)
    atteints = set()
    for _ in range(12):
        QApplication.sendEvent(w, QEvent(QEvent.None_))
        w.focusNextChild()
        atteints.add(QApplication.focusWidget() or w.focusWidget())
    assert {w.haut.b_ouvrir, w.haut.b_plein, w.bas.b_un, w.bas.b_ajuster} <= atteints
    assert 'QPushButton:focus' in w.styleSheet()
