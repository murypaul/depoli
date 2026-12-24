"""Lot 18 : recaler deux images en comparaison. Références en numpy, sans appeler le code testé."""
import math

import fabrique
import numpy as np
import pytest
from conftest import GRAND, attendre, pret
from fabrique import lisse, pyramide
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from depoli import textes
from depoli.interface.analyse import mentions_analyse
from depoli.interface.vue import BASCULE, COTE, COTE_LOUPE, DIFFERENCE, RIDEAU, SANS_RECALAGE
from depoli.lecture import zones
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V, composer
from outils import glisser, pixels, souris, touche

POSES = [(), (DROITE,), (DROITE, DROITE), (GAUCHE,), (MIROIR_H,), (MIROIR_V,), (MIROIR_H, DROITE),
         (MIROIR_V, DROITE)]


def rvb(tampon):
    return np.stack([(tampon >> d) & 255 for d in (16, 8, 0)], -1).astype(int)


def brut(h=240, w=320, graine=5):
    return fabrique.hasard(h, w, graine=graine)


@pytest.fixture
def deux(ecrire):
    """Deux fois la même image, en deux fichiers."""
    a = brut()
    return ecrire('a.png', a), ecrire('b.png', a), a.astype(int)


def comparer(fenetre, qtbot, gauche, droite, **options):
    w = fenetre(gauche, **options)
    w.comparer(str(droite))
    attendre(qtbot, w)
    pret(qtbot, w)
    return w


def reference(a, v, pose=(1, 0, 0, 1), d=(0, 0), angle=0.0, zoom=None, centre=None):
    """La vue entière d'un côté, d'après la formule : u - D/2 = Pose (R(angle) (X - C) + d), l'écran montrant le
    point `centre` du repère tourné (défaut : le milieu) au milieu de la vue."""
    h, w = a.shape[:2]
    p, q, r, s = pose
    dw, dh = (w, h) if p else (h, w)
    L, H = v.taille()
    z = v.zoom() if zoom is None else zoom
    cx, cy = (dw / 2, dh / 2) if centre is None else centre
    ox, oy = math.floor(L / 2 - z * cx + .5), math.floor(H / 2 - z * cy + .5)
    j, i = np.mgrid[0:H, 0:L]
    u, t = (i + .5 - ox) / z - dw / 2, (j + .5 - oy) / z - dh / 2
    x, y = p * u + r * t - d[0], q * u + s * t - d[1]    # transposée de la pose
    c, sn = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    X, Y = c * x + sn * y + w / 2, -sn * x + c * y + h / 2
    dedans = (X >= 0) & (Y >= 0) & (X < w) & (Y < h)
    sortie = np.full((H, L, 3), v.fond)
    sortie[dedans] = a[Y[dedans].astype(int), X[dedans].astype(int)]
    return sortie


def montre(v, k=None):
    """Le tampon du côté `k` en bascule : la vue entière."""
    L, H = v.taille()
    return rvb(v.composer()[v.actif if k is None else k][:H, :L])


def milieu(v):
    return QPointF(v.width() / 2, v.height() / 2)


def ouvrir_outil(w):
    w.vue.superposer(BASCULE)
    w.vue.recaler(True)


def test_e18_7_sans_recalage_rien_ne_change(fenetre, qtbot, deux):
    """Affines et pixels identiques, bit à bit, avant, pendant et après l'outil, poses et zooms compris."""
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    for pose in POSES:
        v.retablir()
        for t in pose:
            v.tourner(t)
        for action in (v.tout, v.un_pour_un, lambda: v.zoomer(3.3), lambda: v.zoomer(.21),
                       lambda: v.deplacer(13.3, -7)):
            action()
            avant = [v.affine(k) for k in (0, 1)], [t.copy() for t in v.composer()]
            v.recaler(True)
            v.decaler(5, 3)
            v.annuler_recalage()
            v.recaler(False)
            assert [v.affine(k) for k in (0, 1)] == avant[0]
            for x, y in zip(v.composer(), avant[1], strict=True):
                np.testing.assert_array_equal(x, y)
            # l'affine d'avant le recalage, récrite ici
            (ox, oy), i = v.origine(0), 1 / v.zoom(0)
            p, q, r, s = v.aides[0].pose
            tx, ty = 320 if p + r < 0 else 0, 240 if q + s < 0 else 0
            ox -= v.volet(0)[2]
            assert v.affine(0) == [p * i, r * i, tx - (p * ox + r * oy) * i,
                                   q * i, s * i, ty - (q * ox + s * oy) * i]


@pytest.mark.parametrize('pose', POSES)
def test_e18_4_decalage_entier_exact_au_un_pour_un(fenetre, qtbot, deux, pose):
    a = deux[2]
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    for t in pose:
        v.tourner(t)
    ouvrir_outil(w)
    v.un_pour_un()
    for cle, n in ((Qt.Key_Right, 3), (Qt.Key_Up, 2)):
        for _ in range(n):
            touche(w, cle)
    touche(w, Qt.Key_Down, Qt.ShiftModifier)
    dx, dy, angle = v.recalage(1)
    assert angle == 0 and isinstance(dx, int) and isinstance(dy, int)
    p, q, r, s = v.aides[1].pose
    assert (p * dx + q * dy, r * dx + s * dy) == (3, 8)    # à l'écran : 3 à droite, 10 - 2 vers le bas
    obtenu = montre(v)
    np.testing.assert_array_equal(obtenu, reference(a, v, v.aides[1].pose, (dx, dy)))
    for pos in (milieu(v), milieu(v) + QPointF(17, -23)):
        lu = v.lire(pos)
        assert lu['valeurs'] == list(a[lu['y'], lu['x']])
        bx, by = v.pixel_ecran(pos)
        assert list(obtenu[by, bx]) == lu['valeurs']


def test_e18_2_glisser_ne_deplace_que_le_cote_actif(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4)
    centre, depart = v.centre(1), milieu(v).toPoint()
    glisser(v, depart, depart + QPoint(41, -22))
    assert v.recalage(1) == (10, -5, 0) and v.recalage(0) is None and v.centre(1) == centre    # 41/4, -22/4 arrondis
    glisser(v, depart, depart + QPoint(41, -22))
    assert v.recalage(1) == (21, -11, 0)    # la valeur brute s'accumule : 20,5 et -11
    # le clic simple garde son rôle
    z = v.zoom()
    souris(v, QEvent.MouseButtonPress, depart)
    souris(v, QEvent.MouseButtonRelease, depart)
    assert v.zoom() != z and v.recalage(1) == (21, -11, 0)
    v.recaler(False)
    glisser(v, depart, depart + QPoint(30, 0))
    assert v.recalage(1) == (21, -11, 0)


def test_e18_2_echap_quitte_l_outil_sans_perdre(fenetre, qtbot, deux, ecrire):
    ecrire('c.png', brut(graine=6))
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    w.basculer_analyse()
    panneau = w.flottants.analyse
    panneau.b_recaler.click()
    assert v.recalant and panneau.decalage.isVisible() and not panneau.b_annuler.isVisible()
    touche(w, Qt.Key_Right, Qt.ShiftModifier)
    assert v.recalage(1) == (10, 0, 0) and panneau.b_annuler.isVisible()
    touche(w, Qt.Key_Escape)
    assert not v.recalant and v.mode == COTE and v.recalage(1) == (10, 0, 0)
    assert not panneau.decalage.isVisible()
    for cle, attendu in ((Qt.Key_Right, None), (Qt.Key_Left, (10, 0, 0))):    # hors outil : image voisine
        touche(w, cle)
        attendre(qtbot, w)
        assert v.recalage(1) == attendu
    touche(w, Qt.Key_Escape)
    assert not v.mode


def test_e18_2_l_outil_se_ferme_avec_la_comparaison(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    w.vue.recaler(True)
    touche(w, Qt.Key_C)
    assert not w.vue.mode and not w.vue.recalant
    w.vue.recaler(True)    # hors comparaison : sans objet
    assert not w.vue.recalant


@pytest.mark.parametrize('angle', (.01, 1.3, -7.2, 45))
def test_e18_3_rotation_contre_la_reference(fenetre, qtbot, deux, angle):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.decaler(7, -4)
    v.pivoter(round(angle * 100))
    dx, dy, c = v.recalage(1)
    assert c == round(angle * 100)
    np.testing.assert_array_equal(montre(v), reference(deux[2], v, (1, 0, 0, 1), (dx, dy), angle))


@pytest.mark.parametrize('pose', [(), (DROITE,), (MIROIR_H,)])
def test_e18_3_le_point_au_centre_reste(fenetre, qtbot, deux, pose):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    for t in pose:
        v.tourner(t)
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.deplacer(-90, 60)
    v.decaler(5, 9)

    def au_centre():
        dx, dy, angle = v.recalage(1) or (0, 0, 0)
        p, q, r, s = v.aides[1].pose
        dw, dh = v.dims(1)
        cx, cy = v.centre(1)
        u, t = cx - dw / 2, cy - dh / 2
        x, y = p * u + r * t - dx, q * u + s * t - dy
        c, sn = math.cos(math.radians(angle / 100)), math.sin(math.radians(angle / 100))
        return c * x + sn * y, -sn * x + c * y

    avant = au_centre()
    for pas in (10, 10, 1, -10, 10, 500):
        v.pivoter(pas)
        assert au_centre() == pytest.approx(avant, abs=1e-6)
    v.pivoter(-521)
    assert v.recalage(1) == (5 if not pose else v.recalage(1)[0], v.recalage(1)[1], 0)
    assert au_centre() == pytest.approx(avant, abs=1e-6)    # retour à 0 : le décalage entier d'avant


def test_e18_3_borne_et_boutons(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    w.basculer_analyse()
    w.vue.recaler(True)
    boutons = w.flottants.analyse.b_pivots
    assert [b.text() for b in boutons] == list(textes.PIVOTS) and all(b.autoRepeat() for b in boutons)
    for b in (boutons[3], boutons[3], boutons[2], boutons[1]):
        b.click()
    assert v.recalage(1)[2] == 10 + 10 + 1 - 1
    assert w.flottants.analyse.decalage.text() == '0 ; 0 px   0,20°'
    for _ in range(3):
        v.pivoter(4000)
    assert v.recalage(1)[2] == 4500
    v.decaler(10000, -10000, entier=True)
    assert abs(v.recalage(1)[0]) <= 320 and abs(v.recalage(1)[1]) <= 240


def test_e18_5_difference_nulle_apres_recalage(fenetre, qtbot, ecrire):
    grand = brut(300, 400)
    a, b = grand[20:220, 20:320], grand[24:224, 13:313]    # le pixel (x, y) de a est en (x + 7, y - 4) dans b
    w = comparer(fenetre, qtbot, ecrire('a.png', a), ecrire('b.png', b))
    v = w.vue
    v.superposer(DIFFERENCE)
    v.un_pour_un()
    v.recaler(True)
    v.decaler(-7, 4, entier=True)
    t = montre(v)
    L, H = v.taille()
    ox, oy = math.floor(L / 2 - 150 + .5), math.floor(H / 2 - 100 + .5)
    commun = np.zeros((H, L), bool)
    commun[oy + 4:oy + 200, ox:ox + 300 - 7] = True
    assert (t[commun] == 0).all() and (t[~commun] == v.fond).all()


@pytest.fixture
def inegales(ecrire):
    """Le recadrage central impair de la même image : 320 x 240 et 301 x 229."""
    a = brut()
    return ecrire('g.png', a), ecrire('p.png', a[5:234, 9:310]), a.astype(int)


def test_e18_5_dimensions_differentes_ecart_constant(fenetre, qtbot, inegales):
    w = comparer(fenetre, qtbot, inegales[0], inegales[1])
    v = w.vue
    v.superposer(DIFFERENCE)
    assert v.refus_difference() and not v.cale
    v.recaler(True)
    assert v.cale and not v.refus_difference() and v.zoom(0) == v.zoom(1)
    v.superposer(BASCULE)
    v.un_pour_un()
    for zoom in (1, 2, 1):
        v.zoomer(zoom / v.zoom())
        ecarts = set()
        for dx, dy in ((0, 0), (-1, 0), (-3, 1), (-7, -5), (40, 33), (1, 1)):
            v.deplacer(dx, dy)
            pos = milieu(v)
            (x0, y0), (x1, y1) = v.point_image(pos, 0), v.point_image(pos, 1)
            ecarts.add((round(x0 - x1, 6), round(y0 - y1, 6)))
        assert len(ecarts) == 1, ecarts
    (ex, ey), = ecarts
    assert (ex, ey) == (10, 6)    # entier : (320 - 301) / 2 et (240 - 229) / 2 à un demi-pixel près
    v.decaler(9 - 10, 5 - 6, entier=True)    # le recadrage est à (9, 5)
    v.superposer(DIFFERENCE)
    v.activer(1)
    t = montre(v)
    assert set(np.unique(t)) == {0, v.fond} and (t == 0).sum(axis=1).max() > 200


def test_e18_5_la_vue_ne_saute_pas(fenetre, qtbot, inegales):
    w = comparer(fenetre, qtbot, inegales[0], inegales[1])
    v = w.vue
    v.superposer(BASCULE)
    for actif in (0, 1):
        v.activer(actif)
        for action in (v.tout, v.un_pour_un, lambda: (v.zoomer(3), v.deplacer(-77, 31))):
            action()
            avant = v.affine(actif)
            v.recaler(True)
            # image entière : l'appoint d'un demi-pixel peut déplacer l'arrondi d'un pixel d'écran
            marge = 1 if v.ajuste else 1e-9
            assert v.affine(actif) == pytest.approx(avant, abs=marge)
            v.recaler(False)
            assert v.affine(actif) == pytest.approx(avant, abs=marge)


@pytest.mark.parametrize('lie', (True, False))
def test_e18_5_quart_de_tour_lie_et_non_lie(fenetre, qtbot, deux, lie):
    a = deux[2]
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.decaler(12, -6, entier=True)
    v.lier(lie)
    v.tourner(DROITE)
    np.testing.assert_array_equal(montre(v, 1), reference(a, v, v.aides[1].pose, (12, -6)))
    assert v.aides[1].pose == composer(DROITE, (1, 0, 0, 1)) and v.recalage(1) == (12, -6, 0)
    v.activer(0)
    assert (v.aides[0].pose != (1, 0, 0, 1)) == lie
    np.testing.assert_array_equal(montre(v, 0), reference(a, v, v.aides[0].pose))


def test_e18_6_retenu_par_paire(fenetre, qtbot, ecrire):
    chemins = [ecrire(f's/{n}.png', brut(60, 80, n)) for n in (1, 2, 3)]
    w = comparer(fenetre, qtbot, chemins[0], chemins[1])
    v = w.vue
    v.recaler(True)
    v.decaler(4, 2, entier=True)

    def montrer(c):
        w.comparer(str(c))
        attendre(qtbot, w)
        pret(qtbot, w)

    montrer(chemins[2])
    assert v.recalage(1) is None and v.recalage(0) is None
    montrer(chemins[1])
    assert v.recalage(1) == (4, 2, 0)
    montrer(chemins[0])    # la même image des deux côtés : deux côtés distincts
    assert v.recalage(1) is None
    v.decaler(1, 0, entier=True)
    v.activer(0)
    v.decaler(0, 3, entier=True)
    assert (v.recalage(0), v.recalage(1)) == ((0, 3, 0), (1, 0, 0))


def test_e18_6_retablir_et_annuler(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    v.recaler(True)
    v.pivoter(10)
    v.recaler(False)
    assert v.modifie and v.retablissable and w.flottants.puce.isVisible()
    w.flottants.b_retablir.click()
    assert v.recalage(1) is None and not v.modifie and v.recalages and not v.cale
    w.basculer_analyse()
    v.recaler(True)
    v.decaler(2, 0, entier=True)
    v.activer(0)
    v.decaler(0, 2, entier=True)
    v.lier(False)
    v.retablir()    # non lié : le seul côté actif
    assert v.recalage(0) is None and v.recalage(1) == (2, 0, 0)
    w.flottants.analyse.b_annuler.click()
    assert v.recalage(1) is None and v._brut(1) == SANS_RECALAGE


def test_e18_6_mentions_et_copie_enregistree(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    v.recaler(True)
    assert textes.MENTION_RECALEES not in mentions_analyse(v)
    v.decaler(2, 0, entier=True)
    assert textes.MENTION_RECALEES in mentions_analyse(v)
    v.pivoter(1)
    assert textes.MENTION_REECHANTILLONNEES in mentions_analyse(v)
    assert textes.MENTION_REECHANTILLONNEES in w.etat.mentions.text()
    w.copies.ouvrir()
    assert w.copies.dialogue.outils.text() == textes.COPIE_OUTILS
    w.copies.dialogue.reject()
    v.activer(0)    # le côté enregistré n'est pas recalé
    w.copies.ouvrir()
    assert not hasattr(w.copies.dialogue, 'outils')
    w.copies.dialogue.reject()


def test_e18_6_fermer_la_comparaison_ne_deplace_pas(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.decaler(13, -8, entier=True)
    avant = montre(v)
    w.fermer_comparaison()
    pret(qtbot, w)
    assert not v.recalant and v.recalage(0) is None
    np.testing.assert_array_equal(montre(v, 0), avant)


def test_e18_6_les_aides_suivent(fenetre, qtbot, deux):
    a = deux[2]
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.un_pour_un()
    v.decaler(20, 11, entier=True)
    L, H = v.taille()
    ox, oy = math.floor(L / 2 - 160 + .5) + 20, math.floor(H / 2 - 120 + .5) + 11
    # grille
    v.quadriller(True, 4, 3)
    xs, ys = v.lignes_grille(1)
    assert (xs[0], xs[2], ys[0], ys[1]) == (ox, ox + 160, oy, oy + 80)
    # règle et pipette, en pixels de l'image
    pos = QPointF(ox + 40.5, oy + 30.5)
    assert v.pixel_sous(pos) == (40, 30)
    v.mesurer(True)
    v.poser_point(pos, 1)
    assert v.points(1) == [(40.5, 30.5)] and v._place(v.points(1)[0], 1) == (ox + 40.5, oy + 30.5)
    v.pipeter(True)
    v.pointeur = pos
    v._suivre()
    assert v.visee() == (1, 40, 30)
    # loupe : au centre, le pixel sous le pointeur
    v.louper(True)
    loupe = rvb(v.composer_loupe()[0])
    n = loupe.shape[0] // 2
    np.testing.assert_array_equal(loupe[n - 20:n + 21, n - 20:n + 21], a[10:51, 20:61])
    # copie de la vue : la boîte de l'image décalée
    v.louper(False)
    v.quadriller(False)
    v.mesurer(False)
    v.pipeter(False)
    image = v.instantane()[0]
    assert (image.width(), image.height()) == (320, 240)
    np.testing.assert_array_equal(pixels(image), a)


def test_e18_6_grille_et_copie_tournees(fenetre, qtbot, deux):
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.un_pour_un()
    v.pivoter(3000)
    v.quadriller(True, 2, 2)
    (x0, y0), (x1, y1) = v.traits_grille(1)[0]    # le bord gauche de l'image
    L, H = v.taille()
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    ox, oy = math.floor(L / 2 - 160 + .5), math.floor(H / 2 - 120 + .5)
    assert (x0, y0) == pytest.approx((ox + 160 - 160 * c + 120 * s, oy + 120 - 160 * s - 120 * c))
    assert (x1, y1) == pytest.approx((ox + 160 - 160 * c - 120 * s, oy + 120 - 160 * s + 120 * c))
    v.quadriller(False)
    image = v.instantane()[0]
    attendu = montre(v)    # à l'écran : la rotation est vérifiée contre la référence au zoom 4
    large, haut = 320 * c + 240 * s, 320 * s + 240 * c
    assert abs(image.width() - large) <= 1 and abs(image.height() - haut) <= 1
    x, y = math.ceil(ox + 160 - large / 2 - .5), math.ceil(oy + 120 - haut / 2 - .5)
    np.testing.assert_array_equal(pixels(image), attendu[y:y + image.height(), x:x + image.width()])
    v.quadriller(True)    # la grille tournée se trace
    v.grab()


def test_e18_4_zones_ecretees_sous_rotation(fenetre, qtbot, ecrire):
    a = np.full((240, 320, 3), 100, np.uint8)
    a[100:140, 140:200] = 255
    w = comparer(fenetre, qtbot, ecrire('a.png', a), ecrire('b.png', a))
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.ecreter(True)
    pret(qtbot, w)
    v.pivoter(700)
    attendu = reference(a.astype(int), v, angle=7)
    attendu[(attendu == 255).all(-1)] = (255, 64, 51)    # rendu.LUMIERES
    np.testing.assert_array_equal(montre(v), attendu)


def test_e18_5_fichier_lu_par_zones(fenetre, qtbot, monkeypatch, tmp_path):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)
    a = lisse(900, 1300)
    chemin = pyramide(tmp_path / 'p.tif', a)
    z, e = (comparer(fenetre, qtbot, chemin, chemin, budget=b) for b in (8_000_000, GRAND))
    assert isinstance(z.vue.image, zones.ImageZones) and not isinstance(e.vue.image, zones.ImageZones)
    for w in (z, e):
        ouvrir_outil(w)
    for action in (lambda v: v.un_pour_un(), lambda v: v.pivoter(1234), lambda v: v.decaler(-300, 190),
                   lambda v: v.deplacer(-250, 130), lambda v: v.zoomer(.6), lambda v: v.zoomer(.4),
                   lambda v: v.tourner(DROITE), lambda v: v.pivoter(-2500), lambda v: v.zoomer(9)):
        action(z.vue)
        action(e.vue)
        pret(qtbot, z)
        pret(qtbot, e)
        np.testing.assert_array_equal(montre(z.vue), montre(e.vue))


def test_e18_5_rti(fenetre, qtbot, ptm):
    chemin = ptm[0]
    w = comparer(fenetre, qtbot, chemin, chemin)
    v = w.vue
    ouvrir_outil(w)
    v.zoomer(4 / v.zoom())
    v.decaler(3, -2, entier=True)
    v.pivoter(900)
    image = v.montree(1)
    codes = image.rti.calculer(0, (0, 0, image.largeur, image.hauteur), *image.cle, fils=1).astype(int)
    np.testing.assert_array_equal(montre(v), reference(codes, v, d=v.recalage(1)[:2], angle=9))


def test_e18_2_rideau_et_modificateurs(fenetre, qtbot, deux):
    """En rideau, le glisser va au côté où il commence ; les flèches à la ligne quand elle a le clavier."""
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    w.disposer(RIDEAU)
    v.recaler(True)
    v.zoomer(2 / v.zoom())
    pos = QPoint(v.width() // 4, v.height() // 2)
    glisser(v, pos, pos + QPoint(20, 0))
    assert v.actif == 0 and v.recalage(0) == (10, 0, 0) and v.recalage(1) is None
    for genre, p in ((QEvent.MouseButtonPress, pos), (QEvent.MouseMove, pos + QPoint(0, 20))):
        e = QMouseEvent(genre, QPointF(p), QPointF(v.mapToGlobal(p)), Qt.LeftButton, Qt.LeftButton,
                        Qt.ControlModifier)
        QApplication.sendEvent(v, e)
    souris(v, QEvent.MouseButtonRelease, pos + QPoint(0, 20))
    assert v.recalage(0) == (10, 10, 0)    # Ctrl ne sert qu'à la lumière d'un RTI


@pytest.mark.parametrize('actif', (0, 1))
def test_e18_7_outil_ouvert_puis_ferme_tailles_differentes(fenetre, qtbot, ecrire, actif):
    """Sans avoir rien recalé, la vue d'avant revient : « Image entière » et le zoom propre à chaque côté."""
    a = brut(600, 800)
    w = comparer(fenetre, qtbot, ecrire('g.png', a), ecrire('p.png', a[:300, :350]))
    v = w.vue
    v.activer(actif)

    def recaler_annuler():
        v.recaler(True)
        v.decaler(4, 2, entier=True)
        v.pivoter(10)
        v.annuler_recalage()
        v.recaler(False)

    for cadrer in (v.tout, lambda: v.zoomer(3)):
        cadrer()
        avant = v.ajuste, v.zoom(0), v.zoom(1), v.affine(0), v.affine(1)
        for action in (lambda: (v.recaler(True), v.recaler(False)), recaler_annuler):
            action()
            assert (v.ajuste, v.zoom(0), v.zoom(1), v.affine(0), v.affine(1)) == avant
    v.recaler(True)    # la vue déplacée entre-temps reste où elle est
    v.un_pour_un()
    v.recaler(False)
    assert v.zoom() == 1 and not v.ajuste


@pytest.mark.parametrize('pose', POSES)
def test_e18_3_sens_et_valeurs_de_l_ecran(fenetre, qtbot, deux, pose):
    """+0,1 tourne dans le sens horaire de l'écran, la flèche droite pousse vers la droite, l'affichage le dit."""
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    for t in pose:
        v.tourner(t)
    ouvrir_outil(w)
    w.basculer_analyse()
    v.un_pour_un()
    touche(w, Qt.Key_Right)
    touche(w, Qt.Key_Right)
    touche(w, Qt.Key_Up)
    assert v.recalage_vu() == (2, -1, 0)
    assert w.flottants.analyse.decalage.text() == textes.DECALAGE.format(2, -1, '0,00')
    cy, (p, q, r, s) = v.centre()[1], v.aides[1].pose

    def a_droite():    # le point de l'image vu à 50 pixels à droite du centre
        x, y = v.point_image(QPointF(milieu(v).x() + 50, milieu(v).y()), 1)
        return v.vers_vue(x, y, 1), (x, y)

    _, point = a_droite()
    v.pivoter(100)
    assert v.vers_vue(*point, 1)[1] > cy + .5    # descendu : sens horaire
    assert v.recalage_vu()[2] == 100
    assert v.recalage(1)[2] == 100 * (p * s - q * r)


def test_e18_2_l_outil_ne_retient_pas_les_fleches_sans_effet(fenetre, qtbot, deux, ecrire, monkeypatch):
    ecrire('c.png', brut())
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    monkeypatch.setattr(w, 'en_plein_ecran', lambda: True)
    QApplication.sendEvent(w, QEvent(QEvent.WindowStateChange))
    assert not v.recalant    # panneau masqué
    monkeypatch.undo()
    v.recaler(True)
    v.vider('illisible', 0)
    assert v.recalant and not v.deplacable
    avant = v.images[1].chemin
    touche(w, Qt.Key_Left)
    qtbot.waitUntil(lambda: v.images[1] is not None and v.images[1].chemin != avant, timeout=5000)


@pytest.mark.parametrize('mode', (BASCULE, DIFFERENCE))
def test_e18_6_loupe_centree_sous_rotation(fenetre, qtbot, deux, mode):
    a = deux[2]
    w = comparer(fenetre, qtbot, deux[0], deux[1])
    v = w.vue
    ouvrir_outil(w)
    v.superposer(mode)
    v.recaler(True)
    v.pivoter(1234)
    v.zoomer(4 / v.zoom())
    v.louper(True)
    n = COTE_LOUPE // 2
    for dx in range(-40, 41, 9):
        for dy in range(-30, 31, 7):
            v.pointeur = QPointF(milieu(v).x() + dx + .5, milieu(v).y() + dy + .5)
            i, j = v.pixel_sous(v.pointeur)
            attendu = a[j, i]
            if mode == DIFFERENCE:
                x, y = v.point_image(v.pointeur, 0)
                attendu = np.minimum(abs(attendu - a[int(y), int(x)]) * v.facteur, 255)
            assert np.abs(rvb(v.composer_loupe()[0])[n, n] - attendu).max() <= 1
