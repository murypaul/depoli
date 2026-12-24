"""Panneau Infos, histogramme et zones écrêtées."""
import io
import threading

import fabrique
import numpy as np
import pytest
from conftest import attendre
from PIL import Image
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QPushButton

from depoli import textes
from depoli.lecture import analyse
from depoli.orientation import DROITE
from outils import pixels, pos_du_pixel, souris, touche, zone_image

ROUGE, BLEU = (255, 64, 51), (64, 128, 255)


def _attendre_analyse(w, qtbot):
    def pret():
        assert not w.navigation.analyse.occupe()
        assert w.vue.image.marques is not None

    qtbot.waitUntil(pret, timeout=5000)
    QApplication.processEvents()




def _infos(w):
    return {libelle: valeur for libelle, valeur in w.infos.lignes}


def test_informations_d_un_tiff(fenetre, qtbot, ecrire):
    a = fabrique.hasard(600, 900, 3, np.uint16)
    chemin = ecrire('a.tif', a, icc_=fabrique.profil('adobe'), compression='lzw', resolution=(300, 300),
                    resolutionunit='INCH')
    w = fenetre(chemin, profil_ecran=lambda e: (fabrique.profil('ecran'), 'colord'))
    assert not w.infos.isVisible()
    touche(w, Qt.Key_I)
    _attendre_analyse(w, qtbot)
    assert w.infos.isVisible() and w.haut.b_infos.isChecked()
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


def test_resolution_lue_ou_ligne_absente(fenetre, qtbot, ecrire, tmp_path):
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


def test_analyse_hors_du_fil_de_l_interface(fenetre, qtbot, ecrire, monkeypatch):
    fils, vraie = [], analyse.analyser
    monkeypatch.setattr(analyse, 'analyser', lambda i: (fils.append(threading.current_thread()), vraie(i)))
    w = fenetre(ecrire('a.png', fabrique.hasard(40, 40)))
    assert not fils    # rien n'est calculé tant que rien ne le montre
    touche(w, Qt.Key_I)
    _attendre_analyse(w, qtbot)
    assert fils and threading.main_thread() not in fils


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_un_seul_pixel_dans_24_mpx(fenetre, qtbot, tmp_path, dtype):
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
    assert w.etat.legende.text() and w.etat.legende.complet == textes.LEGENDE_ECRETEES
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
    assert not (pixels(w.vue.grab()) == ROUGE).all(2).any() and not w.etat.legende.isVisible()


def test_marques_au_un_pour_un_et_alpha_ignore(fenetre, qtbot, ecrire):
    a = np.full((40, 60, 4), 100, np.uint8)
    a[:, :, 3] = 255    # l'alpha au maximum n'est pas un écrêtage
    a[5, 7, 0] = 255
    a[9, 11, :3] = 0, 255, 100    # les deux : la haute lumière l'emporte
    a[20, 30, 2] = 0
    w = fenetre(ecrire('a.png', a))
    w.vue.ecreter(True)
    w._renseigner()
    _attendre_analyse(w, qtbot)
    capture, (ox, oy, L, H) = zone_image(w)
    zone = capture[oy:oy + H, ox:ox + L]
    assert [tuple(p) for p in np.argwhere((zone == ROUGE).all(2))] == [(5, 7), (9, 11)]
    assert [tuple(p) for p in np.argwhere((zone == BLEU).all(2))] == [(20, 30)]


def test_gris(fenetre, qtbot, ecrire):
    a = np.full((20, 20), 100, np.uint16)
    a[3, 4], a[5, 6] = 65535, 0
    w = fenetre(ecrire('g.tif', a))
    touche(w, Qt.Key_I)
    w.vue.ecreter(True)
    _attendre_analyse(w, qtbot)
    assert w.infos.histogramme.valeurs.shape == (1, 256)
    assert w.vue.image.marques[0][3, 4] == 2 and w.vue.image.marques[0][5, 6] == 1
    assert w.vue.image.marques[0].sum() == 3


def test_legende_entiere_dans_900_de_large(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)), taille=(900, 600))
    w.vue.ecreter(True)
    w._renseigner()
    _attendre_analyse(w, qtbot)
    souris(w.vue, QEvent.MouseMove, w.vue.rect().center(), Qt.NoButton)
    QApplication.processEvents()
    assert w.etat.legende.isVisible() and w.etat.legende.text() == textes.LEGENDE_ECRETEES


def _prise(w, qtbot):
    qtbot.waitUntil(lambda: w.infos.etat_prise.text() != textes.PRISE_LECTURE, timeout=5000)
    QApplication.processEvents()
    return dict(w.infos.prise)


def test_e2_12_prise_de_vue(fenetre, qtbot, tmp_path, monkeypatch):
    from depoli.lecture import prise

    fils, vraie = [], prise.lire
    monkeypatch.setattr(prise, 'lire', lambda c: (fils.append(threading.current_thread()), vraie(c))[1])
    exif = Image.Exif()
    exif[315], exif[33432] = '<b>Zoe</b>', 'https://exemple.org/' + 'long' * 40
    (tmp_path / 'd').mkdir()
    a, b = _jpeg(tmp_path / 'd' / 'a.jpg', exif=exif), _jpeg(tmp_path / 'd' / 'b.jpg')
    w = fenetre(a)
    assert not fils    # rien n'est lu tant que le panneau est fermé
    touche(w, Qt.Key_I)
    assert _prise(w, qtbot) == {'Auteur': '<b>Zoe</b>', 'Droits': exif[33432]}
    assert w.infos.titre_prise.isVisible() and not w.infos.etat_prise.isVisible()
    valeur = w.infos.table_prise.itemAtPosition(0, 1).widget()
    assert valeur.textFormat() == Qt.PlainText
    assert w.infos.widget().minimumSizeHint().width() <= w.infos.width()    # un long mot n'élargit pas le panneau
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.navigation.courant == str(b) and _prise(w, qtbot) == {}    # rien de l'image précédente
    assert w.infos.etat_prise.isVisible() and w.infos.etat_prise.text() == textes.PRISE_AUCUNE
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert _prise(w, qtbot)['Auteur'] == '<b>Zoe</b>' and len(fils) == 2    # déjà lue : pas relue
    assert threading.main_thread() not in fils


def test_e2_12_metadonnees_illisibles_dites(fenetre, qtbot, ecrire, monkeypatch):
    from depoli.lecture import prise

    monkeypatch.setattr(prise, 'lire', lambda c: None)
    w = fenetre(ecrire('a.png', fabrique.hasard(20, 30)))
    touche(w, Qt.Key_I)
    assert _prise(w, qtbot) == {} and w.infos.etat_prise.text() == textes.PRISE_ILLISIBLE


def _rangees(table):
    """{libellé affiché : [texte affiché de chaque image, None si la case est vide]}"""
    sortie = {}
    for rang in range(table.rowCount()):
        cases = [table.itemAtPosition(rang, c) for c in (0, 1, 2)]
        if cases[0] is not None:
            textes_ = [c and c.widget().text().replace('\u200b', '') for c in cases]
            sortie[textes_[0]] = textes_[1:]
    return sortie


def test_e18_08_apparier():
    from depoli.interface.infos import apparier

    a, b = [('A', '1'), ('C', '3'), ('D', '4')], [('A', '1'), ('B', '2'), ('C', '5'), ('E', '6')]
    assert apparier([a, b]) == [('A', ['1', '1']), ('B', [None, '2']), ('C', ['3', '5']), ('E', [None, '6']),
                                ('D', ['4', None])]
    assert apparier([a]) == [(n, [v]) for n, v in a] and apparier([[], []]) == []


def test_e18_08_deux_images(fenetre, qtbot, tmp_path, ecrire):
    exif = Image.Exif()
    exif[315], exif[305] = 'Zoe', 'Atelier'
    a = _jpeg(tmp_path / 'a.jpg', exif=exif, dpi=(300, 300))
    exif[305] = 'Autre'
    exif[33432] = 'CC BY'
    b = _jpeg(tmp_path / 'b.jpg', exif=exif)
    w = fenetre(a, taille=(1200, 700))
    touche(w, Qt.Key_I)
    seule = w.infos.width()
    w.comparer(str(b))
    attendre(qtbot, w)
    assert _prise(w, qtbot)['Logiciel'] == 'Autre'    # celles du côté actif
    lues, prises = _rangees(w.infos.table), _rangees(w.infos.table_prise)
    assert lues['Dimensions'] == ['30 × 20', '30 × 20'] and lues['Fichier'] == ['a.jpg', 'b.jpg']
    assert lues['≠ Résolution'] == ['300 ppp', None]
    assert prises == {'Auteur': ['Zoe', 'Zoe'], '≠ Droits': [None, 'CC BY'], '≠ Logiciel': ['Atelier', 'Autre']}
    assert w.infos.width() > seule and w.infos.widget().minimumSizeHint().width() <= w.infos.width()
    w.vue.activer(0)
    QApplication.processEvents()
    assert _rangees(w.infos.table) == lues and w.infos.prise[-1] == ('Logiciel', 'Atelier')    # colonnes à leur place
    w.fermer_comparaison()
    QApplication.processEvents()
    assert w.infos.width() == seule and _rangees(w.infos.table_prise) == {'Auteur': ['Zoe', None],
                                                                          'Logiciel': ['Atelier', None]}


def test_e18_08_un_cote_illisible_n_est_pas_une_difference(fenetre, qtbot, tmp_path, monkeypatch):
    from depoli.lecture import prise

    exif = Image.Exif()
    exif[315] = 'Zoe'
    a, b = _jpeg(tmp_path / 'a.jpg', exif=exif), _jpeg(tmp_path / 'b.jpg', exif=exif)
    vraie = prise.lire
    monkeypatch.setattr(prise, 'lire', lambda c: None if c == str(b) else vraie(c))
    w = fenetre(a)
    touche(w, Qt.Key_I)
    w.comparer(str(b))
    attendre(qtbot, w)
    _prise(w, qtbot)
    assert _rangees(w.infos.table_prise) == {'Auteur': ['Zoe', None]}
    assert w.infos.etat_prise.text() == 'Métadonnées illisibles : b.jpg'


def test_e18_09_un_clic_copie_la_valeur_entiere(fenetre, qtbot, tmp_path):
    exif = Image.Exif()
    exif[33432] = 'https://exemple.org/' + 'long' * 200
    nom = 'un_nom_de_fichier_' + 'tres_' * 20 + 'long.jpg'
    w = fenetre(_jpeg(tmp_path / nom, exif=exif), taille=(1000, 700))
    touche(w, Qt.Key_I)
    _prise(w, qtbot)
    droits = w.infos.table_prise.itemAtPosition(0, 1).widget()
    assert droits.text().endswith('…') and '\u200b' in droits.text()
    fichier = w.infos.table.itemAtPosition(0, 1).widget()
    assert fichier.text() != nom
    for case, attendu in ((droits, exif[33432]), (fichier, nom)):
        QApplication.clipboard().clear()
        w.flottants.avis.hide()
        qtbot.mouseClick(case, Qt.RightButton)
        assert QApplication.clipboard().text() == ''
        qtbot.mouseClick(case, Qt.LeftButton)
        assert QApplication.clipboard().text() == attendu
        assert w.flottants.avis.isVisible() and w.flottants.avis.texte.text() == textes.VALEUR_COPIEE
