"""Lot 8 : RTI."""
import json
import math

import fabrique_rti as f
import numpy as np
import pytest
import tifffile
from conftest import attendre, empreinte
from outils import glisser, pixels, souris, touche
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from reference import _srgb as eotf
from reference import _srgb_inv as oetf

from depoli import dossier, lecture, rti, textes, vue

H, W = 40, 56
LUMIERES = [(0.0, 0.0), (.5, .3), (-.6, -.4), (.1, -.9), (1.0, 0.0)]
RBF = dict(sigma=.3, lights=[v for x, y in f.DIRECTIONS[:9] for v in (x, y, math.sqrt(1 - x * x - y * y))],
           yccplanes=[3, 3, 3])


def fabriquer(tmp_path, variante):
    """(chemin à ouvrir, référence(lumière) en codes (h, w, 3))."""
    if variante in ('ptm-lrgb', 'ptm-lrgb-1.1', 'ptm-rgb'):
        chemin = tmp_path / f'{variante}.ptm'
        if variante == 'ptm-rgb':
            c = f.aleatoire(18, H, W).reshape(3, 6, H, W)
            f.ecrire_ptm(chemin, c)
            return chemin, lambda lum: f.reference_ptm(c, None, lum)
        c = f.aleatoire(6, H, W)
        rvb = np.moveaxis(f.aleatoire(3, H, W, 2), 0, -1)
        f.ecrire_ptm(chemin, c, rvb, version='1.1' if variante.endswith('1.1') else '1.2')
        return chemin, lambda lum: f.reference_ptm(c, rvb, lum)
    if variante == 'ptm-jpeg':
        chemin = tmp_path / 'comprime.ptm'
        c, rvb = f.ecrire_ptm_jpeg(chemin, f.aleatoire(6, H, W), np.moveaxis(f.aleatoire(3, H, W, 2), 0, -1))
        return chemin, lambda lum: f.reference_ptm(c, rvb, lum)
    if variante.startswith('hsh-ordre'):
        n = int(variante[-1]) ** 2
        c = f.aleatoire(3 * n, H, W).reshape(3, n, H, W)
        chemin = tmp_path / f'{variante}.{"hsh" if n == 4 else "rti"}'
        f.ecrire_hsh(chemin, c)
        return chemin, lambda lum: f.reference_hsh(c, lum)
    modele, espace = variante.split('-')[1:]
    n = {'ptm-rgb': 18, 'ptm-lrgb': 9, 'hsh-rgb': 27, 'hsh-lrgb': 12, 'rbf-mycc': 9}[f'{modele}-{espace}']
    lus, info = f.relight(tmp_path / variante, f.aleatoire(n, H, W), modele, espace,
                          majuscules=modele == 'hsh', **(RBF if modele == 'rbf' else {}))
    return tmp_path / variante / ('INFO.json' if modele == 'hsh' else 'info.json'), \
        lambda lum: f.reference_relight(lus, info, lum)


VARIANTES = ['ptm-lrgb', 'ptm-lrgb-1.1', 'ptm-rgb', 'ptm-jpeg', 'hsh-ordre1', 'hsh-ordre2', 'hsh-ordre3',
             'relight-ptm-rgb', 'relight-ptm-lrgb', 'relight-hsh-rgb', 'relight-hsh-lrgb', 'relight-rbf-mycc']


@pytest.mark.parametrize('variante', VARIANTES)
def test_e8_01_e8_04_formats(tmp_path, variante):
    chemin, reference = fabriquer(tmp_path, variante)
    avant = empreinte(chemin)
    image = lecture.charger(chemin)
    assert (image.largeur, image.hauteur) == (W, H) and image.sans_profil
    for lumiere in LUMIERES:
        rendu = image.calculer(0, (0, 0, W, H), lumiere).astype(int)
        attendu = reference(lumiere)
        ecart = np.abs(rendu - attendu)
        assert ecart.max() <= 2, (lumiere, ecart.max(), np.argwhere(ecart > 2)[:3])
    assert image.eclairer((.5, .3)).valeur(7, 5) == list(image.calculer(0, (0, 0, W, H), (.5, .3))[5, 7])
    assert attendu.std() > 5    # la référence n'est pas une image unie
    assert empreinte(chemin) == avant


def test_e8_01_liste_et_dossier(fenetre, qtbot, tmp_path):
    for nom in ('b.ptm', 'a.rti', 'c.HSH', 'd.png'):
        (tmp_path / nom).write_bytes(b'x')
    assert [p.rsplit('/', 1)[1] for p in dossier.lister(tmp_path / 'd.png')] == ['a.rti', 'b.ptm', 'c.HSH', 'd.png']
    lus, info = f.relight(tmp_path / 'stele', f.aleatoire(9, H, W), 'ptm', 'lrgb', majuscules=True)
    (tmp_path / 'stele' / 'note.json').write_text('{}')
    w = fenetre(tmp_path / 'stele')    # dépôt ou ouverture du dossier
    assert isinstance(w.vue.image, rti.Rti) and w.courant.endswith('INFO.json')
    assert w.nom.complet == 'stele' and w.windowTitle() == 'stele - Dépoli' and w.position.text() == '1 / 1'
    assert w.images == [w.courant]
    # un plan seul reste une image ordinaire ; info.json n'est pas son voisin
    w.ouvrir(str(tmp_path / 'stele' / 'PLANE_0.jpg'))
    attendre(qtbot, w)
    assert isinstance(w.vue.image, lecture.Charge) and w.position.text() == '1 / 3' and not w.lampe.isVisible()


def _messages(tmp_path):
    bon = tmp_path / 'bon.ptm'
    f.ecrire_ptm(bon, f.aleatoire(6, H, W), np.zeros((H, W, 3), np.uint8))
    hsh = tmp_path / 'bon.rti'
    f.ecrire_hsh(hsh, f.aleatoire(27, H, W).reshape(3, 9, H, W))
    octets, rt = bon.read_bytes(), hsh.read_bytes()
    dims = f'{W}\n{H}\n'.encode()
    cas = {'tronque.ptm': octets[:-100], 'enorme.ptm': octets.replace(dims, b'100000\n100000\n'),
           'absurde.ptm': octets.replace(dims, b'-4\n30\n'), 'mots.ptm': octets.replace(dims, b'abc\n30\n'),
           'vide.ptm': b'', 'autre.ptm': b'PTM_1.2\nPTM_FORMAT_LUM\n3\n3\n', 'tete.rti': rt[:30],
           'tronque.rti': rt[:-1], 'enorme.rti': rt.replace(f'{W} {H} 3'.encode(), b'99999 99999 3'),
           'sh.rti': rt.replace(b'synthese\n3\n', b'synthese\n4\n'), 'seize.rti': rt.replace(b'9 2 1', b'16 2 1'),
           'binaire.hsh': bytes(range(256)) * 10}
    for nom, contenu in cas.items():
        (tmp_path / nom).write_bytes(contenu)
    f.relight(tmp_path / 'r', f.aleatoire(9, H, W), 'ptm', 'lrgb')
    info = json.loads((tmp_path / 'r' / 'info.json').read_text())
    infos = {'pas_relight': '{"nom": "x"}', 'liste': '[1, 2]', 'casse': '{',
             'rbf_rgb': json.dumps(info | {'type': 'rbf', 'colorspace': 'rgb'}),
             'plans': json.dumps(info | {'nplanes': 10**9}),
             'geant': json.dumps(info | {'width': 10**6, 'height': 10**6}),
             'taille': json.dumps(info | {'width': W + 1}),
             'sans_echelle': json.dumps(info | {'materials': []})}
    for nom, texte in infos.items():
        d = tmp_path / nom
        d.mkdir()
        (d / 'info.json').write_text(texte)
        for p in (tmp_path / 'r').glob('plane_*'):
            (d / p.name).write_bytes(p.read_bytes())
    (tmp_path / 'sans_plan').mkdir()
    (tmp_path / 'sans_plan' / 'info.json').write_text(json.dumps(info))
    (tmp_path / 'sans_info').mkdir()
    return [tmp_path / n for n in cas] + [tmp_path / n / 'info.json' for n in [*infos, 'sans_plan']] \
        + [tmp_path / 'sans_info']


def test_e8_01_defauts_en_message(tmp_path):
    for chemin in _messages(tmp_path):
        with pytest.raises(lecture.Illisible) as e:
            lecture.charger(chemin)
        cause = str(e.value)
        assert cause and 'Error' not in cause, (chemin, cause)


def test_e8_01_message_a_l_ecran(fenetre, qtbot, tmp_path):
    (tmp_path / 'sans_info').mkdir()
    (tmp_path / 'x.rti').write_bytes(b'#HSH1.2\n3\n4 4 3\n9 2 1\n')
    w = fenetre(tmp_path / 'x.rti')
    assert w.vue.image is None and w.vue.message.startswith('x.rti\nFichier défectueux')
    assert not w.lampe.isVisible()
    w.ouvrir(str(tmp_path / 'sans_info'))
    attendre(qtbot, w)
    assert textes.DOSSIER_SANS_RTI in w.vue.message


# fenêtre
def clic(cible, pos, mods=Qt.NoModifier, genre=QEvent.MouseButtonPress):
    boutons = Qt.NoButton if genre == QEvent.MouseButtonRelease else Qt.LeftButton
    QApplication.sendEvent(cible, QMouseEvent(genre, QPointF(pos), QPointF(cible.mapToGlobal(pos)), Qt.LeftButton,
                                              boutons, mods))


def ecran(w, demi=None):
    """Capture du rendu exact de la vue, sans les éléments flottants."""
    w.vue.affiner()
    for e in (w.lampe, w.puce, w.b_prec, w.b_suiv, w.pas):
        e.hide()
    return pixels(w.vue.grab())


@pytest.fixture
def ptm(tmp_path):
    return fabriquer(tmp_path, 'ptm-lrgb')


def _image_entiere(w, ref):
    """La capture à 100 %, centrée : égale à la référence."""
    a = ecran(w)
    ox, oy = w.vue.origine()
    h, w_ = ref.shape[:2]
    return a[oy:oy + h, ox:ox + w_]


def test_e8_02_disque_et_ctrl_glisser(fenetre, qtbot, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    d = w.lampe.disque
    assert w.lampe.isVisible() and w.vue.direction() == (0, 0)
    assert w.direction.text() == 'Lumière : azimut 0°, hauteur 90°'
    c, r = d.COTE // 2, d.COTE // 2 - 7
    glisser(d, QPoint(c, c), QPoint(c + r + 20, c))    # hors du disque : ramené au bord
    assert w.vue.direction() == pytest.approx((1, 0)) and w.direction.text() == 'Lumière : azimut 90°, hauteur 0°'
    d.setFocus()
    nom = w.courant
    for _ in range(10):
        touche(d, Qt.Key_Left)
    touche(d, Qt.Key_Up)
    assert w.vue.direction() == pytest.approx((.5, .05)) and w.courant == nom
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
    assert abs(x) < .02 and y == pytest.approx(.5, abs=.02) and (v.ajuste, v.origine()) == avant
    assert np.abs(_image_entiere(w, reference((x, y))) - reference((x, y))).max() <= 2
    # sans Ctrl : le glisser déplace, le clic reste au 1:1
    glisser(v, milieu, milieu + QPoint(30, 0))
    assert not v.ajuste and v.direction() == (x, y)
    souris(v, QEvent.MouseButtonPress, milieu)
    souris(v, QEvent.MouseButtonRelease, milieu)
    assert v.ajuste


def test_e8_03_trois_rendus(fenetre, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    boutons = w.lampe.boutons
    assert [b.text() for b in boutons.values()] == ['Naturel', 'Reflets', 'Relief']
    assert boutons['naturel'].isChecked() and all(b.isVisible() for b in boutons.values())
    naturel = _image_entiere(w, reference((0, 0)))
    assert np.abs(naturel - reference((0, 0))).max() <= 2
    w.lampe.show()
    boutons['reflets'].click()
    assert w.lampe.force.isVisibleTo(w.lampe) and 'Reflets renforcés' in w.mentions.text()
    w.lampe.force.setValue(0)
    assert np.abs(_image_entiere(w, naturel) - naturel).max() <= 1    # force nulle : le naturel
    w.lampe.force.setValue(100)
    seul = _image_entiere(w, naturel)
    assert (seul == seul[:, :, :1]).all() and np.abs(seul - naturel).max() > 20
    boutons['relief'].click()
    assert 'fausses couleurs' in w.mentions.text() and not w.lampe.force.isVisibleTo(w.lampe)
    touche(w, Qt.Key_Backspace)
    assert w.vue.rendus == ['naturel', 'naturel'] and not w.vue.modifie


@pytest.mark.parametrize('genre', ['ptm', 'hsh', 'relight'])
def test_e8_04_orientation_sur_une_bosse(tmp_path, genre):
    image = lecture.charger(f.bosse_en(tmp_path, genre))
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
def test_e8_06_toutes_les_poses(fenetre, tmp_path, gestes):
    w = fenetre(f.bosse_en(tmp_path, 'ptm'))
    v = w.vue
    v.eclairer(.6, .2)
    objet = v.lumieres[0]
    for g in gestes:
        v.tourner(vue.DROITE if g == 'R' else vue.MIROIR_H)
    assert v.lumieres[0] == objet    # attachée à l'objet : le rendu tourne avec lui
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
def test_e8_05_e8_06_reduction_exacte_a_l_arret(fenetre, qtbot, tmp_path, pas):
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
        """Bas gauche de l'image affichée (la lumière et la pastille couvrent les coins hauts) et sa référence."""
        a = pixels(v.grab())
        ox, oy = v.origine()
        y0, y1 = max(-oy, 0) + 200, min(v.height() - oy, h // pas)
        x0, x1 = max(-ox, 0), min(v.width() - ox, large // pas, max(-ox, 0) + 500)
        return a[oy + y0:oy + y1, ox + x0:ox + x1], attendu[y0:y1, x0:x1]

    for e in (w.b_prec, w.b_suiv):
        e.hide()
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).mean() < 6    # pendant le mouvement : coefficients réduits
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)    # puis seul, à l'arrêt
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).max() <= 2
    v.deplacer(8, 0)    # même lumière : le calcul exact resert, sans approximation
    a, ref = vue_de_l_image()
    assert np.abs(a - ref).max() <= 2 and not v._repos.isActive()


def test_e8_06_reglages_grille_garder(fenetre, qtbot, tmp_path, ptm):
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
    assert v.grille and w.pas.isVisibleTo(v)
    w.basculer_garder()
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.courant.endswith('b.ptm') and v.direction() == pytest.approx((.4, .4)) and v.reglages.negatif
    w.basculer_garder()
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert v.direction() == (0, 0) and not v.reglages.negatif


def test_e8_07_meme_image_et_lumiere_liee(fenetre, qtbot, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    v = w.vue
    v.eclairer(.5, 0)
    menu = w.menu_choix()
    next(a for a in menu.actions() if a.text() == 'Même image').trigger()
    attendre(qtbot, w)
    assert v.mode and v.images[0] is v.images[1]    # une seule fois en mémoire
    assert w.chargeur.octets() == v.images[0].octets
    assert v.liee and w.lampe.liee.isVisibleTo(w.lampe) and v.lumieres[0] == v.lumieres[1]
    v.eclairer(-.5, 0)
    assert v.lumieres[0] == v.lumieres[1] == (-.5, 0)
    w.lampe.liee.click()
    v.eclairer(0, .6)    # le côté actif seulement
    w.lampe.boutons['relief'].click()
    assert v.lumieres == [(-.5, 0), (0, .6)] and v.rendus == ['naturel', 'relief']
    v.activer(0)
    assert w.lampe.disque.x == -.5 and w.lampe.boutons['naturel'].isChecked()
    w.lampe.liee.click()
    assert v.lumieres == [(-.5, 0), (-.5, 0)] and v.rendus == ['naturel', 'naturel']


def test_e8_07_rti_face_a_une_photo(fenetre, qtbot, ecrire, ptm):
    photo = ecrire('photo.png', np.full((H, W, 3), 90, np.uint8))
    w = fenetre(photo)
    w.comparer(str(ptm[0]))
    attendre(qtbot, w)
    v = w.vue
    v.activer(0)
    assert w.lampe.isVisible() and v.cote_lumiere == 1
    v.eclairer(.5, .5)
    w.basculer_comparaison()
    assert not w.lampe.isVisible() and not v.modifie


def test_e8_08_valeurs_calculees_et_infos(fenetre, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    v = w.vue
    v.eclairer(.5, .2)
    (ox, oy) = v.origine()
    p = v.lire(QPoint(ox + 7, oy + 5))
    assert p['calcule'] and (p['x'], p['y']) == (7, 5)
    assert np.abs(np.array(p['valeurs']) - reference((.5, .2))[5, 7]).max() <= 2
    w._pixel(p)
    assert w.pixel.text().startswith('Calculé : x 7, y 5 : R ')
    assert textes.SANS_PROFIL in w.mentions.text()
    w.basculer_infos()
    lignes = dict(w.infos.lignes)
    assert lignes['Format'] == 'PTM' and lignes['Variante'] == 'PTM LRGB'
    assert lignes['Profil du fichier'] == 'sRGB (supposé)'
    assert lignes['Coefficients'] == '6 de luminance, couleur fixe' and lignes['Dimensions'] == f'{W} × {H}'
    assert w.infos.histogramme.attente == 'Indisponible pour un RTI' and not w.infos.ecretees.isEnabled()
    w.ecreter()
    assert w.legende.complet == textes.ECRETEES_RTI


def test_e8_09_copie(fenetre, qtbot, tmp_path, ptm):
    chemin, reference = ptm
    w = fenetre(chemin)
    w.vue.eclairer(.5, .2)
    w.vue.tourner(vue.DROITE)
    lumiere = w.vue.lumieres[0]
    avant = empreinte(chemin)
    w.enregistrer_copie()
    d = w.dialogue_copie
    assert d.calcule.text() == 'RTI : valeurs calculées, rendu naturel' and not d.c_tons.isEnabled()
    assert d.destination == str(tmp_path / 'ptm-lrgb_copie.tif')
    w.vue.eclairer(0, 0)    # la copie garde la lumière du moment où le dialogue s'est ouvert
    d.accept()
    qtbot.waitUntil(lambda: not w.ecriture.occupe(), timeout=5000)
    a = tifffile.imread(d.destination)
    assert a.dtype == np.uint8 and np.abs(np.rot90(a).astype(int) - reference(lumiere)).max() <= 2
    assert empreinte(chemin) == avant
    # avec un réglage de tons, coché : recalculé depuis le rendu
    w.vue.retablir()
    w.basculer_negatif()
    w.enregistrer_copie()
    d = w.dialogue_copie
    d.c_tons.setChecked(True)
    d.accept()
    qtbot.waitUntil(lambda: not w.ecriture.occupe(), timeout=5000)
    negatif = tifffile.imread(d.destination).astype(int)
    assert d.destination.endswith('ptm-lrgb_copie_2.tif') and np.abs(negatif - (255 - reference((0, 0)))).max() <= 2
    f.relight(tmp_path / 'stele', f.aleatoire(9, H, W), 'ptm', 'lrgb')
    from depoli import copie

    assert copie.proposer(tmp_path / 'stele' / 'info.json') == str(tmp_path / 'stele_copie.tif')


def test_e8_01_abandon(tmp_path, ptm):
    import threading

    from depoli.segments import Annule

    annule = threading.Event()
    annule.set()
    with pytest.raises(Annule):
        lecture.charger(ptm[0], annule)


def test_e8_01_memoire_controlee(tmp_path, ptm, monkeypatch):
    monkeypatch.setattr(lecture, 'memoire_disponible', lambda: lecture.RESERVE + 100)
    with pytest.raises(lecture.Illisible, match='mémoire disponible'):
        lecture.charger(ptm[0])
