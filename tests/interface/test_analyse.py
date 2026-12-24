"""Lot 9 : outils d'analyse. Références en numpy, sans appeler le code testé."""
import fabrique
import fabrique_rti
import numpy as np
import pytest
import reference
from conftest import GRAND, attendre, pret
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from depoli import noyau, rendu, textes
from depoli.interface.vue import BASCULE, COTE, COTE_LOUPE, DIFFERENCE, RIDEAU
from depoli.lecture import zones
from depoli.orientation import DROITE
from outils import glisser, pos_du_pixel, souris, touche

L = COTE_LOUPE // 2


def couleurs(h, w, graine=3, maxi=40):
    """Teintes voisines et corrélées autour d'un brun : ce que les couleurs décorrélées écartent."""
    hasard = np.random.default_rng(graine)
    clair = hasard.integers(0, maxi, (h, w, 1))
    teinte = hasard.integers(0, maxi // 4, (h, w, 3))
    return (np.array([120, 100, 80]) + clair + teinte).astype(np.uint8)


def gris(h, w, graine=4):
    v = np.random.default_rng(graine).integers(60, 200, (h, w, 1), np.uint8)
    return np.repeat(v, 3, 2)


def rvb(tampon):
    return np.stack([(tampon >> d) & 255 for d in (16, 8, 0)], -1).astype(int)


def image_a_l_ecran(v, k=0):
    """La partie du tampon couverte par l'image au côté k, en (h, w, 3)."""
    (ox, oy), z, (w, h) = v.origine(k), v.zoom(k), v.dims(k)
    s0 = v.volet(k)[2]
    t = v.composer()[k]
    x, y = ox - s0, oy
    return rvb(t[max(y, 0):min(y + round(h * z), t.shape[0]), max(x, 0):min(x + round(w * z), t.shape[1])])


def decorreler_ref(codes, mesure):
    """codes, mesure : (h, w, 3) de 0 à 1. Transformation mesurée sur `mesure`, appliquée à `codes`."""
    v = mesure.reshape(-1, 3)
    moyenne = v.mean(0)
    variances, axes = np.linalg.eigh(np.cov(v, rowvar=False))
    t = axes @ np.diag(.2 / np.sqrt(np.maximum(variances, (1 / 255) ** 2))) @ axes.T
    return np.rint(np.clip((codes - moyenne) @ t.T + moyenne, 0, 1) * 255)


def contraste_local_ref(codes, dose, rayon=32):
    """Écart à la moyenne du voisinage, divisé par l'écart type, pixel par pixel. codes : (h, w, 3) de 0 à 1."""
    y = np.rint(np.clip(codes @ [.2126, .7152, .0722], 0, 1) * 65535) / 65535
    h, w = y.shape
    sortie = np.empty_like(codes)
    for j in range(h):
        for i in range(w):
            v = y[max(j - rayon, 0):j + rayon + 1, max(i - rayon, 0):i + rayon + 1]
            sortie[j, i] = codes[j, i] + dose * .18 * (y[j, i] - v.mean()) / (v.std() + .04)
    return np.rint(np.clip(sortie, 0, 1) * 255)


def enfoncer(w, cle=Qt.Key_L, genre=QEvent.KeyPress, repetee=False):
    QApplication.sendEvent(w, QKeyEvent(genre, cle, Qt.NoModifier, '', repetee))


def test_tout_eteint_a_l_ouverture_et_un_seul_bouton(fenetre, ecrire):
    w = fenetre(ecrire('a.png', couleurs(40, 60)))
    a = w.vue.aides[0]
    assert a.filtres.couleurs is None and a.filtres.local == 0 and a.filtres.canal is None and not a.regle
    assert not w.vue.loupe and not w.vue.modifie and not w.flottants.analyse.isVisible()
    w.bas.b_analyse.click()
    assert w.flottants.analyse.isVisible() and w.bas.b_analyse.isChecked()
    assert not w.vue.modifie and not w.flottants.analyse.comparaison.isVisible()
    touche(w, Qt.Key_A)
    assert not w.flottants.analyse.isVisible()


def test_e9_01_couleurs_decorrelees_mesurees_puis_figees(fenetre, ecrire):
    a = couleurs(500, 700)
    a[:, 350:] = couleurs(500, 350, graine=9, maxi=90)    # la droite a d'autres statistiques
    w = fenetre(ecrire('a.png', a), taille=(500, 500))
    v = w.vue
    v.un_pour_un()
    v.deplacer(2000, 0)    # le bord gauche de l'image
    neutre = v.composer()[0].copy()
    visible = image_a_l_ecran(v) / 255
    w.bas.b_analyse.click()
    w.flottants.analyse.b_decorrelees.click()
    assert v.aides[0].filtres.couleurs is not None
    attendu = decorreler_ref(visible, visible)
    assert np.abs(image_a_l_ecran(v) - attendu).max() <= 1
    assert image_a_l_ecran(v).std() > 1.5 * visible.std() * 255
    QApplication.processEvents()
    assert v.modifie and w.flottants.puce.isVisible()
    assert textes.MENTION_DECORRELEES in w.etat.mentions.text()
    matrice = v.aides[0].filtres.couleurs.matrice.copy()
    avant = v.composer()[0].copy()
    v.deplacer(-40, 0)
    np.testing.assert_array_equal(avant[:, 40:], v.composer()[0][:, :-40])    # mêmes couleurs, plus à gauche
    v.deplacer(-4000, 0)
    v.zoomer(.5)
    v.composer()
    np.testing.assert_array_equal(v.aides[0].filtres.couleurs.matrice, matrice)
    w.flottants.analyse.b_remesurer.click()
    v.composer()
    assert np.abs(v.aides[0].filtres.couleurs.matrice - matrice).max() > .1
    touche(w, Qt.Key_Backspace)
    assert v.aides[0].filtres.couleurs is None and not v.modifie
    v.tout()
    v.un_pour_un()
    v.deplacer(2000, 0)
    np.testing.assert_array_equal(v.composer()[0], neutre)


@pytest.mark.parametrize('canaux', [1, 3])
def test_e9_01_image_grise_sans_effet_et_signalee(fenetre, ecrire, canaux):
    a = gris(80, 90)
    w = fenetre(ecrire('g.png', a if canaux == 3 else np.ascontiguousarray(a[:, :, 0])))
    avant = w.vue.composer()[0].copy()
    w.basculer_analyse()
    w.vue.decorreler(True)
    np.testing.assert_array_equal(w.vue.composer()[0], avant)
    QApplication.processEvents()
    assert w.flottants.analyse.gris.isVisible() and textes.GRIS_SANS_EFFET in w.etat.mentions.text()
    assert textes.MENTION_DECORRELEES not in w.etat.mentions.text() and not w.vue.modifie


@pytest.mark.parametrize('dose', [50, 100])
def test_e9_02_contraste_local_contre_la_reference(fenetre, ecrire, dose):
    a = couleurs(110, 130, maxi=80)
    w = fenetre(ecrire('a.png', a))
    w.vue.contraster(dose)
    assert w.vue.zoom() == 1
    assert np.abs(image_a_l_ecran(w.vue) - contraste_local_ref(a / 255, dose / 100)).max() <= 1
    assert textes.MENTION_LOCAL in w.etat.mentions.text()
    w.vue.contraster(0)
    np.testing.assert_array_equal(image_a_l_ecran(w.vue), a)


@pytest.mark.parametrize('zoom', [1.0, .5, 3.0])
def test_e9_02_meme_pixel_quel_que_soit_le_cadrage(fenetre, ecrire, zoom):
    w = fenetre(ecrire('a.png', couleurs(1400, 1600, maxi=100)), taille=(700, 600))
    v = w.vue
    v.zoomer(zoom / v.zoom())
    v.contraster(80)
    avant = v.composer()[0].copy()
    pas = 66
    v.deplacer(-pas, -pas)
    np.testing.assert_array_equal(v.composer()[0][:-pas, :-pas], avant[pas:, pas:])


def test_e9_03_canal_isole_pris_dans_le_fichier(fenetre, ecrire):
    a = fabrique.hasard(60, 80, 3, np.uint16)
    w = fenetre(ecrire('a.tif', a, icc_=fabrique.profil('adobe')))
    v = w.vue
    avant = v.composer()[0].copy()
    w.basculer_analyse()
    for c in range(3):
        w.flottants.analyse.b_canaux[c].click()
        assert [b.isChecked() for b in w.flottants.analyse.b_canaux] == [k == c for k in range(3)]
        plan = np.repeat(reference.lineaire(a[:, :, c:c + 1].astype(float), 'adobe', 65535), 3, 2)
        attendu = np.rint(reference.vers_ecran(plan, 'srgb', 'srgb'))
        obtenu = image_a_l_ecran(v)
        assert (obtenu[..., 0] == obtenu[..., 1]).all() and (obtenu[..., 1] == obtenu[..., 2]).all()
        assert np.abs(obtenu - attendu).max() <= 1
        assert textes.MENTION_CANAL.format(textes.NOMS_CANAUX[c].lower()) in w.etat.mentions.text()
    w.flottants.analyse.b_canaux[2].click()    # éteint
    np.testing.assert_array_equal(v.composer()[0], avant)


def test_e9_04_loupe_un_pour_un_sous_le_pointeur(fenetre, ecrire):
    a = fabrique.coordonnees(1500, 2000)
    w = fenetre(ecrire('g.png', a), taille=(900, 700))
    v = w.vue
    zoom, centre = v.zoom(), v.centre()
    pos = pos_du_pixel(v, 900, 700)
    souris(v, QEvent.MouseMove, pos, Qt.NoButton)
    i, j = v.pixel_sous(pos)
    assert v.composer_loupe() is None
    enfoncer(w)
    tampon, attente = v.composer_loupe()
    assert not attente and tampon.shape == (COTE_LOUPE, COTE_LOUPE)
    np.testing.assert_array_equal(rvb(tampon), a[j - L:j + L + 1, i - L:i + L + 1])
    capture = v.grab().toImage().pixelColor(pos.x() + 20, pos.y() + 10)
    assert [capture.red(), capture.green(), capture.blue()] == a[j + 10, i + 20].tolist()
    assert (v.zoom(), v.centre()) == (zoom, centre)
    enfoncer(w, genre=QEvent.KeyRelease, repetee=True)    # répétition du clavier : la touche reste tenue
    assert v.loupe
    enfoncer(w, genre=QEvent.KeyRelease)
    assert not v.loupe and v.composer_loupe() is None


def test_e9_04_loupe_disparait_quand_la_fenetre_perd_le_clavier(fenetre, ecrire, qtbot):
    from PySide6.QtWidgets import QWidget

    w = fenetre(ecrire('a.png', couleurs(200, 300)))
    w.activateWindow()
    qtbot.waitUntil(w.isActiveWindow)
    enfoncer(w)
    assert w.vue.loupe
    autre = QWidget()
    qtbot.addWidget(autre)
    autre.show()
    autre.activateWindow()
    qtbot.waitUntil(lambda: not w.vue.loupe)


def test_e9_04_loupe_tournee_et_bord(fenetre, ecrire):
    a = fabrique.coordonnees(300, 400)
    w = fenetre(ecrire('g.png', a), taille=(900, 700))
    v = w.vue
    touche(w, Qt.Key_R)
    tourne = np.rot90(a, -1)
    (ox, oy), z = v.origine(), v.zoom()
    from PySide6.QtCore import QPoint

    pos = QPoint(ox + int(z * 3.5), oy + int(z * 5.5))
    souris(v, QEvent.MouseMove, pos, Qt.NoButton)
    enfoncer(w)
    obtenu = rvb(v.composer_loupe()[0])
    np.testing.assert_array_equal(obtenu[L - 5:, L - 3:], tourne[:L + 6, :L + 4])
    assert (obtenu[:L - 5] == v.fond).all()


def cliquer(v, pos):
    souris(v, QEvent.MouseButtonPress, pos)
    souris(v, QEvent.MouseButtonRelease, pos)


def test_e9_05_regle_en_pixels_du_fichier(fenetre, ecrire):
    w = fenetre(ecrire('a.tif', couleurs(900, 1200), resolution=(600, 600), resolutionunit='inch'))
    v = w.vue
    w.basculer_analyse()
    p = w.flottants.analyse
    assert not p.saisie.isVisible()
    p.b_regle.click()
    cliquer(v, pos_du_pixel(v, 200, 300))
    assert v.ajuste    # avec la règle, un clic pose un point
    cliquer(v, pos_du_pixel(v, 500, 700))
    a, b = v.points()
    attendu = np.hypot(b[0] - a[0], b[1] - a[1])
    assert attendu == pytest.approx(500, abs=2)
    assert textes.longueur(attendu) == f'{textes.decimal(attendu)} px'
    assert p.etalonne.text() == textes.NON_ETALONNE    # la résolution du fichier ne donne pas de mm
    assert v.etalonnage() is None
    for action in (lambda: v.tourner(DROITE), v.un_pour_un, lambda: v.zoomer(.3)):
        action()
        assert v.points() == [a, b]
        v.grab()
    glisser(v, pos_du_pixel(v, 500, 700), pos_du_pixel(v, 400, 600))    # glisser déplace, sans poser
    assert v.points() == [a, b]
    cliquer(v, v.rect().center())
    assert len(v.points()) == 1    # un troisième point commence un nouveau trait


def test_e9_05_trait_juste_a_tout_zoom_apres_rotation(fenetre, ecrire):
    w = fenetre(ecrire('a.png', couleurs(900, 1200)))
    v = w.vue
    v.tourner(DROITE)
    v.mesurer(True)
    v.zoomer(4 / v.zoom())
    X, Y = v.point_image(v.rect().center())
    from PySide6.QtCore import QPoint

    cliquer(v, v.rect().center())
    cliquer(v, v.rect().center() + QPoint(40, -120))    # à 400 % : 10 et 30 pixels à l'écran
    a, b = v.points()
    assert a == (int(X) + .5, int(Y) + .5)
    assert np.hypot(b[0] - a[0], b[1] - a[1]) == pytest.approx(np.hypot(10, 30))


def test_e9_05_etalonnage_propre_a_son_image(fenetre, ecrire, qtbot):
    premiere = ecrire('s/1.png', couleurs(300, 400))
    ecrire('s/2.png', couleurs(300, 400, graine=8))
    w = fenetre(premiere)
    v = w.vue
    w.basculer_analyse()
    p = w.flottants.analyse
    p.b_regle.click()
    assert not p.b_etalonner.isEnabled()
    v.un_pour_un()
    cliquer(v, pos_du_pixel(v, 100, 100))
    cliquer(v, pos_du_pixel(v, 300, 100))
    assert p.b_etalonner.isEnabled()
    p.longueur.setFocus()
    for cle, signe in ((Qt.Key_1, '1'), (Qt.Key_0, '0'), (Qt.Key_Comma, ','), (Qt.Key_5, '5')):
        QApplication.sendEvent(p.longueur, QKeyEvent(QEvent.KeyPress, cle, Qt.NoModifier, signe))
    assert p.longueur.text() == '10,5' and not v.ajuste    # la saisie garde ses touches
    QApplication.sendEvent(p.longueur, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, '\r'))
    assert v.etalonnage() == pytest.approx(10.5 / 200) and p.etalonne.text() == textes.ETALONNE
    assert textes.longueur(200, v.etalonnage()) == '10,50 mm (200 px)'
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert v.etalonnage() is None and v.points() == [] and not v.aides[0].regle
    v.mesurer(True)
    assert p.etalonne.text() == textes.NON_ETALONNE
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    v.mesurer(True)
    assert v.etalonnage() == pytest.approx(10.5 / 200) and len(v.points()) == 2
    touche(w, Qt.Key_Backspace)
    assert not v.aides[0].regle and v.points() == []


@pytest.fixture
def paire(fenetre, qtbot, ecrire):
    a = couleurs(120, 160)
    b = a.copy()
    b[40:60, 30:70] = np.clip(b[40:60, 30:70] + np.array([3, 0, 20]), 0, 255)
    w = fenetre(ecrire('p/a.png', a), taille=(900, 500))
    w.comparer(str(ecrire('p/b.png', b)))
    attendre(qtbot, w)
    return w, a, b


def test_e9_06_bascule_au_meme_endroit(paire):
    w, a, b = paire
    v = w.vue
    v.disposer(COTE)
    v.un_pour_un()
    touche(w, Qt.Key_X)
    assert v.mode == BASCULE and v.actif == 0 and v.volet(0) == v.volet(1) and v.montres() == (0,)
    premiere = image_a_l_ecran(v, 0)
    np.testing.assert_array_equal(premiere, a)
    origine = v.origine(0)
    touche(w, Qt.Key_X)
    assert v.actif == 1 and v.origine(1) == origine
    np.testing.assert_array_equal(image_a_l_ecran(v, 1), b)
    w.haut.b_cote.click()
    assert v.mode == COTE


def test_e9_06_difference_amplifiee_facteur_affiche(paire):
    w, a, b = paire
    v = w.vue
    v.disposer(RIDEAU)
    w.basculer_analyse()
    p = w.flottants.analyse
    assert p.comparaison.isVisible() and not p.amplification.isVisible()
    p.b_difference.click()
    assert v.mode == DIFFERENCE and p.amplification.isVisible() and p.v_facteur.text() == '× 8'
    assert textes.MENTION_DIFFERENCE.format(8) in w.etat.mentions.text() and w.flottants.puce.isVisible()
    for facteur in (8, 16):
        attendu = np.minimum(np.abs(a.astype(int) - b) * facteur, 255)
        k = v.actif
        (ox, oy), (lw, lh) = v.origine(k), v.dims(k)
        obtenu = rvb(v.composer()[k][oy:oy + lh, ox:ox + lw])
        assert np.abs(obtenu - attendu).max() <= 1
        assert (obtenu[0, 0] == 0).all() and obtenu[50, 50, 2] >= min(19 * facteur, 255)
        p.b_plus.click()
    assert p.v_facteur.text() == '× 32'
    p.b_difference.click()
    assert v.mode == RIDEAU and not v.modifie
    p.b_difference.click()
    w.flottants.b_retablir.click()
    assert v.mode == RIDEAU


def test_e9_06_tailles_differentes(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('t/a.png', couleurs(120, 160)))
    w.comparer(str(ecrire('t/b.png', couleurs(100, 160))))
    attendre(qtbot, w)
    v = w.vue
    v.superposer(DIFFERENCE)
    assert v.composer() == [None, None] and v.refus_difference().endswith('160 × 120 et 160 × 100')
    assert v.lire(v.rect().center()) is None
    v.grab()
    v.superposer(DIFFERENCE)
    v.superposer(BASCULE)
    v.composer()
    assert textes.TAILLES_DIFFERENTES in w.etat.mentions.text()


def test_e9_07_mentions_en_plein_ecran_et_valeurs_du_fichier(fenetre, ecrire):
    a = couleurs(100, 140)
    w = fenetre(ecrire('a.png', a))
    v = w.vue
    v.decorreler(True)
    v.composer()
    QApplication.processEvents()
    souris(v, QEvent.MouseMove, pos_du_pixel(v, 10, 20), Qt.NoButton)
    assert v.lire(pos_du_pixel(v, 10, 20))['valeurs'] == a[20, 10].tolist()
    assert not w.flottants.mention.isVisible()
    touche(w, Qt.Key_F)
    assert w.flottants.mention.isVisible() and w.flottants.mention.text() == textes.MENTION_DECORRELEES
    touche(w, Qt.Key_Escape)
    assert not w.flottants.mention.isVisible()


def test_e12_4_calcul_borne_par_la_fenetre(fenetre, ecrire, monkeypatch):
    tailles = []
    vrai = noyau.contraste_local
    monkeypatch.setattr(noyau, 'contraste_local', lambda codes, *a: tailles.append(codes.shape) or vrai(codes, *a))
    w = fenetre(ecrire('g.png', fabrique.coordonnees(2000, 3000)), taille=(700, 500))
    v = w.vue
    v.contraster(50)
    v.decorreler(True)
    for z in (None, .5, 2):
        if z:
            v.zoomer(z / v.zoom())
        v.composer()
    largeur, hauteur = v.taille()
    assert set(tailles) == {(hauteur + 65, largeur + 65, 4)}


def test_e12_4_fichier_lu_par_zones(fenetre, qtbot, tmp_path, monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)
    chemin = fabrique.pyramide(tmp_path / 'p.tif', fabrique.lisse(900, 1300))
    z, e = fenetre(chemin, budget=8_000_000), fenetre(chemin, budget=GRAND)
    pret(qtbot, z)
    pret(qtbot, e)
    assert isinstance(z.vue.image, zones.ImageZones)
    for w in (z, e):
        w.vue.un_pour_un()
        w.vue.contraster(60)
        w.vue.decorreler(True)
    pret(qtbot, z)
    z.vue.decorreler(True)    # remesurée une fois tout lu
    e.vue.decorreler(True)
    np.testing.assert_array_equal(z.vue.composer()[0], e.vue.composer()[0])
    for w in (z, e):
        souris(w.vue, QEvent.MouseMove, w.vue.rect().center(), Qt.NoButton)
        enfoncer(w)
    etat = z.vue.image.etat
    qtbot.waitUntil(lambda: not z.vue.composer_loupe()[1], timeout=5000)
    assert z.vue.image.etat == etat
    np.testing.assert_array_equal(z.vue.composer_loupe()[0], e.vue.composer_loupe()[0])


def test_e12_4_rti(fenetre, ptm):
    chemin, _ = ptm
    w = fenetre(chemin)
    v = w.vue
    w.basculer_analyse()
    v.contraster(50)
    avant = v.composer()[0].copy()
    v.eclairer(.5, .2)
    assert (v.composer()[0] != avant).any()
    v.decorreler(True)
    v.composer()
    assert w.flottants.analyse.isVisible() and w.flottants.lampe.isVisible()
    assert not w.flottants.analyse.geometry().intersects(w.flottants.lampe.geometry())


def test_e13_02_cadenas_sur_les_outils(paire):
    w, _, _ = paire
    v = w.vue
    v.decorreler(True)
    v.contraster(40)
    v.mesurer(True)
    assert v.aides[0].filtres == v.aides[1].filtres and v.aides[0].regle and v.aides[1].regle
    v.composer()
    assert v.aides[0].filtres.couleurs is v.aides[1].filtres.couleurs    # la même transformation des deux côtés
    touche(w, Qt.Key_Backspace)
    assert all(not a.regle and a.filtres.couleurs is None and a.filtres.local == 0 for a in v.aides)
    touche(w, Qt.Key_L, Qt.ShiftModifier)
    assert not v.lie
    v.isoler(2)
    v.contraster(30)
    assert v.aides[0].filtres.canal is None and v.aides[0].filtres.local == 0
    assert v.aides[1].filtres.canal == 2 and v.aides[1].filtres.local == 30
    v.activer(0)
    w.basculer_analyse()
    assert w.flottants.analyse.local.value() == 0
    v.activer(1)
    assert w.flottants.analyse.local.value() == 30


def test_copie_dit_que_les_outils_n_y_sont_pas(fenetre, ecrire):
    w = fenetre(ecrire('a.png', couleurs(60, 80)))
    w.copies.ouvrir()
    assert not hasattr(w.copies.dialogue, 'outils')
    w.copies.dialogue.reject()
    w.vue.contraster(50)
    w.copies.ouvrir()
    d = w.copies.dialogue
    assert d.outils.text() == textes.COPIE_OUTILS and d.choix() == ((1, 0, 0, 1), None)
    d.reject()


def test_l_seul_ne_lie_plus(paire):
    w, _, _ = paire
    touche(w, Qt.Key_L)
    assert w.vue.lie and w.vue.loupe
    assert w.haut.b_lier.toolTip() == 'Maj+L'
    assert ('Loupe 1:1', 'L maintenue') in textes.TOUCHES


# Pendant un mouvement, un niveau plus grossier ; à l'arrêt, le rendu exact (E9.7).
def rendu_exact(v):
    k = v.actif
    _, _, s0, s1 = v.volet(k)
    largeur, hauteur, a = s1 - s0, v.taille()[1] + 1, v.aides[k]
    if v.mode == DIFFERENCE:
        cotes = [(v.montree(c), v.affine(c), v.aides[c].reglages, v.aides[c].filtres) for c in (k, 1 - k)]
        return rendu.differer(cotes, v.ecran, largeur, hauteur, v.fond, v.facteur)
    return rendu.rendre(v.montree(k), v.ecran, v.affine(k), largeur, hauteur, v.fond, a.reglages, a.ecretage,
                        a.filtres)


def bouger_puis_attendre(v, qtbot, approche):
    """Après un déplacement : dessin approché ou non, puis, à l'arrêt, identique au rendu exact."""
    v.composer()
    v.affiner()
    v.composer()
    v.deplacer(-6, -4)
    tampon = v.composer()[v.actif].copy()
    images = [v.montree(c) for c in v.cotes()] if approche is None else [v.images[v.actif]]
    if approche is not None:
        assert images[0].approche == approche and v._repos.isActive() == approche and not v._exact
    exact = rendu_exact(v)
    if not approche:
        np.testing.assert_array_equal(tampon, exact)
        return
    assert (tampon != exact).any()
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)
    np.testing.assert_array_equal(v.composer()[v.actif], exact)
    assert not v._repos.isActive()


def activer(v, outil):
    if outil == 'local':
        v.contraster(60)
    elif outil == 'decorrelees':
        v.decorreler(True)


@pytest.mark.parametrize('outil', ['local', 'decorrelees', None])
@pytest.mark.parametrize('zoom', [.51, 1, 2])
def test_e9_07_approche_en_mouvement_exact_a_l_arret(fenetre, ecrire, qtbot, outil, zoom):
    w = fenetre(ecrire('a.png', couleurs(1400, 1800, maxi=120)), taille=(1000, 700))
    v = w.vue
    v.zoomer(zoom / v.zoom())
    activer(v, outil)
    QApplication.processEvents()    # la pastille et les mentions peuvent élargir la fenêtre
    bouger_puis_attendre(v, qtbot, outil is not None and zoom < 1)


@pytest.mark.parametrize('zoom', [.51, 1])
def test_e9_07_difference_approchee_en_mouvement(fenetre, ecrire, qtbot, zoom):
    for nom, graine in (('a', 3), ('b', 9)):
        ecrire(f'{nom}.png', couleurs(1400, 1800, graine=graine, maxi=120))
    w = fenetre(ecrire('a.png', couleurs(1400, 1800, maxi=120)), taille=(1000, 700))
    v = w.vue
    w.comparer(ecrire('b.png', couleurs(1400, 1800, graine=9, maxi=120)))
    v.superposer(DIFFERENCE)
    v.zoomer(zoom / v.zoom())
    QApplication.processEvents()
    v.composer()
    v.affiner()
    v.composer()
    v.deplacer(-3, -2)
    tampon = v.composer()[v.actif].copy()
    assert v._repos.isActive() == (zoom < 1)
    if zoom < 1:
        assert (tampon != rendu_exact(v)).any()
        qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)
        tampon = v.composer()[v.actif]
    np.testing.assert_array_equal(tampon, rendu_exact(v))


def test_e9_07_statistiques_sur_le_rendu_exact_seulement(fenetre, ecrire):
    w = fenetre(ecrire('a.png', couleurs(1400, 1800, maxi=120)), taille=(1000, 700))
    v = w.vue
    v.zoomer(.51 / v.zoom())
    v.composer()
    v.decorreler(True)    # premier dessin après un réglage : la mesure le rend exact
    v.composer()
    mesure = v.aides[0].filtres.couleurs
    assert mesure.figee and not v.images[0].approche and not v._repos.isActive()
    matrice = mesure.matrice.copy()
    v.deplacer(-6, 0)
    v.composer()
    assert v.images[0].approche
    np.testing.assert_array_equal(mesure.matrice, matrice)


def test_e9_07_fichier_lu_par_zones(fenetre, qtbot, tmp_path, monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)
    w = fenetre(fabrique.pyramide(tmp_path / 'p.tif', fabrique.lisse(1800, 2600)), taille=(1000, 700),
                budget=8_000_000)
    pret(qtbot, w)
    v = w.vue
    assert isinstance(v.image, zones.ImageZones)
    v.zoomer(.51 / v.zoom())
    v.contraster(60)
    v.composer()
    v.affiner()
    attendre_zones = lambda: not v.image.etat[0]    # noqa: E731
    qtbot.waitUntil(lambda: (v.actualiser(), v.composer(), attendre_zones())[2], timeout=5000)
    v.deplacer(-6, -4)
    v.composer()
    assert v.image.approche and v._repos.isActive()
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None and attendre_zones(), timeout=5000)
    v.affiner()
    tampon = v.composer()[0].copy()
    assert not v.image.approche
    np.testing.assert_array_equal(tampon, rendu_exact(v))


def test_e9_07_rti_avec_outil(fenetre, qtbot, tmp_path):
    f = fabrique_rti
    h, large = 1400, 1600
    f.ecrire_ptm(tmp_path / 'g.ptm', f.aleatoire(6, h, large), np.moveaxis(f.aleatoire(3, h, large, 2), 0, -1))
    w = fenetre(tmp_path / 'g.ptm', taille=(1000, 700))
    v = w.vue
    v.zoomer(.51 / v.zoom())
    v.contraster(60)
    v.composer()
    assert v._repos.isActive()
    qtbot.waitUntil(lambda: v._exact and v._tampon is not None, timeout=3000)
    np.testing.assert_array_equal(v.composer()[0], rendu_exact(v))


@pytest.mark.parametrize('cote', (0, 1))
def test_e9_06_difference_avec_contraste_local_d_un_seul_cote(paire, cote):
    """La fenêtre filtrée est une vue avec marge, l'autre non : chacune se lit à son pas."""
    w, a, b = paire
    v = w.vue
    v.lier(False)
    v.activer(cote)
    v.contraster(30)
    v.superposer(BASCULE)
    v.un_pour_un()
    vues = []
    for k in (0, 1):
        v.activer(k)
        vues.append(image_a_l_ecran(v, k).astype(int))
    v.superposer(DIFFERENCE)
    v.facteur = 1
    assert np.abs(image_a_l_ecran(v, v.actif) - abs(vues[0] - vues[1])).max() <= 1
