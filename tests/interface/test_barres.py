"""Barres, menus, mentions et raccourcis."""
import fabrique
import numpy as np
from conftest import attendre
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtWidgets import QApplication

from depoli import textes
from depoli.interface import menus
from depoli.interface.vue import FOND_SOMBRE
from outils import pixels, pos_du_pixel, souris, touche


def aide_par_menu(w):
    """Bouton « ? », puis « Raccourcis »."""
    w.haut.b_aide.click()
    w.dernier_menu.actions()[0].trigger()
    w.dernier_menu.close()


def test_raccourcis(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(30, 30))
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    for ouvrir, fermer in ((lambda: touche(w, Qt.Key_F1), lambda: touche(w, Qt.Key_Escape)),
                           (lambda: aide_par_menu(w), w.aide.fermer.click),
                           (lambda: aide_par_menu(w), lambda: touche(w, Qt.Key_F1))):
        ouvrir()
        assert w.aide.isVisible()
        touche(w, Qt.Key_Right)    # rien n'agit derrière
        touche(w, Qt.Key_N)
        assert w.navigation.courant.endswith('a.png') and not w.vue.modifie
        fermer()
        assert not w.aide.isVisible()
    affiche = ' '.join(f'{a} {t}' for a, t in textes.TOUCHES)
    for mot in ('R, Maj+R', 'Négatif', 'Grille', 'Garder', 'Infos', 'Retour arrière', 'F1'):
        assert mot in affiche
    assert not any(mot in affiche for mot in ('Enregistrer', 'copie'))


def test_aide_sans_image(fenetre):
    w = fenetre()
    touche(w, Qt.Key_F1)
    assert w.aide.isVisible()


def test_barre_dans_900_de_large(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)), taille=(900, 600))
    touche(w, Qt.Key_I)
    assert w.width() == 900 and w.minimumSizeHint().width() <= 900
    elements = (w.bas.b_un, w.bas.b_ajuster, w.bas.b_gauche, w.bas.b_miroir_v, w.bas.exposition,
                w.bas.contraste, w.bas.v_contraste,
                w.bas.b_negatif, w.bas.b_gris, w.bas.b_grille, w.bas.b_garder)
    for e in elements:
        assert e.isVisible() and e.width() >= e.minimumSizeHint().width()
        assert w.bas.rect().contains(e.rect().translated(e.mapTo(w.bas, QPoint()))), e.accessibleName()
    w.resize(1600, 700)
    QApplication.processEvents()
    assert w.bas.height() < 60    # une seule ligne quand la place suffit


def test_menu_desactive_sans_image(fenetre, qtbot, tmp_path):
    (tmp_path / 'x.png').write_bytes(b'rien')
    w = fenetre(tmp_path / 'x.png')
    actions = [a for a in menus.menu_image(w, QPoint()).actions() if not a.isSeparator()]
    assert [a.isEnabled() for a in actions] == [False, False, True, False, False, True, True, True]
    assert 'QMenu::item:disabled' in w.styleSheet()




def test_barres(fenetre, qtbot, ecrire):
    chemin = ecrire('a.tif', np.full((400, 500, 3), 30000, np.uint16), icc_=fabrique.profil('adobe'))
    w = fenetre(chemin, profil_ecran=lambda e: fabrique.profil('srgb'))
    souris(w.vue, QEvent.MouseMove, pos_du_pixel(w.vue, 7, 9), Qt.NoButton)
    assert w.etat.pixel.text() == 'x 7, y 9 : R 30000 V 30000 B 30000' and w.etat.teinte.isVisible()
    assert w.etat.dimensions.text() == '500 × 400, 16 bits'
    assert w.etat.profil.complet == 'adobe' and w.etat.mentions.text() == ''
    assert (w.haut.nom.complet, w.haut.position.text(), w.bas.zoom.text()) == ('a.tif', '1 / 1', '100 %')
    QApplication.sendEvent(w.vue, QEvent(QEvent.Leave))
    assert w.etat.pixel.text() == ''
    w.vue.zoomer(.5)
    assert w.bas.zoom.text() == '50 %'


def test_mentions_a_l_ecran(fenetre, qtbot, ecrire):
    import reference

    chemin = ecrire('n.png', fabrique.hasard(8, 8))
    w = fenetre(chemin)
    assert textes.SANS_PROFIL in w.etat.mentions.text() and textes.ECRAN_SANS_PROFIL in w.etat.mentions.text()
    assert textes.APPROCHEE not in w.etat.mentions.text()
    w.ouvrir(str(ecrire('t/t.tif', fabrique.hasard(8, 8),
                        icc_=fabrique.icc('t', reference.matrice('srgb'), table=True))))
    attendre(qtbot, w)
    assert textes.APPROCHEE in w.etat.mentions.text() and textes.SANS_PROFIL not in w.etat.mentions.text()


def test_le_profil_suit_l_ecran(fenetre, grande):
    """Le profil est redemandé pour l'écran de la fenêtre ; ici un seul écran, au nom changé."""
    demandes = []
    w = fenetre(grande, profil_ecran=lambda e: demandes.append(e.name()) or None)
    premier = w.vue.ecran

    class Autre:
        def name(self):
            return 'autre'

    w.screen = Autre
    w._profil_ecran = lambda e: fabrique.profil('ecran')
    w.actualiser_ecran()
    assert w.vue.ecran is not premier and not w.vue.ecran.sans_profil
    assert textes.ECRAN_SANS_PROFIL not in w.etat.mentions.text()


def test_nombre_de_pages_affiche(fenetre, tmp_path):
    import tifffile

    with tifffile.TiffWriter(tmp_path / 'p.tif') as t:
        for _ in range(3):
            t.write(fabrique.hasard(20, 20), photometric='rgb')
    w = fenetre(tmp_path / 'p.tif')
    assert w.etat.pages.isVisible() and w.etat.pages.text() == '3 pages'


def test_menu(fenetre, grande):
    w = fenetre(grande)
    m = menus.menu_image(w, QPoint(10, 10))
    assert [(a.text(), a.data()) for a in m.actions() if not a.isSeparator()] == [
        ('1:1', '1'), ('Image entière', 'Ctrl+0'), ('Comparer avec…', 'C'), ('Rogner', 'X'),
        ('Copier la vue', 'Ctrl+C'), ('Enregistrer une copie…', ''), ('Ouvrir avec…', ''), ('Copier le chemin', ''),
        ('Ouvrir le dossier', '')]
    m.actions()[10].trigger()
    assert QApplication.clipboard().text() == str(grande)
    ouverts = []
    w.ouvrir_dossier = ouverts.append
    menus.menu_image(w, QPoint()).actions()[11].trigger()
    assert ouverts == [str(grande)]


def test_clic_droit_ouvre_le_menu(fenetre, grande):
    from PySide6.QtGui import QContextMenuEvent

    w = fenetre(grande)
    pos = QPoint(30, 40)
    QApplication.sendEvent(w.vue, QContextMenuEvent(QContextMenuEvent.Mouse, pos, w.vue.mapToGlobal(pos)))
    assert w.dernier_menu.isVisible()
    w.dernier_menu.close()


def test_fond_et_plein_ecran(fenetre, ecrire):
    chemin = ecrire('p.png', np.full((20, 20, 3), 200, np.uint8))
    w = fenetre(chemin)
    assert pixels(w.vue.grab())[0, 0].tolist() == [0x77] * 3
    assert pixels(w.haut.grab())[2, w.haut.width() // 2].tolist() == [0x26] * 3
    touche(w, Qt.Key_B)
    assert pixels(w.vue.grab())[0, 0].tolist() == [FOND_SOMBRE] * 3
    touche(w, Qt.Key_B)
    for cle in (Qt.Key_F, Qt.Key_F11):
        touche(w, cle)
        assert w.isFullScreen() and not (w.haut.isVisible() or w.bas.isVisible() or w.etat.isVisible())
        touche(w, Qt.Key_Escape)
        assert not w.isFullScreen() and w.haut.isVisible()
    w.haut.b_plein.click()
    assert w.isFullScreen()
    touche(w, Qt.Key_F)
    assert not w.isFullScreen()
