"""E2.1 et E2.6 à E2.11 : aides d'analyse dans la fenêtre."""
import io
import threading

import fabrique
import numpy as np
import pytest
from conftest import attendre
from outils import glisser, molette, pixels, pos_du_pixel, souris, touche
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtWidgets import QApplication, QPushButton

from depoli import analyse, textes
from depoli.vue import DROITE, MIROIR_H

ROUGE, BLEU = (255, 64, 51), (64, 128, 255)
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


def _attendre_analyse(w, qtbot):
    def pret():
        assert not w.analyse.occupe()
        assert w.vue.image.marques is not None

    qtbot.waitUntil(pret, timeout=5000)
    QApplication.processEvents()


def _centre(w):
    """Pixel du fichier affiché au centre de la fenêtre."""
    v = w.vue
    d = v.devicePixelRatioF()
    return v.pixel_sous(QPoint(int(v.width() * d / 2 / d), int(v.height() * d / 2 / d)))


def _zone(w):
    """La vue sans ses éléments flottants, et le rectangle de l'image dans cette capture."""
    (ox, oy), z, (L, H) = w.vue.origine(), w.vue.zoom(), w.vue.dims()
    w.puce.hide()
    return pixels(w.vue.grab()), (ox, oy, round(L * z), round(H * z))


@pytest.mark.parametrize('taille', [(801, 601), (900, 700), (901, 700), (900, 701)])
def test_e2_01_rotations_et_retournements_au_pixel(fenetre, ecrire, taille):
    a = fabrique.hasard(90, 131)
    w = fenetre(ecrire('a.png', a), taille=taille)
    for suite in SUITES:
        touche(w, Qt.Key_Backspace)
        attendu = _faire(w, suite, a)
        capture, (ox, oy, L, H) = _zone(w)
        assert (L, H) == attendu.shape[1::-1] and w.vue.zoom() == 1, suite
        assert np.array_equal(capture[oy:oy + H, ox:ox + L], attendu), suite


@pytest.mark.parametrize('suite', SUITES)
@pytest.mark.parametrize('taille', [(801, 601), (900, 700)])
def test_e2_01_un_pour_un_et_valeur_lue_dans_toute_orientation(fenetre, ecrire, suite, taille):
    a = fabrique.hasard(1500, 2000)
    w = fenetre(ecrire('a.tif', a), taille=taille)
    attendu = _faire(w, suite, a)
    v = w.vue
    vise = v.rect().center() + QPoint(-90, -60)
    avant = v.pixel_sous(vise)
    v.un_pour_un(vise)
    assert v.zoom() == 1 and _centre(w) == avant    # le point cliqué est passé au centre
    capture, (ox, oy, L, H) = _zone(w)
    haut, large = capture.shape[:2]
    y, x = slice(max(oy, 0), min(oy + H, haut)), slice(max(ox, 0), min(ox + L, large))
    assert np.array_equal(capture[y, x], attendu[y.start - oy:y.stop - oy, x.start - ox:x.stop - ox])
    for pos in (QPoint(0, 0), QPoint(31, 57), QPoint(large - 1, haut - 1)):
        lu = v.lire(pos)
        if lu is not None:
            assert lu['valeurs'] == list(a[lu['y'], lu['x']]) == list(capture[pos.y(), pos.x()])


@pytest.mark.parametrize('suite', ['R', 'r', 'H', 'V', 'HR'])
def test_e2_01_gestes_dans_le_repere_de_l_ecran(fenetre, ecrire, suite):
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


def test_e2_01_le_centre_reste_en_tournant(fenetre, ecrire):
    w = fenetre(ecrire('a.tif', fabrique.hasard(1500, 2000)))
    w.vue.un_pour_un(w.vue.rect().center() + QPoint(-90, -60))
    centre, origine = _centre(w), w.vue.origine()
    for cle in (Qt.Key_R, Qt.Key_H, Qt.Key_R, Qt.Key_V, Qt.Key_R, Qt.Key_R):
        touche(w, cle)
        assert _centre(w) == centre
    touche(w, Qt.Key_Backspace)
    assert w.vue.origine() == origine and not w.vue.modifie


def test_e2_01_reduit_retourne(fenetre, ecrire):
    """À 50 %, le retournement est le miroir exact de l'image réduite, sans décalage d'échantillon."""
    w = fenetre(ecrire('a.tif', fabrique.hasard(800, 1200)), taille=(900, 700))
    w.vue.zoomer(.5 / w.vue.zoom())
    capture, (ox, oy, L, H) = _zone(w)
    droit = capture[oy:oy + H, ox:ox + L]
    w.vue.tourner(MIROIR_H)
    capture, _ = _zone(w)
    assert np.array_equal(capture[oy:oy + H, ox:ox + L], droit[:, ::-1])


def test_e2_02_e2_03_curseurs(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    assert (w.exposition.minimum(), w.exposition.maximum(), w.exposition.singleStep()) == (-40, 40, 1)
    assert (w.contraste.minimum(), w.contraste.maximum()) == (-100, 100)
    w.exposition.setValue(13)
    w.contraste.setValue(-35)
    assert (w.vue.reglages.exposition, w.vue.reglages.contraste) == (1.3, -35)
    assert (w.v_exposition.text(), w.v_contraste.text()) == ('+1,3 IL', '-35')
    for curseur in (w.exposition, w.contraste):    # E2.6 : double-clic, zéro
        souris(curseur, QEvent.MouseButtonDblClick, curseur.rect().center())
        assert curseur.value() == 0
    assert not w.vue.modifie and w.v_exposition.text() == '0,0 IL'
    souris(w.exposition, QEvent.MouseButtonPress, QPoint(w.exposition.width() - 1, 10))    # clic : place
    souris(w.exposition, QEvent.MouseButtonRelease, QPoint(w.exposition.width() - 1, 10))
    assert w.exposition.value() == 40


def test_e2_02_fleches_sur_un_curseur(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(30, 30))
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    touche(w.exposition, Qt.Key_Right)
    assert w.exposition.value() == 1 and w.courant.endswith('a.png')


@pytest.mark.parametrize('cle', [Qt.Key_R, Qt.Key_H, Qt.Key_V, Qt.Key_N, Qt.Key_M, 'exposition', 'contraste'])
def test_e2_06_pastille_et_retablir(fenetre, ecrire, cle):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    assert not w.puce.isVisible()
    for retablir in (lambda: touche(w, Qt.Key_Backspace), w.b_retablir.click):
        if isinstance(cle, str):
            getattr(w, cle).setValue(10)
        else:
            touche(w, cle)
        assert w.puce.isVisible() and w.vue.modifie
        assert textes.MODIFIE in [x.text() for x in w.puce.children() if hasattr(x, 'text')]
        retablir()
        assert not w.puce.isVisible() and not w.vue.modifie
        assert not any(b.isChecked() for b in (w.b_miroir_h, w.b_miroir_v, w.b_negatif, w.b_gris))


def test_e2_06_plein_ecran_sans_elements_flottants(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    for cle in (Qt.Key_N, Qt.Key_G, Qt.Key_I, Qt.Key_F):
        touche(w, cle)
    assert not any(x.isVisible() for x in (w.puce, w.pas, w.infos, w.bas))
    touche(w, Qt.Key_Escape)
    assert all(x.isVisible() for x in (w.puce, w.pas, w.infos, w.bas))


def test_e2_06_boutons_de_la_barre(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 40)))
    w.b_droite.click()
    assert w.vue.dims() == (30, 40)
    w.b_miroir_h.click()
    w.b_droite.click()    # après un quart de tour, le retournement est devenu vertical
    assert (w.b_miroir_h.isChecked(), w.b_miroir_v.isChecked()) == (False, True)
    w.b_gauche.click()
    assert w.b_miroir_h.isChecked()
    for b, champ in ((w.b_negatif, 'negatif'), (w.b_gris, 'gris')):
        b.click()
        assert b.isChecked() and getattr(w.vue.reglages, champ)


def test_e2_07_grille_suit_zoom_et_rotation(fenetre, ecrire):
    w = fenetre(ecrire('a.png', np.full((200, 300, 3), 90, np.uint8)))
    assert not w.pas.isVisible()
    touche(w, Qt.Key_G)
    assert w.pas.isVisible() and w.b_grille.isChecked() and not w.vue.modifie
    for preparer in (lambda: None, lambda: w.vue.zoomer(1.5), lambda: w.vue.tourner(DROITE)):
        preparer()
        (ox, oy), z, (L, H) = w.vue.origine(), w.vue.zoom(), w.vue.dims()
        xs, ys = w.vue.lignes_grille()
        assert (len(xs), len(ys)) == (7, 5) and xs[0] == ox and ys[0] == oy
        assert xs[3] == int(ox + z * L / 2) and ys[2] == int(oy + z * H / 2)
        capture = pixels(w.vue.grab())
        y = (ys[1] + ys[2]) // 2    # entre deux rangées, sous la pastille : seules les colonnes traversent
        trait = [x for x in range(xs[0] + 3, xs[-1] - 3) if capture[y, x, 0] > 180]
        assert trait == xs[1:-1]
    assert w.vue.dims() == (200, 300)


def test_e2_07_nombres_bornes_et_conserves(fenetre, ecrire):
    chemin = ecrire('a.png', fabrique.hasard(200, 300))
    w = fenetre(chemin)
    touche(w, Qt.Key_G)
    moins_c, plus_c, moins_r, plus_r = w.b_pas
    for _ in range(60):
        plus_c.click()
        moins_r.click()
    assert (w.vue.colonnes, w.vue.rangees) == (50, 1)
    assert [v.text() for v in w.v_grille] == ['50', '1']
    moins_c.click()
    plus_r.click()
    w.close()
    from depoli.fenetre import Fenetre

    suivante = Fenetre(profil_ecran=lambda e: None)
    assert (suivante.vue.colonnes, suivante.vue.rangees) == (49, 2) and not suivante.vue.grille
    suivante.close()


@pytest.fixture
def paire(ecrire):
    ecrire('p/b.tif', fabrique.hasard(3000, 1000, graine=1))
    return ecrire('p/a.tif', fabrique.hasard(1500, 2000))


def test_e2_08_garder(fenetre, qtbot, paire):
    w = fenetre(paire)
    touche(w, Qt.Key_K)
    assert w.b_garder.isChecked()
    w.vue.un_pour_un()
    w.vue.zoomer(2)
    w.vue.deplacer(150, -90)
    touche(w, Qt.Key_R)
    touche(w, Qt.Key_N)
    w.exposition.setValue(7)
    (cx, cy), (L, H) = w.vue.centre(), w.vue.dims()
    etat = w.vue.zoom(), w.vue.pose, w.vue.reglages
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.courant.endswith('b.tif') and w.vue.dims() == (3000, 1000) != (L, H)
    assert (w.vue.zoom(), w.vue.pose, w.vue.reglages) == etat
    assert w.vue.centre() == pytest.approx((cx / L * 3000, cy / H * 1000))
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert w.vue.centre() == pytest.approx((cx, cy))


def test_e2_08_sans_garder_image_entiere_sans_reglage(fenetre, qtbot, paire):
    w = fenetre(paire)
    w.vue.un_pour_un()
    for cle in (Qt.Key_R, Qt.Key_H, Qt.Key_N, Qt.Key_M, Qt.Key_G):
        touche(w, cle)
    w.contraste.setValue(20)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.ajuste and not w.vue.modifie and w.vue.grille    # la grille n'est pas un réglage
    assert w.contraste.value() == 0 and not w.puce.isVisible()


def test_e2_08_garder_a_travers_un_fichier_illisible(fenetre, qtbot, ecrire, tmp_path):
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
    assert w.courant.endswith('c.png') and w.vue.zoom() == 1 and w.vue.reglages.negatif
    assert w.vue.centre() == centre


def _infos(w):
    return {libelle: valeur for libelle, valeur in w.infos.lignes}


def test_e2_09_informations_d_un_tiff(fenetre, qtbot, ecrire):
    a = fabrique.hasard(600, 900, 3, np.uint16)
    chemin = ecrire('a.tif', a, icc_=fabrique.profil('adobe'), compression='lzw', resolution=(300, 300),
                    resolutionunit='INCH')
    w = fenetre(chemin, profil_ecran=lambda e: (fabrique.profil('ecran'), 'colord'))
    assert not w.infos.isVisible()
    touche(w, Qt.Key_I)
    _attendre_analyse(w, qtbot)
    assert w.infos.isVisible() and w.b_infos.isChecked()
    assert _infos(w) == {
        'Fichier': 'a.tif', 'Dimensions': '900 × 600', 'Définition': '0,5 Mpx', 'Profondeur': '16 bits par canal',
        'Format': 'TIFF', 'Compression': 'LZW', 'Poids': f'{chemin.stat().st_size / 1e6:.1f} Mo'.replace('.', ','),
        'Profil du fichier': 'adobe (incorporé)', "Profil de l'écran": 'ecran (colord)',
        'Résolution': '300 ppp', "Taille d'impression": '7,6 × 5,1 cm'}
    attendu = [np.histogram(a[:, :, c] >> 8, 256, (0, 256))[0] for c in range(3)]
    assert np.array_equal(w.infos.histogramme.valeurs, attendu)
    assert not w.infos.histogramme.grab().isNull()
    touche(w, Qt.Key_I)
    assert not w.infos.isVisible()


def _jpeg(chemin, **options):
    flux = io.BytesIO()
    Image.fromarray(fabrique.hasard(20, 30)).save(flux, 'JPEG', **options)
    chemin.write_bytes(flux.getvalue())
    return chemin


def test_e2_09_resolution_lue_ou_ligne_absente(fenetre, qtbot, ecrire, tmp_path):
    exif = Image.Exif()
    exif[0x010f] = 'fabricant'    # EXIF sans résolution : Pillow en inventerait une de 72 ppp
    w = fenetre(_jpeg(tmp_path / 'sans.jpg', exif=exif))
    touche(w, Qt.Key_I)
    cas = [(tmp_path / 'sans.jpg', None)]
    (tmp_path / 'j').mkdir()
    cas.append((_jpeg(tmp_path / 'j' / 'x.jpg', dpi=(240, 240)), '240 ppp'))
    cas.append((ecrire('t/sans.tif', fabrique.hasard(20, 30)), None))
    cas.append((ecrire('c/cm.tif', fabrique.hasard(20, 30), resolution=(100, 200), resolutionunit='CENTIMETER'),
                '254 × 508 ppp'))
    cas.append((ecrire('p/sans.png', fabrique.hasard(20, 30)), None))
    (tmp_path / 'q').mkdir()
    Image.fromarray(fabrique.hasard(20, 30)).save(tmp_path / 'q' / 'r.png', dpi=(600, 600))
    cas.append((tmp_path / 'q' / 'r.png', '600 ppp'))
    for chemin, attendu in cas:
        w.ouvrir(str(chemin))
        attendre(qtbot, w)
        assert _infos(w).get('Résolution') == attendu, chemin
        assert ("Taille d'impression" in _infos(w)) == (attendu is not None)
        assert _infos(w)["Profil de l'écran"] == textes.SANS_PROFIL_ECRAN
        assert _infos(w)['Profil du fichier'] == textes.PROFIL_SUPPOSE


def test_e2_09_analyse_hors_du_fil_de_l_interface(fenetre, qtbot, ecrire, monkeypatch):
    fils, vraie = [], analyse.analyser
    monkeypatch.setattr(analyse, 'analyser', lambda i: (fils.append(threading.current_thread()), vraie(i)))
    w = fenetre(ecrire('a.png', fabrique.hasard(40, 40)))
    assert not fils    # rien n'est calculé tant que rien ne le montre
    touche(w, Qt.Key_I)
    _attendre_analyse(w, qtbot)
    assert fils and threading.main_thread() not in fils


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e2_10_un_seul_pixel_dans_24_mpx(fenetre, qtbot, tmp_path, dtype):
    import tifffile

    maxi = np.iinfo(dtype).max
    a = np.full((4000, 6000, 3), maxi // 2, dtype)
    a[1234, 4321, 1] = maxi
    a[3999, 5999, 2] = 0    # dernier pixel : au bord
    a[0, 0, 0] = 0
    a[10, 10] = maxi - 1, 1, maxi // 2    # proche des extrêmes : pas écrêté
    tifffile.imwrite(tmp_path / 'a.tif', a, photometric='rgb')
    w = fenetre(tmp_path / 'a.tif', taille=(900, 700))
    assert w.vue.zoom() < .2
    bouton = next(b for b in w.findChildren(QPushButton) if b.text() == textes.ECRETEES)
    bouton.click()
    _attendre_analyse(w, qtbot)
    assert w.legende.text() and w.legende.complet == textes.LEGENDE_ECRETEES
    for zoom in (None, .51, .07):
        if zoom:
            w.vue.zoomer(zoom / w.vue.zoom())
        for suite in (None, DROITE):
            if suite:
                w.vue.tourner(suite)
            capture = pixels(w.vue.grab())
            rouges, bleus = (capture == ROUGE).all(2).sum(), (capture == BLEU).all(2).sum()
            if zoom != .51:
                assert 1 <= rouges <= 4 and 2 <= bleus <= 8, (zoom, suite, rouges, bleus)
        w.vue.retablir()
    w.vue.un_pour_un(pos_du_pixel(w.vue, 0, 0))
    bouton.click()
    assert not (pixels(w.vue.grab()) == ROUGE).all(2).any() and not w.legende.isVisible()


def test_e2_10_marques_au_un_pour_un_et_alpha_ignore(fenetre, qtbot, ecrire):
    a = np.full((40, 60, 4), 100, np.uint8)
    a[:, :, 3] = 255    # l'alpha au maximum n'est pas un écrêtage
    a[5, 7, 0] = 255
    a[9, 11, :3] = 0, 255, 100    # les deux : la haute lumière l'emporte
    a[20, 30, 2] = 0
    w = fenetre(ecrire('a.png', a))
    w.vue.ecreter(True)
    w._renseigner()
    _attendre_analyse(w, qtbot)
    capture, (ox, oy, L, H) = _zone(w)
    zone = capture[oy:oy + H, ox:ox + L]
    assert [tuple(p) for p in np.argwhere((zone == ROUGE).all(2))] == [(5, 7), (9, 11)]
    assert [tuple(p) for p in np.argwhere((zone == BLEU).all(2))] == [(20, 30)]


def test_e2_10_gris(fenetre, qtbot, ecrire):
    a = np.full((20, 20), 100, np.uint16)
    a[3, 4], a[5, 6] = 65535, 0
    w = fenetre(ecrire('g.tif', a))
    touche(w, Qt.Key_I)
    w.vue.ecreter(True)
    _attendre_analyse(w, qtbot)
    assert w.infos.histogramme.valeurs.shape == (1, 256)
    assert w.vue.image.marques[0][3, 4] == 2 and w.vue.image.marques[0][5, 6] == 1
    assert w.vue.image.marques[0].sum() == 3


def test_e2_11_raccourcis(fenetre, qtbot, ecrire):
    ecrire('b.png', fabrique.hasard(30, 30))
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    for ouvrir, fermer in ((lambda: touche(w, Qt.Key_F1), lambda: touche(w, Qt.Key_Escape)),
                           (w.b_aide.click, w.aide.fermer.click), (w.b_aide.click, lambda: touche(w, Qt.Key_F1))):
        ouvrir()
        assert w.aide.isVisible()
        touche(w, Qt.Key_Right)    # rien n'agit derrière
        touche(w, Qt.Key_N)
        assert w.courant.endswith('a.png') and not w.vue.modifie
        fermer()
        assert not w.aide.isVisible()
    affiche = ' '.join(f'{a} {t}' for a, t in textes.TOUCHES)
    for mot in ('R, Maj+R', 'Négatif', 'Grille', 'Garder', 'Informations', 'Retour arrière', 'F1'):
        assert mot in affiche
    assert not any(mot in affiche for mot in ('Enregistrer', 'copie'))


def test_e2_11_aide_sans_image(fenetre):
    w = fenetre()
    touche(w, Qt.Key_F1)
    assert w.aide.isVisible()


def test_barre_dans_900_de_large(fenetre, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)), taille=(900, 600))
    touche(w, Qt.Key_I)
    assert w.width() == 900 and w.minimumSizeHint().width() <= 900
    elements = (w.b_un, w.b_ajuster, w.b_gauche, w.b_miroir_v, w.exposition, w.contraste, w.v_contraste,
                w.b_negatif, w.b_gris, w.b_grille, w.b_garder)
    for e in elements:
        assert e.isVisible() and e.width() >= e.minimumSizeHint().width()
        assert w.bas.rect().contains(e.rect().translated(e.mapTo(w.bas, QPoint()))), e.accessibleName()
    w.resize(1600, 700)
    QApplication.processEvents()
    assert w.bas.height() < 60    # une seule ligne quand la place suffit


def test_e2_10_legende_entiere_dans_900_de_large(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)), taille=(900, 600))
    w.vue.ecreter(True)
    w._renseigner()
    _attendre_analyse(w, qtbot)
    souris(w.vue, QEvent.MouseMove, w.vue.rect().center(), Qt.NoButton)
    QApplication.processEvents()
    assert w.legende.isVisible() and w.legende.text() == textes.LEGENDE_ECRETEES


def test_menu_desactive_sans_image(fenetre, qtbot, tmp_path):
    (tmp_path / 'x.png').write_bytes(b'rien')
    w = fenetre(tmp_path / 'x.png')
    actions = [a for a in w.menu_image(QPoint()).actions() if not a.isSeparator()]
    assert [a.isEnabled() for a in actions] == [False, False, True, False, True, True]
    assert 'QMenu::item:disabled' in w.styleSheet()
