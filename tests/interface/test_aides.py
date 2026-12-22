"""Aides d'analyse : curseurs, pastille « Affichage modifié », plein écran, boutons."""
import fabrique
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt

from depoli import textes
from outils import souris, touche


def test_curseurs(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    assert (w.bas.exposition.minimum(), w.bas.exposition.maximum(), w.bas.exposition.singleStep()) == (-40, 40, 1)
    assert (w.bas.contraste.minimum(), w.bas.contraste.maximum()) == (-100, 100)
    w.bas.exposition.setValue(13)
    w.bas.contraste.setValue(-35)
    assert (w.vue.reglages.exposition, w.vue.reglages.contraste) == (1.3, -35)
    assert (w.bas.v_exposition.text(), w.bas.v_contraste.text()) == ('+1,3 IL', '-35')
    for curseur in (w.bas.exposition, w.bas.contraste):    # double-clic : retour à zéro
        souris(curseur, QEvent.MouseButtonDblClick, curseur.rect().center())
        assert curseur.value() == 0
    assert not w.vue.modifie and w.bas.v_exposition.text() == '0,0 IL'
    souris(w.bas.exposition, QEvent.MouseButtonPress, QPoint(w.bas.exposition.width() - 1, 10))    # clic : place
    souris(w.bas.exposition, QEvent.MouseButtonRelease, QPoint(w.bas.exposition.width() - 1, 10))
    assert w.bas.exposition.value() == 40


def test_clic_sur_la_valeur(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    w.bas.exposition.setValue(12)
    w.bas.contraste.setValue(-30)
    souris(w.bas.v_exposition, QEvent.MouseButtonPress, w.bas.v_exposition.rect().center())
    assert (w.vue.reglages.exposition, w.vue.reglages.contraste) == (0, -30) and w.bas.exposition.value() == 0
    souris(w.bas.v_contraste, QEvent.MouseButtonPress, w.bas.v_contraste.rect().center())
    assert w.vue.reglages.contraste == 0 and not w.vue.modifie


def test_fleches_sur_un_curseur(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(30, 30))
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    touche(w.bas.exposition, Qt.Key_Right)
    assert w.bas.exposition.value() == 1 and w.navigation.courant.endswith('a.png')


@pytest.mark.parametrize('cle', [Qt.Key_R, Qt.Key_H, Qt.Key_V, Qt.Key_N, Qt.Key_M, 'exposition', 'contraste'])
def test_pastille_et_retablir(fenetre, ecrire, cle):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    assert not w.flottants.puce.isVisible()
    for retablir in (lambda: touche(w, Qt.Key_Backspace), w.flottants.b_retablir.click):
        if isinstance(cle, str):
            getattr(w.bas, cle).setValue(10)
        else:
            touche(w, cle)
        assert w.flottants.puce.isVisible() and w.vue.modifie
        assert textes.MODIFIE in [x.text() for x in w.flottants.puce.children() if hasattr(x, 'text')]
        retablir()
        assert not w.flottants.puce.isVisible() and not w.vue.modifie
        assert not any(b.isChecked() for b in (w.bas.b_miroir_h, w.bas.b_miroir_v, w.bas.b_negatif, w.bas.b_gris))


def test_plein_ecran_sans_elements_flottants(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    for cle in (Qt.Key_N, Qt.Key_G, Qt.Key_I, Qt.Key_F):
        touche(w, cle)
    assert not any(x.isVisible() for x in (w.flottants.puce, w.flottants.pas, w.infos, w.bas))
    touche(w, Qt.Key_Escape)
    assert all(x.isVisible() for x in (w.flottants.puce, w.flottants.pas, w.infos, w.bas))


def test_boutons_de_la_barre(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    w.bas.b_droite.click()
    assert w.vue.dims() == (30, 40)
    w.bas.b_miroir_h.click()
    w.bas.b_droite.click()    # après un quart de tour, le retournement est devenu vertical
    assert (w.bas.b_miroir_h.isChecked(), w.bas.b_miroir_v.isChecked()) == (False, True)
    w.bas.b_gauche.click()
    assert w.bas.b_miroir_h.isChecked()
    for b, champ in ((w.bas.b_negatif, 'negatif'), (w.bas.b_gris, 'gris')):
        b.click()
        assert b.isChecked() and getattr(w.vue.reglages, champ)
