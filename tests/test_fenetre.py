import tomllib
from pathlib import Path

import fabrique
import numpy as np
import pytest
from conftest import attendre
from outils import coords, glisser, molette, pixels, pos_du_pixel, souris, touche
from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QPushButton

from depoli import systeme, textes
from depoli.vue import FOND_MOYEN, FOND_SOMBRE

RACINE = Path(__file__).parent.parent


@pytest.fixture
def grande(ecrire):
    return ecrire('g.tif', fabrique.coordonnees(1500, 2000))


@pytest.fixture
def serie(ecrire):
    for n, v in (('2026_0_4', 40), ('2026_0_5', 80), ('2026_0_41', 120)):
        ecrire(f'serie/{n}.png', np.full((50, 60, 3), v, np.uint8))
    return ecrire('serie/2026_0_14.tif', np.full((50, 60, 3), 100, np.uint8)).parent


def _centre(w):
    a = pixels(w.vue.grab())
    return a[a.shape[0] // 2, a.shape[1] // 2]


def test_e1_01_ouvre_sur_l_image(qtbot, grande):
    from depoli.__main__ import creer

    _, w = creer([str(grande)])
    qtbot.addWidget(w)
    attendre(qtbot, w)
    assert w.isVisible() and w.vue.isVisible() and not w.accueil.isVisible()
    assert w.vue.image.chemin == str(grande)
    w.close()
    projet = tomllib.loads((RACINE / 'pyproject.toml').read_text())['project']
    assert projet['scripts'] == {'depoli': 'depoli.__main__:main'}


def test_e1_02_sans_fichier(fenetre, qtbot, grande):
    w = fenetre()
    assert w.accueil.isVisible() and not (w.haut.isVisible() or w.bas.isVisible() or w.etat.isVisible())
    assert w.accueil.bouton.text() == 'Ouvrir…'
    w.demander_fichier = lambda: str(grande)
    w.accueil.bouton.click()
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(grande) and w.haut.isVisible() and not w.accueil.isVisible()


def test_e1_02_depot(fenetre, qtbot, grande):
    w = fenetre()
    donnees = QMimeData()
    donnees.setUrls([QUrl.fromLocalFile(str(grande))])
    entree = QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, entree)
    assert entree.isAccepted() and w.depot.isVisible()
    QApplication.sendEvent(w, QDropEvent(QPoint(10, 10), Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier))
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(grande) and not w.depot.isVisible()


def test_e1_05_message_et_fleches(fenetre, qtbot, serie):
    (serie / '2026_0_10.jpg').write_bytes(b'\xff\xd8\xff abime')
    w = fenetre(serie / '2026_0_5.png')
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image is None
    assert w.vue.message.startswith('2026_0_10.jpg\nFichier défectueux')
    assert w.position.text() == '3 / 5' and tuple(_centre(w)) != (0, 0, 0)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image.chemin.endswith('2026_0_14.tif') and w.vue.message == ''


def test_e1_06_e1_07_navigation(fenetre, qtbot, serie):
    w = fenetre(serie / '2026_0_5.png')
    assert w.position.text() == '2 / 4' and w.nom.complet == '2026_0_5.png'

    def va(cle, nom, position, valeur):
        touche(w, cle)
        attendre(qtbot, w)
        assert (w.nom.complet, w.position.text()) == (nom, position)
        assert _centre(w)[0] == valeur

    va(Qt.Key_Right, '2026_0_14.tif', '3 / 4', 100)
    va(Qt.Key_PageDown, '2026_0_41.png', '4 / 4', 120)
    va(Qt.Key_Right, '2026_0_4.png', '1 / 4', 40)
    va(Qt.Key_Left, '2026_0_41.png', '4 / 4', 120)
    va(Qt.Key_PageUp, '2026_0_14.tif', '3 / 4', 100)
    va(Qt.Key_Home, '2026_0_4.png', '1 / 4', 40)
    va(Qt.Key_End, '2026_0_41.png', '4 / 4', 120)
    w.b_suiv.click()
    attendre(qtbot, w)
    assert w.position.text() == '1 / 4'


def test_e1_07_fleches_en_zoom(fenetre, qtbot, ecrire):
    for n in ('a', 'b'):
        ecrire(f'{n}.png', fabrique.hasard(1500, 2000))
    dossier = ecrire('c.png', fabrique.hasard(1500, 2000)).parent
    w = fenetre(dossier / 'a.png')
    touche(w, Qt.Key_1)
    assert w.vue.zoom() == 1
    w.b_un.setFocus()    # un bouton qui a le focus ne garde pas les flèches
    touche(w.b_un, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.nom.complet == 'b.png' and w.vue.ajuste


def test_e1_10_le_point_vise_passe_au_centre(fenetre, grande):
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
        assert tuple(map(int, coords(_centre(w)))) == visee
    # près du bord, le fond apparaît
    assert pixels(v.grab())[-1, -1].tolist() == [FOND_MOYEN] * 3


def test_e1_10_menu_et_touche_depuis_un_autre_zoom(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    for action in ('menu', 'touche'):
        v.tout()
        v.zoomer(6)
        assert v.zoom() > 1
        pos = QPoint(120, 80)
        visee = v.pixel_sous(pos)
        if action == 'menu':
            w.menu_image(pos).actions()[0].trigger()
        else:
            souris(v, QEvent.MouseMove, pos, Qt.NoButton)
            touche(w, Qt.Key_1)
        assert v.zoom() == 1
        assert tuple(map(int, coords(_centre(w)))) == visee


def test_e1_11_bouton_garde_le_centre(fenetre, grande):
    w = fenetre(grande)
    v = w.vue
    v.zoomer(3, QPoint(100, 100))
    centre = v.centre()
    w.b_un.click()
    assert v.zoom() == 1 and v.centre() == centre and w.b_un.isChecked()
    souris(v, QEvent.MouseButtonPress, QPoint(10, 10))
    souris(v, QEvent.MouseButtonRelease, QPoint(10, 10))
    assert v.ajuste and w.b_ajuster.isChecked()
    touche(w, Qt.Key_1)
    touche(w, Qt.Key_1)
    assert v.ajuste


def test_e1_12_image_entiere(fenetre, qtbot, grande, ecrire):
    w = fenetre(grande)
    v = w.vue
    attendu = min((v.width() - 24) / 2000, (v.height() - 24) / 1500)
    for retour in (lambda: touche(w, Qt.Key_0, Qt.ControlModifier), lambda: touche(w, Qt.Key_0),
                   w.b_ajuster.click, lambda: w.menu_image(QPoint()).actions()[1].trigger()):
        v.zoomer(9, QPoint(5, 5))
        retour()
        assert v.ajuste and v.zoom() == pytest.approx(attendu)
    for taille in ((50, 40), (v.width(), v.height())):
        w.ouvrir(str(ecrire(f'petit/{taille[0]}.png', fabrique.hasard(taille[1], taille[0]))))
        attendre(qtbot, w)
        assert v.zoom() == 1 and w.zoom.text() == '100 %'
        x, y = v.origine()
        assert np.array_equal(pixels(v.grab())[y:y + taille[1], x:x + taille[0]],
                              np.asarray(v.image.valeurs, int))


def test_e1_13_zoom_et_deplacement(fenetre, grande):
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
    assert w.nom.complet == 'g.tif'


@pytest.mark.parametrize('taille', [(801, 601), (640, 480), (1003, 707)])
def test_e1_18_valeur_du_pixel_affiche(fenetre, grande, taille):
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


def test_e1_19_barres(fenetre, qtbot, ecrire):
    chemin = ecrire('a.tif', np.full((400, 500, 3), 30000, np.uint16), icc_=fabrique.profil('adobe'))
    w = fenetre(chemin, profil_ecran=lambda e: fabrique.profil('srgb'))
    souris(w.vue, QEvent.MouseMove, pos_du_pixel(w.vue, 7, 9), Qt.NoButton)
    assert w.pixel.text() == 'x 7, y 9 : R 30000 V 30000 B 30000' and w.teinte.isVisible()
    assert w.dimensions.text() == '500 × 400, 16 bits'
    assert w.profil.complet == 'adobe' and w.mentions.text() == ''
    assert (w.nom.complet, w.position.text(), w.zoom.text()) == ('a.tif', '1 / 1', '100 %')
    QApplication.sendEvent(w.vue, QEvent(QEvent.Leave))
    assert w.pixel.text() == ''
    w.vue.zoomer(.5)
    assert w.zoom.text() == '50 %'


def test_e1_16_mentions_a_l_ecran(fenetre, qtbot, ecrire):
    import reference

    chemin = ecrire('n.png', fabrique.hasard(8, 8))
    w = fenetre(chemin)
    assert textes.SANS_PROFIL in w.mentions.text() and textes.ECRAN_SANS_PROFIL in w.mentions.text()
    assert textes.APPROCHEE not in w.mentions.text()
    w.ouvrir(str(ecrire('t/t.tif', fabrique.hasard(8, 8),
                        icc_=fabrique.icc('t', reference.matrice('srgb'), table=True))))
    attendre(qtbot, w)
    assert textes.APPROCHEE in w.mentions.text() and textes.SANS_PROFIL not in w.mentions.text()


def test_e1_15_le_profil_suit_l_ecran(fenetre, grande):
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
    assert textes.ECRAN_SANS_PROFIL not in w.mentions.text()


def test_e1_04_nombre_de_pages_affiche(fenetre, tmp_path):
    import tifffile

    with tifffile.TiffWriter(tmp_path / 'p.tif') as t:
        for _ in range(3):
            t.write(fabrique.hasard(20, 20), photometric='rgb')
    w = fenetre(tmp_path / 'p.tif')
    assert w.pages.isVisible() and w.pages.text() == '3 pages'


@pytest.mark.parametrize('cle, mods', [(Qt.Key_Menu, Qt.NoModifier), (Qt.Key_F10, Qt.ShiftModifier)])
def test_n08_menu_au_clavier(fenetre, grande, cle, mods):
    w = fenetre(grande)
    touche(w, cle, mods)
    assert w.dernier_menu.isVisible()
    w.dernier_menu.close()


def test_e1_20_menu(fenetre, grande):
    w = fenetre(grande)
    m = w.menu_image(QPoint(10, 10))
    assert [(a.text(), a.data()) for a in m.actions() if not a.isSeparator()] == [
        ('1:1', '1'), ('Image entière', 'Ctrl+0'), ('Comparer avec…', 'C'),
        ('Enregistrer une copie…', ''), ('Copier le chemin', ''), ('Ouvrir le dossier', '')]
    m.actions()[7].trigger()
    assert QApplication.clipboard().text() == str(grande)
    ouverts = []
    w.ouvrir_dossier = ouverts.append
    w.menu_image(QPoint()).actions()[8].trigger()
    assert ouverts == [str(grande)]


def test_e1_20_clic_droit_ouvre_le_menu(fenetre, grande):
    from PySide6.QtGui import QContextMenuEvent

    w = fenetre(grande)
    pos = QPoint(30, 40)
    QApplication.sendEvent(w.vue, QContextMenuEvent(QContextMenuEvent.Mouse, pos, w.vue.mapToGlobal(pos)))
    assert w.dernier_menu.isVisible()
    w.dernier_menu.close()


def test_e1_21_fond_et_plein_ecran(fenetre, ecrire):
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
    w.b_plein.click()
    assert w.isFullScreen()
    touche(w, Qt.Key_F)
    assert not w.isFullScreen()


@pytest.mark.parametrize('cle, code', [(Qt.Key_Ampersand, 10), (Qt.Key_1, 10), (Qt.Key_Exclam, 10), (Qt.Key_1, 87)])
def test_e1_22_touche_un(fenetre, grande, cle, code):
    w = fenetre(grande)
    touche(w, cle, code=code)
    assert w.vue.zoom() == 1 and not w.vue.ajuste


@pytest.mark.parametrize('cle, code', [(Qt.Key_Agrave, 19), (Qt.Key_0, 19), (Qt.Key_0, 90)])
@pytest.mark.parametrize('mods', [Qt.NoModifier, Qt.ControlModifier])
def test_e1_22_touche_zero(fenetre, grande, cle, code, mods):
    w = fenetre(grande)
    w.vue.un_pour_un()
    touche(w, cle, mods, code)
    assert w.vue.ajuste


def test_e1_22_pave_sans_verrouillage(fenetre, grande):
    assert {10, 87} <= systeme.CODES_UN
    w = fenetre(grande)
    touche(w, Qt.Key_End, code=87)    # sans verrouillage numérique, la touche reste Fin
    assert w.vue.ajuste


def test_e1_23_suppr_sans_effet_ni_animation(fenetre, grande):
    w = fenetre(grande)
    avant = sorted(grande.parent.iterdir()), w.vue.zoom(), w.courant
    for cle in (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_F2, Qt.Key_R, Qt.Key_N, Qt.Key_S):
        for mods in (Qt.NoModifier, Qt.ShiftModifier, Qt.ControlModifier):
            touche(w, cle, mods)
    assert (sorted(grande.parent.iterdir()), w.vue.zoom(), w.courant) == avant and grande.exists()
    source = ''.join(f.read_text() for f in (RACINE / 'depoli').glob('*.py'))
    assert not any(m in source for m in ('QPropertyAnimation', 'QVariantAnimation', 'QTimeLine', 'transition'))


def test_e1_24_aucun_bouton_inactif_ni_annonce(fenetre, grande):
    w = fenetre(grande)
    boutons = w.findChildren(QPushButton)
    assert all(b.isEnabled() and b.accessibleName() for b in boutons)
    annonces = ' '.join(f'{b.text()} {b.accessibleName()} {b.toolTip()}' for b in boutons)
    assert not any(mot in annonces for mot in ('mise à jour', 'Windows'))


def test_n08_clavier_et_noms(fenetre, qtbot, grande):
    w = fenetre(grande)
    atteints = set()
    for _ in range(12):
        QApplication.sendEvent(w, QEvent(QEvent.None_))
        w.focusNextChild()
        atteints.add(QApplication.focusWidget() or w.focusWidget())
    assert {w.b_ouvrir, w.b_plein, w.b_un, w.b_ajuster} <= atteints
    assert 'QPushButton:focus' in w.styleSheet()
