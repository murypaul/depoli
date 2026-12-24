"""RTI dans la fenêtre : lumière, rendus, comparaison, copie."""
import math

import fabrique_rti as f
import numpy as np
import pytest
import tifffile
from conftest import attendre, empreinte
from fabrique_rti import H, W
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from reference import _srgb as eotf
from reference import _srgb_inv as oetf

from depoli import copie, orientation, textes
from depoli.interface import menus
from depoli.lecture import charge, dossier, fichier, rti
from depoli.orientation import DROITE
from outils import glisser, pixels, souris, touche


def test_liste_et_dossier(fenetre, qtbot, tmp_path):
    for nom in ('b.ptm', 'a.rti', 'c.HSH', 'd.png'):
        (tmp_path / nom).write_bytes(b'x')
    assert [p.rsplit('/', 1)[1] for p in dossier.lister(tmp_path / 'd.png')] == ['a.rti', 'b.ptm', 'c.HSH', 'd.png']
    lus, info = f.relight(tmp_path / 'stele', f.aleatoire(9, H, W), 'ptm', 'lrgb', majuscules=True)
    (tmp_path / 'stele' / 'note.json').write_text('{}')
    w = fenetre(tmp_path / 'stele')    # dépôt ou ouverture du dossier
    assert isinstance(w.vue.image, rti.Rti) and w.navigation.courant.endswith('INFO.json')
    assert w.haut.nom.complet == 'stele' and w.windowTitle() == 'stele - Dépoli' and w.haut.position.text() == '1 / 1'
    assert w.navigation.images == [w.navigation.courant]
    # un plan seul reste une image ordinaire ; info.json n'est pas son voisin
    w.ouvrir(str(tmp_path / 'stele' / 'PLANE_0.jpg'))
    attendre(qtbot, w)
    assert isinstance(w.vue.image, charge.Charge)
    assert w.haut.position.text() == '1 / 3' and not w.flottants.lampe.isVisible()


def test_message_a_l_ecran(fenetre, qtbot, tmp_path):
    (tmp_path / 'sans_info').mkdir()
    (tmp_path / 'x.rti').write_bytes(b'#HSH1.2\n3\n4 4 3\n9 2 1\n')
    w = fenetre(tmp_path / 'x.rti')
    assert w.vue.image is None and w.vue.message.startswith('x.rti\nFichier défectueux')
    assert not w.flottants.lampe.isVisible()
    w.ouvrir(str(tmp_path / 'sans_info'))
    attendre(qtbot, w)
    assert textes.DOSSIER_SANS_RTI in w.vue.message


def clic(cible, pos, mods=Qt.NoModifier, genre=QEvent.MouseButtonPress):
    boutons = Qt.NoButton if genre == QEvent.MouseButtonRelease else Qt.LeftButton
    QApplication.sendEvent(cible, QMouseEvent(genre, QPointF(pos), QPointF(cible.mapToGlobal(pos)), Qt.LeftButton,
                                              boutons, mods))


def ecran(w, demi=None):
    """Capture du rendu exact de la vue, sans les éléments flottants."""
    w.vue.affiner()
    for e in (w.flottants.lampe, w.flottants.puce, w.flottants.b_prec, w.flottants.b_suiv, w.flottants.pas):
        e.hide()
    return pixels(w.vue.grab())




def _image_entiere(w, ref):
    """La capture à 100 %, centrée : égale à la référence."""
    a = ecran(w)
    ox, oy = w.vue.origine()
    h, w_ = ref.shape[:2]
    return a[oy:oy + h, ox:ox + w_]


def test_curseurs_de_lumiere(fenetre, qtbot, ptm):
    w = fenetre(ptm[0])
    v, lampe = w.vue, w.flottants.lampe
    assert (lampe.azimut.value(), lampe.hauteur.value()) == (0, 90)
    lampe.azimut.setValue(120)    # de face : sans effet, mais retenu
    assert v.direction() == (0, 0) and not v.modifie and lampe.azimut.value() == 120
    for hauteur in (1, 7, 60):    # au degré près, jusqu'au bord
        lampe.hauteur.setValue(hauteur)
        n = math.cos(math.radians(hauteur))
        assert v.direction() == pytest.approx((n * math.sin(math.radians(120)), n * math.cos(math.radians(120))))
        assert w.etat.direction.text() == f'Lumière : azimut 120°, hauteur {hauteur}°'
        assert (lampe.v_azimut.text(), lampe.v_hauteur.text()) == ('120°', f'{hauteur}°')
        assert math.hypot(lampe.disque.x, lampe.disque.y) == pytest.approx((90 - hauteur) / 90)
    v.tourner(DROITE)    # la lumière tourne avec l'objet, le curseur suit
    assert (lampe.azimut.value(), lampe.hauteur.value()) == (210, 60)
    touche(lampe.hauteur, Qt.Key_Left)
    assert lampe.hauteur.value() == 59 and w.navigation.courant.endswith('.ptm')
    clic(lampe.hauteur, QPoint(9, 5), genre=QEvent.MouseButtonDblClick)
    assert v.direction() == (0, 0) and lampe.azimut.value() == 210
    lampe.hauteur.setValue(30)
    clic(lampe.v_hauteur, QPoint(3, 3))    # un clic sur la valeur aussi
    assert v.direction() == (0, 0) and lampe.hauteur.value() == 90


def test_disque_et_ctrl_glisser(fenetre, qtbot, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    d = w.flottants.lampe.disque
    assert w.flottants.lampe.isVisible() and w.vue.direction() == (0, 0)
    assert w.etat.direction.text() == 'Lumière : azimut 0°, hauteur 90°'
    c, r = d.COTE // 2, d.COTE // 2 - 7
    glisser(d, QPoint(c, c), QPoint(c + r + 20, c))    # hors du disque : ramené au bord
    assert w.vue.direction() == pytest.approx((1, 0)) and w.etat.direction.text() == 'Lumière : azimut 90°, hauteur 0°'
    d.setFocus()
    nom = w.navigation.courant
    for _ in range(15):    # 2° par flèche : du bord à 30° de hauteur
        touche(d, Qt.Key_Left)
    assert w.vue.direction() == pytest.approx((math.cos(math.radians(30)), 0)) and w.navigation.courant == nom
    touche(d, Qt.Key_Up)
    assert w.vue.direction()[1] > 0
    glisser(d, QPoint(c, c), QPoint(c, c - r // 3))    # au tiers du rayon : 60°
    assert math.degrees(math.acos(w.vue.direction()[1])) == pytest.approx(60, abs=1)
    clic(d, QPoint(c, c), genre=QEvent.MouseButtonDblClick)
    assert w.vue.direction() == (0, 0)
    # Ctrl + glisser sur l'image : vers le haut de l'écran, lumière du haut ; ni déplacement ni zoom
    v = w.vue
    milieu = v.rect().center()
    haut = milieu - QPoint(0, v.height() // 4)
    avant = v.ajuste, v.origine()
    clic(v, milieu, Qt.ControlModifier)
    clic(v, haut, Qt.ControlModifier, QEvent.MouseMove)
    clic(v, haut, Qt.ControlModifier, QEvent.MouseButtonRelease)
    x, y = v.direction()
    assert abs(x) < .02 and y == pytest.approx(math.sqrt(.5), abs=.02) and (v.ajuste, v.origine()) == avant
    assert np.abs(_image_entiere(w, reference((x, y))) - reference((x, y))).max() <= 2
    # sans Ctrl : le glisser déplace, le clic reste au 1:1
    glisser(v, milieu, milieu + QPoint(30, 0))
    assert not v.ajuste and v.direction() == (x, y)
    souris(v, QEvent.MouseButtonPress, milieu)
    souris(v, QEvent.MouseButtonRelease, milieu)
    assert v.ajuste


def test_trois_rendus(fenetre, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    boutons = w.flottants.lampe.boutons
    assert [b.text() for b in boutons.values()] == ['Naturel', 'Reflets', 'Relief']
    assert boutons['naturel'].isChecked() and all(b.isVisible() for b in boutons.values())
    naturel = _image_entiere(w, reference((0, 0)))
    assert np.abs(naturel - reference((0, 0))).max() <= 2
    w.flottants.lampe.show()
    boutons['reflets'].click()
    assert w.flottants.lampe.force.isVisibleTo(w.flottants.lampe) and 'Reflets renforcés' in w.etat.mentions.text()
    w.flottants.lampe.force.setValue(0)
    assert np.abs(_image_entiere(w, naturel) - naturel).max() <= 1    # force nulle : le naturel
    w.flottants.lampe.force.setValue(100)
    seul = _image_entiere(w, naturel)
    assert (seul == seul[:, :, :1]).all() and np.abs(seul - naturel).max() > 20
    boutons['relief'].click()
    assert 'fausses couleurs' in w.etat.mentions.text() and not w.flottants.lampe.force.isVisibleTo(w.flottants.lampe)
    touche(w, Qt.Key_Backspace)
    assert [a.rendu_rti for a in w.vue.aides] == ['naturel', 'naturel'] and not w.vue.modifie


@pytest.mark.parametrize('genre', ['ptm', 'hsh', 'relight'])
def test_orientation_sur_une_bosse(tmp_path, genre):
    image = fichier.charger(f.bosse_en(tmp_path, genre))
    normales, albedo = f.bosse()
    for x, y in ((.7, 0), (-.7, 0), (0, .7), (0, -.7)):
        a = image.calculer(0, (0, 0, 96, 96), (x, y))[:, :, 0].astype(float)
        attendu = 255 * albedo * np.clip(normales @ (x, y, math.sqrt(1 - x * x - y * y)), 0, 1)
        assert np.corrcoef(a.ravel(), attendu.ravel())[0, 1] > .9
        droite_gauche = a[40:56, 60:76].mean() - a[40:56, 20:36].mean()
        haut_bas = a[20:36, 40:56].mean() - a[60:76, 40:56].mean()
        assert (droite_gauche * x > 0 and abs(haut_bas) < 25) if x else (haut_bas * y > 0 and abs(droite_gauche) < 25)
    relief = image.calculer(0, (0, 0, 96, 96), (0, 0), rti.RELIEF).astype(float)
    rouge, vert, bleu = relief[..., 0], relief[..., 1], relief[..., 2]
    assert rouge[48, 68] > 160 > 96 > rouge[48, 28] and vert[28, 48] > 160 > 96 > vert[68, 48]
    assert bleu[48, 48] > 240 and abs(rouge[2, 2] - 128) < 10 and abs(vert[2, 2] - 128) < 10
    vus = relief / 127.5 - 1
    angle = np.degrees(np.arccos(np.clip((vus * normales).sum(-1) / np.linalg.norm(vus, axis=-1), -1, 1)))
    assert np.median(angle) < 12


@pytest.mark.parametrize('gestes', ['', 'R', 'RR', 'RRR', 'H', 'HR', 'HRR', 'HRRR'])
def test_toutes_les_poses(fenetre, tmp_path, gestes):
    w = fenetre(f.bosse_en(tmp_path, 'ptm'))
    v = w.vue
    v.eclairer(.6, .2)
    objet = v.aides[0].lumiere
    for g in gestes:
        v.tourner(orientation.DROITE if g == 'R' else orientation.MIROIR_H)
    assert v.aides[0].lumiere == objet    # attachée à l'objet : le rendu tourne avec lui
    for x, y in ((0, .7), (.7, 0)):    # tirée vers le haut puis la droite de l'écran
        v.eclairer(x, y)
        assert v.direction() == pytest.approx((x, y))
        a = ecran(w)[:, :, 0]
        cy, cx = a.shape[0] // 2, a.shape[1] // 2
        haut_bas = a[cy - 28:cy - 12, cx - 8:cx + 8].mean() - a[cy + 12:cy + 28, cx - 8:cx + 8].mean()
        droite_gauche = a[cy - 8:cy + 8, cx + 12:cx + 28].mean() - a[cy - 8:cy + 8, cx - 28:cx - 12].mean()
        assert (haut_bas if y else droite_gauche) > 40 and abs(droite_gauche if y else haut_bas) < 25


def _reduction(codes, pas):
    """Moyenne de surface en lumière linéaire, par blocs entiers."""
    h, w = codes.shape[0] // pas * pas, codes.shape[1] // pas * pas
    lin = eotf(codes[:h, :w] / 255)
    return oetf(lin.reshape(h // pas, pas, w // pas, pas, 3).mean((1, 3))) * 255


@pytest.mark.parametrize('pas', [2, 4])
def test_reduction_exacte_a_l_arret(fenetre, qtbot, tmp_path, pas):
    h, large = 1400, 1600
    c = f.aleatoire(6, h, large)
    rvb = np.moveaxis(f.aleatoire(3, h, large, 2), 0, -1)
    f.ecrire_ptm(tmp_path / 'grand.ptm', c, rvb)
    w = fenetre(tmp_path / 'grand.ptm')
    v = w.vue
    v._placer(1 / pas, large / 2, h / 2)
    v.eclairer(.3, .2)
    attendu = _reduction(f.reference_ptm(c, rvb, (.3, .2)), pas)

    def vue_de_l_image():
        """Bas gauche de l'image affichée (la pastille couvre le coin haut) et sa référence."""
        w.flottants.lampe.hide()    # couvre une partie de la zone comparée
        a = pixels(v.grab())
        ox, oy = v.origine()
        y0, y1 = max(-oy, 0) + 200, min(v.height() - oy, h // pas)
        x0, x1 = max(-ox, 0), min(v.width() - ox, large // pas, max(-ox, 0) + 500)
        return a[oy + y0:oy + y1, ox + x0:ox + x1], attendu[y0:y1, x0:x1]

    for e in (w.flottants.b_prec, w.flottants.b_suiv):
        e.hide()
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).mean() < 6    # pendant le mouvement : coefficients réduits
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)    # puis seul, à l'arrêt
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).max() <= 2
    v.deplacer(8, 0)    # même lumière : le calcul exact resert, sans approximation
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).max() <= 2 and not v._repos.isActive()


def test_reglages_grille_garder(fenetre, qtbot, tmp_path, ptm):
    chemin, reference = ptm
    for nom in ('a', 'b'):
        (tmp_path / f'{nom}.ptm').write_bytes(chemin.read_bytes())
    w = fenetre(tmp_path / 'a.ptm')
    v = w.vue
    v.eclairer(.4, .4)
    w.basculer_negatif()
    attendu = 255 - reference((.4, .4))
    assert np.abs(_image_entiere(w, attendu) - attendu).max() <= 2
    w.basculer_grille()
    assert v.grille and w.flottants.pas.isVisibleTo(v)
    w.basculer_garder()
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.navigation.courant.endswith('b.ptm') and v.direction() == pytest.approx((.4, .4)) and v.reglages.negatif
    w.basculer_garder()
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert v.direction() == (0, 0) and not v.reglages.negatif


def test_meme_image_et_lumiere_liee(fenetre, qtbot, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    v = w.vue
    v.eclairer(.5, 0)
    menu = menus.menu_choix(w)
    next(a for a in menu.actions() if a.text() == 'Même image').trigger()
    attendre(qtbot, w)
    assert v.mode and v.images[0] is v.images[1]    # une seule fois en mémoire
    assert w.navigation.chargeur.octets() == v.images[0].octets

    def lumieres():
        return [a.lumiere for a in v.aides]

    assert v.lie and w.haut.b_lier.isVisibleTo(w) and w.haut.b_lier.isChecked() and lumieres() == [(.5, 0)] * 2
    v.eclairer(-.5, 0)
    assert lumieres() == [(-.5, 0)] * 2
    w.haut.b_lier.click()
    v.eclairer(0, .6)    # le côté actif seulement
    w.flottants.lampe.boutons['relief'].click()
    assert lumieres() == [(-.5, 0), (0, .6)] and [a.rendu_rti for a in v.aides] == ['naturel', 'relief']
    v.activer(0)
    assert w.flottants.lampe.disque.x == pytest.approx(-1 / 3) and w.flottants.lampe.boutons['naturel'].isChecked()
    w.haut.b_lier.click()    # lier ne change rien
    assert lumieres() == [(-.5, 0), (0, .6)] and [a.rendu_rti for a in v.aides] == ['naturel', 'relief']
    v.eclairer(.2, .1)    # le réglage suivant va aux deux ; le rendu, pas touché, reste propre à chacun
    assert lumieres() == [(.2, .1)] * 2 and [a.rendu_rti for a in v.aides] == ['naturel', 'relief']
    w.flottants.lampe.boutons['reflets'].click()
    assert [a.rendu_rti for a in v.aides] == ['reflets'] * 2


def test_rti_face_a_une_photo(fenetre, qtbot, ecrire, ptm):
    photo = ecrire('photo.png', np.full((H, W, 3), 90, np.uint8))
    w = fenetre(photo)
    w.comparer(str(ptm[0]))
    attendre(qtbot, w)
    v = w.vue
    v.activer(0)
    assert w.flottants.lampe.isVisible() and v.cote_lumiere == 1
    v.eclairer(.5, .5)
    w.basculer_comparaison()
    assert not w.flottants.lampe.isVisible() and not v.modifie


def test_valeurs_calculees_et_infos(fenetre, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    v = w.vue
    v.eclairer(.5, .2)
    (ox, oy) = v.origine()
    p = v.lire(QPoint(ox + 7, oy + 5))
    assert p['calcule'] and (p['x'], p['y']) == (7, 5)
    assert np.abs(np.array(p['valeurs']) - reference((.5, .2))[5, 7]).max() <= 2
    w.etat.survoler(p)
    assert w.etat.pixel.text().startswith('Calculé : x 7, y 5 : R ')
    assert textes.SANS_PROFIL in w.etat.mentions.text()
    w.basculer_infos()
    lignes = dict(w.infos.lignes)
    assert lignes['Format'] == 'PTM' and lignes['Variante'] == 'PTM LRGB'
    assert lignes['Profil du fichier'] == 'sRGB (supposé)'
    assert lignes['Coefficients'] == '6 de luminance, couleur fixe' and lignes['Dimensions'] == f'{W} × {H}'
    assert w.infos.histogramme.attente == 'Indisponible pour un RTI' and not w.infos.ecretees.isEnabled()
    w.ecreter()
    assert w.etat.legende.complet == textes.ECRETEES_RTI


def test_copie(fenetre, qtbot, tmp_path, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    w.vue.eclairer(.5, .2)
    w.vue.tourner(orientation.DROITE)
    lumiere = w.vue.aides[0].lumiere
    avant = empreinte(chemin)
    w.copies.ouvrir()
    d = w.copies.dialogue
    assert d.calcule.text() == 'RTI : valeurs calculées, rendu naturel' and not d.c_tons.isEnabled()
    assert d.destination == str(tmp_path / 'ptm-lrgb_copie.tif')
    w.vue.eclairer(0, 0)    # la copie garde la lumière du moment où le dialogue s'est ouvert
    d.accept()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=5000)
    a = tifffile.imread(d.destination)
    assert a.dtype == np.uint8 and np.abs(np.rot90(a).astype(int) - reference(lumiere)).max() <= 2
    assert empreinte(chemin) == avant
    # avec un réglage de tons, coché : recalculé depuis le rendu
    w.vue.retablir()
    w.basculer_negatif()
    w.copies.ouvrir()
    d = w.copies.dialogue
    d.c_tons.setChecked(True)
    d.accept()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=5000)
    negatif = tifffile.imread(d.destination).astype(int)
    assert d.destination.endswith('ptm-lrgb_copie_2.tif')
    assert np.abs(negatif / 257 - (255 - reference((0, 0)))).max() <= 2
    f.relight(tmp_path / 'stele', f.aleatoire(9, H, W), 'ptm', 'lrgb')

    assert copie.proposer(tmp_path / 'stele' / 'info.json') == str(tmp_path / 'stele_copie.tif')
