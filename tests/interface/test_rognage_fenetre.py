"""Lot 19, fenêtre : l'outil « Rogner », son cadre, son panneau et le dialogue de copie."""
import fabrique
import imagecodecs
import numpy as np
import pytest
import tifffile
from conftest import attendre, pret
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from depoli import copie, systeme, textes
from depoli.cadre import Cadre
from depoli.interface import menus
from depoli.lecture import fichier, memoire
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V
from outils import lire_tiff, molette, pixels, pos_du_pixel, souris, touche

EXIF = {1: lambda a: a, 2: np.fliplr, 3: lambda a: a[::-1, ::-1], 4: np.flipud, 5: lambda a: a.swapaxes(0, 1),
        6: lambda a: np.rot90(a, -1), 7: lambda a: a[::-1, ::-1].swapaxes(0, 1), 8: np.rot90}
POSES = [(), (DROITE,), (DROITE, DROITE), (GAUCHE,), (MIROIR_H,), (MIROIR_V,), (MIROIR_H, DROITE),
         (MIROIR_V, DROITE)]


def tirer(vue, depart, arrivee, bouton=Qt.LeftButton):
    souris(vue, QEvent.MouseButtonPress, depart, bouton)
    souris(vue, QEvent.MouseMove, arrivee, bouton)
    souris(vue, QEvent.MouseButtonRelease, arrivee, bouton)


def tracer(w, x0, y0, x1, y1):
    tirer(w.vue, pos_du_pixel(w.vue, x0, y0), pos_du_pixel(w.vue, x1, y1))


def ouvrir(fenetre, ecrire, a=None, taille=(1000, 700), nom='a.png', **options):
    """Image entière au 100 % : un pixel de l'image par pixel d'écran."""
    a = fabrique.hasard(300, 400) if a is None else a
    w = fenetre(ecrire(nom, a, **options), taille=taille)
    assert w.vue.zoom() == 1
    touche(w, Qt.Key_X)
    return w, a


def vu(w):
    return w.vue.rognage.vu()


def test_e19_01_touche_bouton_menu(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    outil = w.vue.rognage
    assert outil.en_cours and w.bas.b_rogner.isChecked() and w.flottants.rognage.isVisible()
    touche(w, Qt.Key_X)
    assert not outil.actif and not w.flottants.rognage.isVisible()
    w.bas.b_rogner.click()
    assert outil.en_cours
    touche(w, Qt.Key_X)
    entree = next(a for a in menus.menu_image(w, QPointF(10, 10)).actions() if a.text() == textes.ROGNER)
    assert entree.data() == 'X'
    entree.trigger()
    assert outil.en_cours


def test_e19_01_pas_en_comparaison(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    w.comparer(str(ecrire('b.png', fabrique.hasard(300, 400, graine=2))))
    attendre(qtbot, w)
    assert not w.vue.rognage.actif and not w.bas.b_rogner.isVisible() and not w.flottants.rognage.isVisible()
    assert textes.ROGNER not in [a.text() for a in menus.menu_image(w, QPointF(10, 10)).actions()]
    avant = w.vue.actif
    touche(w, Qt.Key_X)    # X garde son sens : la bascule
    assert w.vue.mode == 'bascule' and w.vue.actif != avant and not w.vue.rognage.actif
    w.fermer_comparaison()
    assert w.bas.b_rogner.isVisible()


def test_e19_01_pas_de_rognage_d_un_rti(fenetre, qtbot, ptm):
    w = fenetre(ptm)
    touche(w, Qt.Key_X)
    assert not w.vue.rognage.actif and not w.bas.b_rogner.isEnabled()
    assert textes.ROGNER not in [a.text() for a in menus.menu_image(w, QPointF(10, 10)).actions()]


@pytest.mark.parametrize('valeur', [0, 128, 255])
def test_e19_01_exterieur_assombri_interieur_exact(fenetre, qtbot, ecrire, valeur):
    a = fabrique.hasard(300, 400)
    a[:, :200] = valeur    # moitié unie : claire, grise ou noire
    w, _ = ouvrir(fenetre, ecrire, a)
    w.flottants.rognage.hide()
    avant = pixels(w.vue.grab())
    tracer(w, 100, 50, 299, 249)
    w.flottants.rognage.hide()
    apres = pixels(w.vue.grab())
    ox, oy = w.vue.origine()
    dedans = slice(oy + 50, oy + 250), slice(ox + 100, ox + 300)
    np.testing.assert_array_equal(apres[dedans], avant[dedans])
    dehors = slice(oy + 260, oy + 300), slice(ox, ox + 400)    # image hors du cadre, loin des poignées
    assert (apres[dehors] <= avant[dehors]).all()
    assert apres[dehors].mean() < .6 * avant[dehors].mean()
    np.testing.assert_array_equal(apres[oy - 20:oy - 12, ox:ox + 400], avant[oy - 20:oy - 12, ox:ox + 400])
    # deux filets au dehors, un clair et un sombre : le bord se voit sur toute valeur
    y = oy + 100
    assert list(apres[y, ox + 99]) == [255] * 3 and list(apres[y, ox + 98]) == [0] * 3
    assert list(apres[y, ox + 300]) == [255] * 3 and list(apres[y, ox + 301]) == [0] * 3
    # la vue copiée ne porte rien de l'interface
    image, _ = w.vue.instantane()
    np.testing.assert_array_equal(pixels(image), avant[oy:oy + 300, ox:ox + 400])


def test_e19_02_tracer_reprendre_deplacer_retracer(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    v = w.vue
    tracer(w, 100, 50, 199, 149)
    assert vu(w) == Cadre(100, 50, 100, 100)
    # côtés et coins ; le bord droit est à x = 200, hors du cadre
    bord = QPoint(v.origine()[0] + 200, v.origine()[1] + 100)
    tirer(v, bord, bord + QPoint(30, 40))
    assert vu(w) == Cadre(100, 50, 130, 100)
    tirer(v, pos_du_pixel(v, 100, 100), pos_du_pixel(v, 99, 100))    # un seul pixel suffit
    assert vu(w) == Cadre(99, 50, 131, 100)
    coin = QPoint(v.origine()[0] + 99, v.origine()[1] + 50)
    tirer(v, coin, coin + QPoint(-9, -10))
    assert vu(w) == Cadre(90, 40, 140, 110)
    # par l'intérieur, sans sortir de l'image
    tirer(v, pos_du_pixel(v, 150, 100), pos_du_pixel(v, 170, 90))
    assert vu(w) == Cadre(110, 30, 140, 110)
    tirer(v, pos_du_pixel(v, 150, 100), pos_du_pixel(v, 390, 290))
    assert vu(w) == Cadre(260, 190, 140, 110)
    # depuis l'extérieur : un autre cadre ; hors de l'image, ramené au bord
    tirer(v, pos_du_pixel(v, 10, 10), QPoint(2, 2))
    assert vu(w) == Cadre(0, 0, 11, 11)
    tracer(w, 20, 30, 20, 30)    # un appui immobile ne trace rien
    assert vu(w) == Cadre(0, 0, 11, 11)


def test_e19_02_un_clic_ne_detruit_pas(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    tracer(w, 100, 50, 199, 149)
    points = [pos_du_pixel(w.vue, *p) for p in ((150, 100), (300, 250), (100, 100))]
    for point in (*points, QPoint(3, 3)):
        souris(w.vue, QEvent.MouseButtonPress, point)
        souris(w.vue, QEvent.MouseButtonRelease, point)
        assert vu(w) == Cadre(100, 50, 100, 100)
        w.vue.tout()


def test_e19_02_fleches(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(30, 30))
    w, _ = ouvrir(fenetre, ecrire)
    courant = w.navigation.courant
    tracer(w, 100, 50, 199, 149)
    touche(w, Qt.Key_Right)
    touche(w, Qt.Key_Down, Qt.ShiftModifier)
    assert vu(w) == Cadre(101, 60, 100, 100) and w.navigation.courant == courant
    for _ in range(40):
        touche(w, Qt.Key_Left, Qt.ShiftModifier)
        touche(w, Qt.Key_Up, Qt.ShiftModifier)
    assert vu(w) == Cadre(0, 0, 100, 100)
    # sans cadre, les flèches passent d'une image à l'autre
    w.vue.rognage.retirer()
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.navigation.courant != courant and w.vue.rognage.cadre is None


def test_e19_03_panneau(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    p = w.flottants.rognage
    champs = lambda: [p.champs[c].text() for c in ('x', 'y', 'largeur', 'hauteur')]    # noqa: E731
    assert champs() == ['0', '0', '400', '300'] and p.consigne.text() == textes.ROGNAGE_TRACER
    assert not p.b_retirer.isEnabled() and not p.b_enregistrer.isEnabled()
    tracer(w, 100, 50, 199, 149)
    assert champs() == ['100', '50', '100', '100'] and p.consigne.text() == textes.ROGNAGE_VUE

    def ecrire_champ(champ, texte):
        saisie = p.champs[champ]
        saisie.setFocus()
        saisie.selectAll()
        qtbot.keyClicks(saisie, texte)
        qtbot.keyClick(saisie, Qt.Key_Return)

    for champ, texte, attendu in (('x', '350', Cadre(350, 50, 50, 100)), ('largeur', '80', Cadre(320, 50, 80, 100)),
                                  ('y', '7', Cadre(320, 7, 80, 100)), ('hauteur', '9999', Cadre(320, 0, 80, 300))):
        ecrire_champ(champ, texte)
        assert vu(w) == attendu, champ
        assert champs() == [str(v) for v in attendu]
        assert w.copies.dialogue is None    # Entrée dans un champ valide la valeur, rien de plus
    p.b_retirer.click()
    assert w.vue.rognage.cadre is None and champs() == ['0', '0', '400', '300']
    touche(w, Qt.Key_Return)    # sans cadre, Entrée n'ouvre rien
    assert w.copies.dialogue is None
    tracer(w, 1, 1, 10, 10)
    touche(w, Qt.Key_Return)
    assert w.copies.dialogue.isVisible() and w.copies.dialogue.c_cadre.isChecked()
    w.copies.dialogue.reject()
    p.b_enregistrer.click()
    assert w.copies.dialogue.isVisible()
    w.copies.dialogue.reject()


def espace(w, enfoncee):
    e = QKeyEvent(QEvent.KeyPress if enfoncee else QEvent.KeyRelease, Qt.Key_Space, Qt.NoModifier, ' ')
    QApplication.sendEvent(w, e)


def test_e19_03_zoom_et_deplacement_dans_l_outil(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(1500, 2000)), taille=(800, 600))
    v = w.vue
    touche(w, Qt.Key_X)
    tirer(v, QPoint(200, 150), QPoint(400, 300))
    cadre = vu(w)
    molette(v, QPoint(300, 200), 2)
    assert v.zoom() > v.zoom_ajuste()
    touche(w, Qt.Key_1)
    assert v.zoom() == 1 and vu(w) == cadre
    centre = v.centre()
    tirer(v, QPoint(300, 200), QPoint(250, 180), Qt.MiddleButton)
    assert v.centre() == (centre[0] + 50, centre[1] + 20) and vu(w) == cadre
    espace(w, True)
    assert v.cursor().shape() == Qt.OpenHandCursor
    tirer(v, QPoint(300, 200), QPoint(350, 220))    # par-dessus le cadre ou non : la vue seule bouge
    assert v.centre() == centre and vu(w) == cadre
    espace(w, False)
    assert v.cursor().shape() != Qt.OpenHandCursor
    # au 100 %, un bord se règle au pixel
    v._placer(1.0, cadre.x, cadre.y + cadre.hauteur / 2)
    bord = QPoint(v.origine()[0] + cadre.x - 1, v.height() // 2)
    tirer(v, bord, bord + QPoint(3, 0))
    assert vu(w) == Cadre(cadre.x + 3, cadre.y, cadre.largeur - 3, cadre.hauteur)
    v.louper(True)
    assert v.composer_loupe() is None or v.composer_loupe()[0].shape == (321, 321)
    v.louper(False)


def test_e19_04_echap_et_memoire_par_image(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(300, 400, graine=3))
    w, _ = ouvrir(fenetre, ecrire)
    tracer(w, 100, 50, 199, 149)
    touche(w, Qt.Key_PageDown)
    attendre(qtbot, w)
    assert w.vue.rognage.cadre is None and w.vue.rognage.en_cours
    tracer(w, 1, 2, 3, 4)
    touche(w, Qt.Key_Escape)
    assert not w.vue.rognage.actif and w.vue.rognage.cadre == Cadre(1, 2, 3, 3)
    touche(w, Qt.Key_PageUp)
    attendre(qtbot, w)
    touche(w, Qt.Key_Backspace)    # rétablir l'affichage ne retire pas le cadre
    touche(w, Qt.Key_X)
    assert vu(w) == Cadre(100, 50, 100, 100)


@pytest.mark.parametrize('orientation', range(1, 9))
def test_e19_04_memes_pixels_sous_toute_pose(fenetre, qtbot, ecrire, tmp_path, orientation):
    """Tracé à l'écran sous chaque pose : la copie rend les pixels vus dans le cadre, et les autres poses les
    suivent."""
    brut = fabrique.hasard(90, 130)
    w, _ = ouvrir(fenetre, ecrire, brut, orientation=orientation, taille=(700, 500))
    v = w.vue
    for k, gestes in enumerate(POSES):
        v.retablir()
        v.tout()
        for g in gestes:
            v.tourner(g)
        v.rognage.retirer()
        w.flottants.rognage.hide()
        ox, oy = v.origine()
        ecran = pixels(v.grab())
        tracer(w, 11, 7, 40, 29)
        garde = v.rognage.cadre
        copie_ = lire_tiff(copie.enregistrer(v.image, tmp_path / f'{k}.tif', v.pose, cadre=garde))[0]
        assert np.abs(copie_.astype(int) - ecran[oy + 7:oy + 30, ox + 11:ox + 41]).max() <= 1, gestes
        for g in (DROITE, MIROIR_V):    # le cadre reste sur les mêmes pixels
            v.tourner(g)
            assert v.rognage.cadre == garde


def test_e19_05_dialogue(fenetre, qtbot, ecrire, tmp_path):
    w, a = ouvrir(fenetre, ecrire)
    tracer(w, 100, 50, 219, 129)
    w.copies.ouvrir()    # depuis l'outil : cochée
    d = w.copies.dialogue
    assert d.c_cadre.isChecked() and d.c_cadre.text() == textes.COPIE_ROGNER.format(120, 80)
    assert textes.COPIE_DIMENSIONS.format(120, 80) in d.format.text()
    assert d.destination == str(tmp_path / 'a_rognage.png') and textes.RESUME_ROGNAGE in d.resume.text().lower()
    d.c_cadre.setChecked(False)
    assert d.destination == str(tmp_path / 'a_copie.png') and d.cadre_choisi() is None
    assert textes.COPIE_DIMENSIONS.format(400, 300) in d.format.text()
    d.reject()
    touche(w, Qt.Key_Escape)
    touche(w, Qt.Key_R)
    w.copies.ouvrir()    # hors de l'outil : décochée ; dimensions sous la rotation
    d = w.copies.dialogue
    assert not d.c_cadre.isChecked() and d.c_cadre.text() == textes.COPIE_ROGNER.format(80, 120)
    assert textes.COPIE_DIMENSIONS.format(300, 400) in d.format.text()
    d.c_cadre.setChecked(True)
    assert textes.COPIE_DIMENSIONS.format(80, 120) in d.format.text()
    d.c_rotation.setChecked(False)
    assert textes.COPIE_DIMENSIONS.format(120, 80) in d.format.text()
    d.c_rotation.setChecked(True)
    with qtbot.waitSignal(w.copies.ecrit, timeout=5000):
        d.accept()
    lu = imagecodecs.png_decode((tmp_path / 'a_rognage.png').read_bytes())    # le format de l'original
    np.testing.assert_array_equal(lu, np.rot90(a[50:130, 100:220], -1))


def test_e19_09_sans_cadre_rien_ne_change(fenetre, qtbot, ecrire, tmp_path):
    w, a = ouvrir(fenetre, ecrire)
    w.copies.ouvrir()
    d = w.copies.dialogue
    assert d.c_cadre is None and d.destination.endswith('a_copie.png')
    assert textes.COPIE_DIMENSIONS.format(400, 300) in d.format.text()
    d.reject()
    touche(w, Qt.Key_Escape)
    avant = pixels(w.vue.grab())
    touche(w, Qt.Key_X)
    tracer(w, 100, 50, 199, 149)
    touche(w, Qt.Key_Escape)
    w.flottants.rognage.hide()
    np.testing.assert_array_equal(pixels(w.vue.grab()), avant)


def test_e19_08_image_trop_grande_pour_l_ecran(fenetre, qtbot, ecrire, tmp_path, monkeypatch):
    """Elle ne s'affiche pas : le cadre se saisit, et la copie rapide n'est plus imposée."""
    a = fabrique.coordonnees(2000, 3000).astype(np.uint16) * 257
    source = ecrire('a.tif', a, rowsperstrip=100, compression='deflate')
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 20_000_000)
    monkeypatch.setattr(fichier, 'DIRECT', 0)
    w = fenetre(source)
    assert w.vue.image is None and w.vue.hors[0] is not None
    w.copies.ouvrir()
    assert w.copies.dialogue.c_rapide.isChecked() and not w.copies.dialogue.c_rapide.isEnabled()
    w.copies.dialogue.reject()
    touche(w, Qt.Key_X)
    p = w.flottants.rognage
    assert p.isVisible() and p.consigne.text() == textes.ROGNAGE_SAISIR
    w.vue.rognage.saisir('largeur', 640)
    w.vue.rognage.saisir('hauteur', 480)
    w.vue.rognage.saisir('x', 1000)
    touche(w, Qt.Key_Return)
    d = w.copies.dialogue
    assert d.c_cadre.isChecked() and d.c_rapide.isEnabled() and not d.c_rapide.isChecked()
    d.c_cadre.setChecked(False)
    assert d.c_rapide.isChecked() and not d.c_rapide.isEnabled()
    d.c_cadre.setChecked(True)
    assert d.c_rapide.isEnabled() and not d.c_rapide.isChecked()
    with qtbot.waitSignal(w.copies.ecrit, timeout=5000):
        d.accept()
    np.testing.assert_array_equal(tifffile.imread(tmp_path / 'a_rognage.tif'), a[0:480, 1000:1640])


def test_e19_08_lue_par_zones(fenetre, qtbot, ecrire, tmp_path):
    a = fabrique.coordonnees(2000, 3000).astype(np.uint16) * 257
    source = ecrire('a.tif', a, tile=(256, 256), compression='adobe_deflate')
    w = fenetre(source, budget=1 << 20)
    pret(qtbot, w)
    touche(w, Qt.Key_X)
    for champ, v in (('largeur', 300), ('hauteur', 200), ('x', 1000), ('y', 500)):
        w.vue.rognage.saisir(champ, v)
    image = w.vue.image
    assert isinstance(image, fichier.zones.HorsMemoire)
    sortie = copie.enregistrer(image, tmp_path / 'c.tif', cadre=w.vue.rognage.cadre)
    np.testing.assert_array_equal(tifffile.imread(sortie), a[500:700, 1000:1300])


def test_e19_03_fermetures(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    tracer(w, 100, 50, 199, 149)
    touche(w, Qt.Key_F)
    assert not w.vue.rognage.actif and not w.flottants.rognage.isVisible()
    touche(w, Qt.Key_F)
    touche(w, Qt.Key_X)
    w.vue.rognage.tenir(True)
    touche(w, Qt.Key_Escape)
    assert not w.vue.rognage.actif and not w.vue.rognage.espace
    assert w.vue.cursor().shape() == Qt.OpenHandCursor


def test_espace_reste_aux_boutons(fenetre, qtbot, ecrire):
    w, _ = ouvrir(fenetre, ecrire)
    w.bas.b_grille.setFocus()
    qtbot.keyClick(w.bas.b_grille, Qt.Key_Space)
    assert w.vue.grille and not w.vue.rognage.espace


def test_molette_et_clic_droit(fenetre, qtbot, ecrire):
    """Le bouton droit ne trace rien."""
    w, _ = ouvrir(fenetre, ecrire)
    e = QMouseEvent(QEvent.MouseButtonPress, QPointF(50, 50), QPointF(50, 50), Qt.RightButton, Qt.RightButton,
                    Qt.NoModifier)
    QApplication.sendEvent(w.vue, e)
    assert w.vue.rognage.cadre is None
