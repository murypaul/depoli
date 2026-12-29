"""Lot 10 : pipette sur une zone et L*a*b*. Références en numpy, sans appeler le code testé."""
import re

import fabrique
import fabrique_rti
import numpy as np
import pytest
import reference
from conftest import GRAND, attendre, pret
from lecture.test_heif import heif
from lecture.test_nef import nef
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from depoli import textes
from depoli.lecture import zones
from depoli.orientation import DROITE
from outils import glisser, pixels, pos_du_pixel, souris, touche


def viser(v, i, j):
    """Pointeur sur le pixel (i, j) de l'image affichée, quelle que soit sa rotation."""
    u, w_ = v.vers_vue(i + .5, j + .5)
    (ox, oy), z = v.origine(), v.zoom()
    souris(v, QEvent.MouseMove, QPointF(ox + z * u, oy + z * w_), Qt.NoButton)


def maj_clic(v, i, j):
    pos = QPointF(pos_du_pixel(v, i, j))
    for genre, boutons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(v, QMouseEvent(genre, pos, QPointF(v.mapToGlobal(pos.toPoint())), Qt.LeftButton,
                                              boutons, Qt.ShiftModifier))


def ouvrir(fenetre, chemin, cote=5, **options):
    w = fenetre(chemin, **options)
    touche(w, Qt.Key_A)
    w.flottants.analyse.b_pipette.click()
    w.vue.cote_pipette = cote
    return w


def releve(w):
    return w.flottants.analyse.releve.text()


def nombres(ligne):
    return [float(x.replace(',', '.')) for x in re.findall(r'-?\d+(?:,\d+)?', ligne)]


def canaux(w):
    """{nom : (moyenne, écart type)}."""
    return {x.split()[0]: tuple(nombres(x)) for x in releve(w).split('\n') if '±' in x}


def lab(w):
    ligne = next(x for x in releve(w).split('\n') if x.startswith('L* '))
    return nombres(ligne.replace('(D50)', ''))


def lab_reference(codes, espace, maxi):
    """L*a*b* D50 de la moyenne en lumière linéaire de codes (n, 3)."""
    lin = reference.lineaire(codes.astype(np.float64), espace, maxi).reshape(-1, 3).mean(0)
    t = reference.matrice(espace) @ lin / reference.D50
    f = np.array([x ** (1 / 3) if x > 216 / 24389 else (24389 / 27 * x + 16) / 116 for x in t])
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('cote', [1, 5, 31])
def test_e10_01_moyenne_et_ecart_type_des_valeurs_du_fichier(fenetre, ecrire, dtype, cote):
    a = fabrique.hasard(120, 160, 3, dtype)
    w = ouvrir(fenetre, ecrire('a.tif', a, icc_=fabrique.profil('adobe')), cote)
    r = cote // 2
    for z in (None, 1.0, 4.0, .3):
        w.vue.tout()
        if z:
            w.vue.zoomer(z / w.vue.zoom())
        viser(w.vue, 80, 60)
        i, j = w.vue.visee()[1:]
        zone = a[j - r:j + r + 1, i - r:i + r + 1].reshape(-1, 3).astype(float)
        assert f'{cote * cote} px, {8 * a.itemsize} bits' in releve(w)
        for k, nom in enumerate('RVB'):
            assert canaux(w)[nom] == pytest.approx((zone[:, k].mean(), zone[:, k].std()), abs=.051), (z, nom)


def test_e10_01_zone_tronquee_au_bord_et_alpha_exclu(fenetre, ecrire):
    a = fabrique.hasard(40, 50, 4)
    w = ouvrir(fenetre, ecrire('a.png', a), 11)
    viser(w.vue, 0, 0)
    assert 'x 0, y 0 : 36 px' in releve(w) and textes.ALPHA_EXCLU in releve(w)
    assert set(canaux(w)) == {'R', 'V', 'B'}
    zone = a[:6, :6, :3].reshape(-1, 3)
    assert canaux(w)['R'][0] == pytest.approx(zone[:, 0].mean(), abs=.051)


def test_e10_01_carre_dessine_a_sa_place_apres_rotation(fenetre, ecrire):
    a = np.full((60, 90, 3), 128, np.uint8)
    w = ouvrir(fenetre, ecrire('a.png', a), 5)
    v = w.vue
    v.tourner(DROITE)
    for z in (1.0, 8.0):
        v.zoomer(z / v.zoom())
        viser(v, 20, 10)
        assert v.visee() == (0, 20, 10)
        # quart de tour à droite : le pixel (x, y) va en (60 - 1 - y, x)
        ox, oy = v.origine()
        x0, y0, x1, y1 = (round(c) for c in (ox + z * (60 - 13), oy + z * 18, ox + z * (60 - 8), oy + z * 23))
        w.flottants.analyse.hide()
        image = pixels(v.grab())
        for x, y in ((x0 - 1, y0), (x1, y0), (x0, y0 - 1), (x0, y1), (x1, y1)):
            assert (image[y, x] == 255).all(), (z, x, y)
        for x, y in ((x0 - 2, y0), (x1 + 1, y0)):
            assert (image[y, x] == 0).all(), (z, x, y)
        assert (image[y0:y1, x0:x1] == 128).all()    # rien sur les pixels mesurés


def test_e10_01_maj_clic_fige_clic_et_glisser_inchanges(fenetre, ecrire):
    a = fabrique.coordonnees(900, 1200)
    w = ouvrir(fenetre, ecrire('a.png', a), 3)
    v = w.vue
    maj_clic(v, 500, 400)
    assert v.ajuste and v.visee() == (0, *v.figee(0)) and textes.LIBERER == w.flottants.analyse.consigne.text()
    fige, texte = v.visee(), releve(w)
    viser(v, 100, 100)
    assert v.visee() == fige and releve(w) == texte
    w.flottants.analyse.b_copier.click()
    assert QApplication.clipboard().text() == texte
    souris(v, QEvent.MouseButtonPress, pos_du_pixel(v, 600, 500))    # clic : 1:1, la zone reste
    souris(v, QEvent.MouseButtonRelease, pos_du_pixel(v, 600, 500))
    assert v.zoom() == 1 and v.visee() == fige
    avant = v.centre()
    glisser(v, pos_du_pixel(v, 600, 500), pos_du_pixel(v, 620, 510))
    assert v.centre() != avant and v.visee() == fige
    maj_clic(v, fige[1], fige[2])    # dans la zone : libérée
    assert v.figee(0) is None and w.flottants.analyse.consigne.text() == textes.FIGER


def test_e10_01_avec_la_regle_un_clic_pose_toujours_un_point(fenetre, ecrire):
    w = ouvrir(fenetre, ecrire('a.png', fabrique.coordonnees(300, 400)), 3)
    v = w.vue
    w.flottants.analyse.b_regle.click()
    souris(v, QEvent.MouseButtonPress, pos_du_pixel(v, 50, 50))
    souris(v, QEvent.MouseButtonRelease, pos_du_pixel(v, 50, 50))
    maj_clic(v, 100, 100)
    assert len(v.points()) == 1 and v.figee(0) == (100, 100)


def test_e12_04_fichier_lu_par_zones_seule_la_zone_est_lue(fenetre, qtbot, tmp_path, monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)
    a = fabrique.lisse(900, 1300)
    w = fenetre(budget=1 << 20, taille=(801, 601))
    w.ouvrir(str(fabrique.pyramide(tmp_path / 'p.tif', a)))
    pret(qtbot, w)
    image = w.vue.image
    assert isinstance(image, zones.ImageZones)
    lus, vrai = [], image.lire_segment
    monkeypatch.setattr(image, 'lire_segment', lambda cle: (lus.append(cle), vrai(cle)))
    touche(w, Qt.Key_A)
    w.flottants.analyse.b_pipette.click()
    viser(w.vue, 700, 500)    # image vue en réduction : le niveau 0 n'est pas en mémoire
    qtbot.waitUntil(lambda: '±' in releve(w), timeout=5000)
    i, j = w.vue.visee()[1:]
    zone = a[j - 2:j + 3, i - 2:i + 3].reshape(-1, 3).astype(float)
    assert canaux(w)['V'] == pytest.approx((zone[:, 1].mean(), zone[:, 1].std()), abs=.051)
    pleins = [k for m, k in lus if m == 0]
    assert 1 <= len(pleins) <= 4 and image.budget < GRAND, lus    # tuiles de 128 : au plus 4 touchées


@pytest.mark.parametrize('espace', ['srgb', 'adobe', 'rec2020'])
@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e10_02_lab_d50_de_la_moyenne(fenetre, ecrire, espace, dtype):
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(60, 80, 3, dtype)
    a[:20, :20] = np.array([.02, .01, .03]) * maxi    # ombres : branche linéaire de la courbe L*
    w = ouvrir(fenetre, ecrire('a.tif', a, icc_=fabrique.profil(espace)), 11)
    for i, j in ((40, 30), (8, 8), (70, 50)):
        viser(w.vue, i, j)
        attendu = lab_reference(a[j - 5:j + 6, i - 5:i + 6], espace, maxi)
        assert np.abs(np.array(lab(w)) - attendu).max() <= .5, (i, j, lab(w), attendu)
    assert '(D50)' in releve(w) and textes.SRGB_SUPPOSE not in releve(w)


def test_e10_02_gris_et_sans_profil(fenetre, ecrire):
    a = np.full((20, 20), 119, np.uint8)
    w = ouvrir(fenetre, ecrire('g.png', a), 3)
    viser(w.vue, 10, 10)
    attendu = lab_reference(np.full((1, 3), 119), 'srgb', 255)
    assert set(canaux(w)) == {textes.GRIS_MESURE}
    assert np.abs(np.array(lab(w)) - attendu).max() <= .5 and lab(w)[1:] == [0, 0]
    assert textes.SRGB_SUPPOSE in releve(w)


@pytest.mark.parametrize('profondeur', [10, 12])
def test_e10_02_heif_dans_la_profondeur_du_fichier(fenetre, tmp_path, profondeur):
    maxi = (1 << profondeur) - 1
    a = np.full((32, 48, 3), 0, np.uint16)
    a[:] = maxi * 3 // 4, maxi // 2, maxi // 5
    w = ouvrir(fenetre, heif(tmp_path / 'a.heic', a, profondeur), 5)
    viser(w.vue, 20, 15)
    assert f'{profondeur} bits' in releve(w)
    assert canaux(w)['R'][0] == pytest.approx(maxi * 3 // 4, abs=1)
    assert np.abs(np.array(lab(w)) - lab_reference(a[:1, :1], 'srgb', maxi)).max() <= .5


def test_e10_02_profil_non_calculable(fenetre, ecrire):
    tables = fabrique.icc_tables('tables', reference.matrice('adobe'))
    w = ouvrir(fenetre, ecrire('a.tif', fabrique.hasard(20, 30), icc_=tables), 3)
    viser(w.vue, 10, 10)
    assert textes.LAB_PROFIL in releve(w) and 'L* ' not in releve(w) and set(canaux(w)) == {'R', 'V', 'B'}


def test_e10_02_apercu_nef_signale(fenetre, tmp_path):
    jpeg = fabrique.ecrire(tmp_path / 'j.jpg', np.full((64, 96, 3), 100, np.uint8)).read_bytes()
    chemin = tmp_path / 'a.nef'
    nef(chemin, jpeg, (96, 64))
    w = ouvrir(fenetre, chemin, 3)
    viser(w.vue, 40, 30)
    assert textes.APERCU_APPAREIL in releve(w) and '±' in releve(w)


def test_e10_02_apercu_en_attente_sans_valeur(fenetre, ecrire):
    w = ouvrir(fenetre, ecrire('a.png', fabrique.hasard(200, 300)), 3)
    w.vue.image.apercu = (1, 1)    # ce que porte l'aperçu d'un fichier long à lire
    viser(w.vue, 100, 100)
    assert releve(w) == textes.LECTURE and not w.flottants.analyse.b_copier.isVisible()


def test_e10_02_rti_refuse(fenetre, qtbot, tmp_path):
    w = fenetre(fabrique_rti.fabriquer(tmp_path, 'ptm-lrgb')[0])
    attendre(qtbot, w)
    touche(w, Qt.Key_A)
    w.flottants.analyse.b_pipette.click()
    viser(w.vue, w.vue.image.largeur // 2, w.vue.image.hauteur // 2)
    assert releve(w) == textes.PIPETTE_RTI and not w.flottants.analyse.b_copier.isVisible()
