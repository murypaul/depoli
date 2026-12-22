"""E10.3 : copier la vue. Références en numpy, sans appeler le code testé."""
import fabrique
import numpy as np
import pytest
import reference
from conftest import GRAND, attendre, pret
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColorSpace
from PySide6.QtWidgets import QApplication

from depoli import rendu, textes
from depoli.interface.vue import COTE, RIDEAU
from depoli.lecture import zones
from outils import pixels, pos_du_pixel, souris, touche


@pytest.fixture(autouse=True)
def presse_papiers_vide():
    QApplication.clipboard().clear()


def copier(w):
    touche(w, Qt.Key_C, Qt.ControlModifier)
    image = QApplication.clipboard().image()
    assert not image.isNull()
    assert image.colorSpace() == QColorSpace(QColorSpace.SRgb)
    return pixels(image)


def ecran_large(_):
    return fabrique.profil('ecran')


def test_e10_03_en_srgb_et_non_dans_l_espace_de_l_ecran(fenetre, ecrire):
    a = fabrique.hasard(200, 300)
    w = fenetre(ecrire('a.tif', a, icc_=fabrique.profil('adobe')), profil_ecran=ecran_large)
    w.vue.un_pour_un()
    copie = copier(w)
    attendu = reference.rendu(a, 'adobe', 'srgb', 255)
    assert copie.shape == a.shape    # la partie visible de l'image, rien autour
    assert np.abs(copie - attendu).max() <= 1
    a_l_ecran = pixels(w.vue.grab())
    (ox, oy) = w.vue.origine()
    assert np.abs(a_l_ecran[oy:oy + 200, ox:ox + 300] - attendu).max() > 5    # l'écran, lui, a son profil
    assert w.flottants.avis.texte.text() == textes.VUE_COPIEE.format(300, 200)


def test_e10_03_partie_visible_au_zoom_et_sans_interface(fenetre, qtbot, ecrire):
    a = fabrique.coordonnees(900, 1200)
    for nom in ('m/a.png', 'm/b.png'):
        ecrire(nom, a)
    w = fenetre(ecrire('m/a.png', a), taille=(901, 700))
    v = w.vue
    v.un_pour_un()
    touche(w, Qt.Key_N)    # pastille « Affichage modifié » posée sur l'image
    QApplication.sendEvent(v, QEvent(QEvent.Enter))    # flèches précédente et suivante
    assert w.flottants.b_suiv.isVisible() and w.flottants.puce.isVisible()
    copie = copier(w)
    ox, oy = v.origine()
    L, H = v.taille()
    assert copie.shape == (H, L, 3)
    attendu = reference.chaine(a[-oy:-oy + H, -ox:-ox + L], 'srgb', 'srgb', 255, negatif=True)
    assert np.abs(copie - attendu).max() <= 1


@pytest.mark.parametrize('mode', [COTE, RIDEAU])
def test_e10_03_comparaison(fenetre, qtbot, ecrire, mode):
    a, b = fabrique.hasard(200, 300), fabrique.hasard(200, 300, graine=5)
    w = fenetre(ecrire('c/a.png', a), taille=(901, 600))
    w.comparer(str(ecrire('c/b.png', b)))
    attendre(qtbot, w)
    w.disposer(mode)
    v = w.vue
    v.un_pour_un()
    copie = copier(w)
    (ox0, oy0), (ox1, _) = v.origine(0), v.origine(1)
    if mode == COTE:
        assert copie.shape == (200, ox1 + 300 - ox0, 3)
        assert np.array_equal(copie[:, :300], a) and np.array_equal(copie[:, -300:], b)
    else:
        coupe = v.coupe() - ox0
        assert copie.shape == a.shape and oy0 >= 0
        assert np.array_equal(copie[:, :coupe], a[:, :coupe]) and np.array_equal(copie[:, coupe:], b[:, coupe:])
        v.coucher(True)
        copie, coupe = copier(w), v.coupe() - oy0
        assert np.array_equal(copie[:coupe], a[:coupe]) and np.array_equal(copie[coupe:], b[coupe:])


def test_e10_03_aides_comprises(fenetre, qtbot, ecrire):
    a = np.full((200, 300, 3), 100, np.uint8)
    a[20:40, 20:40] = 255
    w = fenetre(ecrire('a.png', a))
    v = w.vue
    v.un_pour_un()
    nue = copier(w)
    assert np.array_equal(nue, a)
    w.ecreter()
    pret(qtbot, w)
    v.quadriller(True, colonnes=3, rangees=2)
    aidee = copier(w)
    assert (aidee[30, 30] == (255, 64, 51)).all()    # zone écrêtée
    assert (aidee[150, 100] != nue[150, 100]).any()    # trait de grille
    v.quadriller(False)
    w.ecreter()
    v.mesurer(True)
    v.poser_point(pos_du_pixel(v, 50, 100), 0)
    v.poser_point(pos_du_pixel(v, 200, 100), 0)
    assert (copier(w)[100, 100] != nue[100, 100]).any()    # règle
    v.mesurer(False)
    v.pipeter(True)
    v.pointeur = None
    v.figer(pos_du_pixel(v, 150, 100), 0)
    assert (copier(w)[100, 147] == 255).all()    # cadre de la pipette


def test_e10_03_rendu_exact_pendant_un_mouvement(fenetre, ecrire):
    a = fabrique.hasard(900, 1200, graine=2)
    w = fenetre(ecrire('a.png', a), taille=(801, 601))
    v = w.vue
    v.contraster(60)
    v.zoomer(.51 / v.zoom())
    v.repaint()
    assert v._repos.isActive()    # l'écran montre un rendu approché
    a_l_ecran = v.composer()[0].copy()
    exact = rendu.rendre(v.image, rendu.Ecran(), v.affine(0), v.taille()[0] + 1, v.taille()[1] + 1, v.fond,
                         filtres=v.aides[0].filtres)
    assert not np.array_equal(a_l_ecran, exact)
    copie = copier(w)
    ox, oy = v.origine()
    attendu = np.stack([(exact >> d) & 255 for d in (16, 8, 0)], -1).astype(int)
    h, large = copie.shape[:2]
    assert np.array_equal(copie, attendu[max(oy, 0):max(oy, 0) + h, max(ox, 0):max(ox, 0) + large])
    assert np.array_equal(v.composer()[0], a_l_ecran)    # l'écran n'est pas touché


def test_e10_03_ctrl_c_dans_un_champ_copie_le_texte(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(100, 100)))
    w.activateWindow()
    touche(w, Qt.Key_A)
    w.flottants.analyse.b_regle.click()
    champ = w.flottants.analyse.longueur
    champ.setFocus()
    champ.setText('42,5')
    champ.selectAll()
    qtbot.keyClick(champ, Qt.Key_C, Qt.ControlModifier)
    assert QApplication.clipboard().text() == '42,5' and QApplication.clipboard().image().isNull()


def test_e10_03_rien_tant_que_les_zones_manquent(fenetre, qtbot, tmp_path, monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)
    a = fabrique.lisse(900, 1300)
    w = fenetre(budget=1 << 20)
    w.ouvrir(str(fabrique.pyramide(tmp_path / 'p.tif', a)))
    pret(qtbot, w)
    vrai = zones.Lecteur.demander
    monkeypatch.setattr(zones.Lecteur, 'demander', lambda *x: None)
    w.vue.un_pour_un()
    touche(w, Qt.Key_C, Qt.ControlModifier)
    assert QApplication.clipboard().image().isNull()
    assert w.flottants.avis.texte.text() == textes.COPIE_ATTENDRE
    monkeypatch.setattr(zones.Lecteur, 'demander', vrai)
    w.vue.actualiser()
    pret(qtbot, w)
    assert copier(w).shape[:2] == (w.vue.taille()[1], w.vue.taille()[0]) and w.vue.image.budget < GRAND


def test_e10_03_au_clic_droit(fenetre, ecrire):
    from depoli.interface import menus

    w = fenetre(ecrire('a.png', fabrique.hasard(100, 100)))
    action = next(x for x in menus.menu_image(w, w.vue.rect().center()).actions() if x.text() == textes.COPIER_VUE)
    assert action.data() == 'Ctrl+C'
    action.trigger()
    assert QApplication.clipboard().image().size().width() == 100
    assert (textes.COPIER_VUE, 'Ctrl+C') in textes.TOUCHES


def test_e10_03_loupe_comprise(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.coordonnees(900, 1200)))
    v = w.vue
    souris(v, QEvent.MouseMove, v.rect().center(), Qt.NoButton)
    nue = copier(w)
    v.louper(True)
    assert not np.array_equal(copier(w), nue)
