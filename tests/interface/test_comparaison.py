"""Comparer deux images : côte à côte, rideau, dépôt."""
import os
import time

import fabrique
import numpy as np
import pytest
from conftest import attendre
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QContextMenuEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from depoli import rendu, textes
from depoli.interface import menus
from depoli.interface.vue import COTE, RIDEAU
from depoli.orientation import DROITE
from outils import coords, glisser, molette, pixels, souris, touche


@pytest.fixture
def serie(ecrire):
    for n, v in (('1', 40), ('2', 80), ('3', 120), ('4', 160)):
        ecrire(f's/{n}.png', np.full((50, 60, 3), v, np.uint8))
    return ecrire('s/5.png', np.full((50, 60, 3), 200, np.uint8)).parent


@pytest.fixture
def deux(ecrire):
    """Deux images de tailles différentes, chaque pixel codant sa position ; B < 16 : largeurs < 256 x 16."""
    return (ecrire('d/a.png', fabrique.coordonnees(900, 1200)), ecrire('d/b.png', fabrique.coordonnees(1201, 1601)))


def noms(w):
    return [os.path.basename(c) if c else None for c in w.navigation.chemins]


def entrees(menu):
    return [(a.text(), a.data()) for a in menu.actions() if not a.isSeparator()]


def choisir(w, libelle):
    next(a for a in menus.menu_choix(w).actions() if a.text() == libelle).trigger()


def milieu(w, k):
    """Position (logique) au milieu de la vue du côté k."""
    (x, L, s0, s1), H = w.vue.volet(k), w.vue.taille()[1]
    return QPointF((s0 + s1) / 2 if w.vue.mode == RIDEAU else x + L / 2, H / 2)


def depot(w, chemins, x):
    donnees = QMimeData()
    donnees.setUrls([QUrl.fromLocalFile(str(c)) for c in chemins])
    pos = QPointF(x, 200)
    entree = QDragEnterEvent(pos.toPoint(), Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, entree)
    assert entree.isAccepted() and w.depot.isVisible()
    vues = [z.text() for z in w.depot.zones if z.isVisible()]
    QApplication.sendEvent(w, QDropEvent(pos, Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier))
    assert not w.depot.isVisible()
    return vues


def test_menu_suivante_precedente_fichier(fenetre, qtbot, serie, ecrire):
    w = fenetre(serie / '1.png')
    assert not w.haut.segment.isVisible() and not any(e.isVisible() for e in w.flottants.etiquettes)
    touche(w, Qt.Key_C)
    assert w.dernier_menu.isVisible() and not w.vue.mode and not w.haut.b_comparer.isChecked()
    w.dernier_menu.close()
    w.haut.b_comparer.click()
    assert entrees(w.dernier_menu) == [('Image suivante', '2.png'), ('Image précédente', '5.png'),
                                       ('Choisir un fichier…', None)]
    w.dernier_menu.close()
    choisir(w, textes.SUIVANTE)
    attendre(qtbot, w)
    assert noms(w) == ['1.png', '2.png'] and w.vue.actif == 1 and w.vue.mode == COTE
    assert w.haut.segment.isVisible() and w.haut.b_cote.isChecked() and w.haut.b_comparer.isChecked()
    touche(w, Qt.Key_C)    # C ferme : l'image active reste
    assert not w.vue.mode and noms(w) == ['2.png', None] and w.haut.nom.complet == '2.png'
    assert w.vue.image.chemin == str(serie / '2.png') and not w.haut.segment.isVisible()
    choisir(w, textes.PRECEDENTE)
    attendre(qtbot, w)
    assert noms(w) == ['2.png', '1.png']
    w.vue.activer(0)
    w.haut.b_comparer.click()
    assert not w.vue.mode and noms(w) == ['2.png', None]
    ailleurs = ecrire('t/x.png', np.full((50, 60, 3), 7, np.uint8))
    w.demander_fichier = lambda: str(ailleurs)
    choisir(w, textes.CHOISIR_FICHIER)
    attendre(qtbot, w)
    assert noms(w) == ['2.png', 'x.png'] and w.haut.position.text() == '1 / 1'
    touche(w, Qt.Key_Escape)
    assert not w.vue.mode and noms(w) == ['x.png', None]


def test_menu_du_clic_droit(fenetre, qtbot, serie):
    w = fenetre(serie / '1.png')
    assert (textes.COMPARER_AVEC, 'C') in entrees(menus.menu_image(w, QPoint(5, 5)))
    next(a for a in menus.menu_image(w, QPoint(5, 5)).actions() if a.text() == textes.COMPARER_AVEC).trigger()
    assert entrees(w.dernier_menu)[0] == ('Image suivante', '2.png')
    w.dernier_menu.close()
    choisir(w, textes.SUIVANTE)
    attendre(qtbot, w)
    # clic droit dans la vue gauche : elle devient active
    pos = milieu(w, 0).toPoint()
    QApplication.sendEvent(w.vue, QContextMenuEvent(QContextMenuEvent.Mouse, pos, w.vue.mapToGlobal(pos)))
    assert w.vue.actif == 0 and (textes.CHANGER_IMAGE, 'C') in entrees(w.dernier_menu)
    w.dernier_menu.close()


def test_les_fleches_defilent_le_cote_actif(fenetre, qtbot, serie, ecrire):
    for n in ('x', 'y', 'z'):
        ecrire(f't/{n}.png', np.full((30, 30, 3), ord(n), np.uint8))
    w = fenetre(serie / '1.png')
    w.comparer(str(serie / '2.png'))
    attendre(qtbot, w)

    def aller(cle, attendu, position):
        touche(w, cle)
        attendre(qtbot, w)
        assert noms(w) == attendu
        assert w.haut.nom.complet == attendu[w.vue.actif] and w.haut.position.text() == position
        for k in (0, 1):
            assert w.vue.images[k].chemin == w.navigation.chemins[k]
            assert w.flottants.etiquettes[k].complet == attendu[k]

    aller(Qt.Key_Left, ['1.png', '5.png'], '5 / 5')    # saute 1.png, à gauche
    aller(Qt.Key_Right, ['1.png', '2.png'], '2 / 5')
    aller(Qt.Key_Home, ['1.png', '2.png'], '2 / 5')    # la première est à gauche
    aller(Qt.Key_End, ['1.png', '5.png'], '5 / 5')
    souris(w.flottants.etiquettes[0].nom, QEvent.MouseButtonPress, QPoint(3, 3))
    souris(w.flottants.etiquettes[0].nom, QEvent.MouseButtonRelease, QPoint(3, 3))
    assert w.vue.actif == 0 and w.haut.nom.complet == '1.png' and w.haut.position.text() == '1 / 5'
    assert w.flottants.etiquettes[0].property('actif') and not w.flottants.etiquettes[1].property('actif')
    aller(Qt.Key_Left, ['4.png', '5.png'], '4 / 5')
    # chaque côté dans son dossier ; « Changer… » agit sur sa vue
    w.demander_fichier = lambda: str(serie.parent / 't' / 'y.png')
    w.flottants.etiquettes[1].changer.click()
    assert w.vue.actif == 1 and entrees(w.dernier_menu)[0] == ('Image suivante', '1.png')
    next(a for a in w.dernier_menu.actions() if a.text() == textes.CHOISIR_FICHIER).trigger()
    w.dernier_menu.close()
    attendre(qtbot, w)
    aller(Qt.Key_Right, ['4.png', 'z.png'], '3 / 3')
    w.vue.activer(0)
    attendre(qtbot, w)
    aller(Qt.Key_Right, ['5.png', 'z.png'], '5 / 5')
    assert f'{w.vue.images[0].largeur}' in w.etat.dimensions.text()
    w.basculer_infos()
    assert dict(w.infos.lignes)[textes.FICHIER] == '5.png'
    w.vue.activer(1)
    assert dict(w.infos.lignes)[textes.FICHIER] == 'z.png' and w.etat.dimensions.text().startswith('30 × 30')


def test_reglages_zoom_position_communs(fenetre, qtbot, ecrire):
    a = ecrire('r/a.png', fabrique.hasard(400, 600, graine=1))
    b = ecrire('r/b.png', fabrique.hasard(400, 600, graine=2))
    w = fenetre(a, taille=(901, 600))
    w.comparer(str(b))
    attendre(qtbot, w)
    v = w.vue
    touche(w, Qt.Key_Plus)
    touche(w, Qt.Key_Plus)
    glisser(v, milieu(w, 0).toPoint(), milieu(w, 0).toPoint() + QPoint(40, 25))
    assert v.actif == 0 and v.zoom(0) == v.zoom(1) and v.centre(0) == v.centre(1)
    avant, pos = v.zoom(), milieu(w, 1).toPoint() + QPoint(60, 40)
    vise = v.point_image(pos)
    molette(v, pos, 2)
    assert v.zoom(0) == v.zoom(1) > avant and v.actif == 0    # la molette ne change pas de côté
    assert v.point_image(pos) == pytest.approx(vise, abs=1.01 / avant)    # le point reste sous le pointeur
    w.vue.tourner(DROITE)
    w.bas.exposition.setValue(10)
    touche(w, Qt.Key_N)
    for k in (0, 1):
        attendu = rendu.rendre(v.images[k], v.ecran, v.affine(k), v.volet(k)[3] - v.volet(k)[2], v.taille()[1] + 1,
                               v.fond, v.reglages)
        assert v.reglages.negatif and np.array_equal(v.composer()[k], attendu)
    zoom, centre = v.zoom(), v.centre()
    touche(w, Qt.Key_Left)    # changer l'image d'un côté ne perd ni le zoom ni les réglages
    attendre(qtbot, w)
    assert (v.zoom(), v.centre()) == (zoom, centre) and v.reglages.negatif


def test_rideau(fenetre, qtbot, ecrire):
    rouge = ecrire('c/r.png', np.full((2000, 3000, 3), (200, 0, 0), np.uint8))
    vert = ecrire('c/v.png', np.full((2000, 3000, 3), (0, 200, 0), np.uint8))
    w = fenetre(rouge)
    w.comparer(str(vert))
    attendre(qtbot, w)
    v = w.vue
    w.haut.b_rideau.click()
    assert (v.mode == RIDEAU and w.flottants.rideau.isVisible()
            and w.haut.b_rideau.isChecked() and not w.haut.b_cote.isChecked())
    v.un_pour_un()
    L = v.taille()[0]
    assert [v.volet(k)[2:] for k in (0, 1)] == [(0, v.coupe()), (v.coupe(), L + 1)]    # une fois par pixel
    assert sum(t.shape[1] for t in v.composer()) == L + 1
    w.flottants.rideau.hide()
    a = pixels(v.grab())
    y = a.shape[0] // 3
    assert a[y, v.coupe() - 1].tolist() == [200, 0, 0] and a[y, v.coupe()].tolist() == [0, 200, 0]
    w.flottants.rideau.show()
    # à la souris
    r = w.flottants.rideau
    souris(r, QEvent.MouseButtonPress, QPoint(11, 100))
    souris(r, QEvent.MouseMove, r.mapFrom(v, QPoint(200, 100)))
    assert v.coupe() == 200 and abs(r.geometry().center().x() - 200) <= 1
    # au clavier, quand elle a le focus ; sinon les flèches changent d'image
    w.activateWindow()
    r.setFocus(Qt.TabFocusReason)
    qtbot.waitUntil(r.hasFocus)
    avant, chemins = v.coupure, list(w.navigation.chemins)
    touche(r, Qt.Key_Right)
    assert v.coupure > avant and w.navigation.chemins == chemins
    touche(r, Qt.Key_Left)
    assert v.coupure == pytest.approx(avant)
    for _ in range(80):
        touche(r, Qt.Key_Left)
    assert 0 < v.coupe() < 30
    w.haut.b_cote.click()
    assert v.mode == COTE and not w.flottants.rideau.isVisible()
    assert a[y, L // 2 - 3].tolist() == [200, 0, 0]


def test_position_relative_et_un_pour_un(fenetre, qtbot, deux):
    w = fenetre(deux[0], taille=(903, 602))
    w.comparer(str(deux[1]))
    attendre(qtbot, w)
    v = w.vue
    assert v.zoom(0) == v.zoom_ajuste(0) != v.zoom(1) == v.zoom_ajuste(1)    # chacune s'ajuste à sa vue
    for cote, part in ((0, (.3, .4)), (1, (.7, .55))):
        v.tout()
        x, L = v.volet(cote)[:2]
        pos = QPointF(x + L * part[0], v.taille()[1] * part[1])
        visee = v.pixel_sous(pos)
        assert visee is not None
        souris(v, QEvent.MouseButtonPress, pos)
        souris(v, QEvent.MouseButtonRelease, pos)
        assert v.actif == cote and v.zoom(0) == v.zoom(1) == 1
        for k in (0, 1):
            w_, h_ = v.dims(k)
            cx, cy = v.centre(k)
            assert (cx / w_, cy / h_) == pytest.approx(((visee[0] + .5) / v.dims(cote)[0],
                                                       (visee[1] + .5) / v.dims(cote)[1]))
        # le point visé est au centre de sa vue
        x, L = v.volet(cote)[:2]
        au_centre = v.pixel_sous(QPointF(x + L // 2, v.taille()[1] // 2))
        assert max(abs(au_centre[0] - visee[0]), abs(au_centre[1] - visee[1])) <= 1, (au_centre, visee)
        # changer de côté ne déplace rien
        centres = [v.centre(0), v.centre(1)]
        v.activer(1 - cote)
        v.activer(cote)
        assert [v.centre(0), v.centre(1)] == [pytest.approx(c) for c in centres]


def test_valeur_de_la_vue_survolee(fenetre, qtbot, deux):
    w = fenetre(deux[0], taille=(903, 602))
    w.comparer(str(deux[1]))
    attendre(qtbot, w)
    v = w.vue
    v.un_pour_un()
    v.grab()
    a = pixels(v.grab())
    for k in (0, 1):
        pos = milieu(w, k) + QPointF(17, -23)
        souris(v, QEvent.MouseMove, pos, Qt.NoButton)
        i, j = coords(a[int(pos.y()), int(pos.x())])
        assert w.etat.pixel.text().startswith(f'x {i}, y {j} :'), (k, w.etat.pixel.text())
    assert v.actif == 1    # le survol ne change pas de côté


def test_grille_et_ecretage_sur_les_deux(fenetre, qtbot, ecrire):
    a = np.full((300, 400, 3), 100, np.uint8)
    a[10, 10] = 255
    gauche, droite = ecrire('e/a.png', a), ecrire('e/b.png', a.copy())
    w = fenetre(gauche, taille=(901, 601))
    w.comparer(str(droite))
    attendre(qtbot, w)
    v = w.vue
    w.ecreter()
    qtbot.waitUntil(lambda: all(i.marques is not None for i in v.images) and not w.navigation.analyse.occupe())
    qtbot.waitUntil(lambda: w.etat.legende.complet == textes.LEGENDE_ECRETEES)
    image = pixels(v.grab())
    rouge = np.argwhere((image == (255, 64, 51)).all(axis=2))
    assert (rouge[:, 1] < v.coupe()).any() and (rouge[:, 1] > v.coupe()).any()
    touche(w, Qt.Key_G)
    with_grille = pixels(v.grab())
    for k in (0, 1):
        xs, ys = v.lignes_grille(k)
        assert v.volet(k)[2] <= xs[0] and xs[-1] < v.volet(k)[3]
        assert with_grille[ys[0] + 3, xs[1]].tolist() != image[ys[0] + 3, xs[1]].tolist()
    assert not any(w.flottants.pas.geometry().intersects(e.geometry()) for e in w.flottants.etiquettes)


def test_fichier_illisible_d_un_cote(fenetre, qtbot, serie):
    (serie / '2b.png').write_bytes(b'rien')
    w = fenetre(serie / '2.png')
    w.comparer(str(serie / '2b.png'))
    attendre(qtbot, w)
    v = w.vue
    assert v.images[1] is None and v.messages[1].startswith('2b.png\n') and v.images[0] is not None
    # l'autre côté reste utilisable, et le côté défectueux aussi par les flèches
    molette(v, milieu(w, 0).toPoint(), 30)
    assert v.zoom(0) > 1
    touche(w, Qt.Key_Plus)
    glisser(v, milieu(w, 0).toPoint(), milieu(w, 0).toPoint() + QPoint(9, 9))
    touche(w, Qt.Key_1)
    v.tout()
    v.un_pour_un(milieu(w, 1))    # sans image : sans effet
    assert v.ajuste
    souris(v, QEvent.MouseMove, milieu(w, 0), Qt.NoButton)
    assert w.etat.pixel.text().endswith('R 80 V 80 B 80')
    souris(v, QEvent.MouseMove, milieu(w, 1), Qt.NoButton)
    assert w.etat.pixel.text() == ''
    v.activer(1)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert noms(w) == ['2.png', '3.png'] and v.images[1] is not None and v.messages[1] == ''


def test_budget_les_deux_affichees_restent(fenetre, qtbot, serie):
    w = fenetre(serie / '1.png', budget=10)
    w.comparer(str(serie / '3.png'))
    attendre(qtbot, w)
    for _ in range(3):
        touche(w, Qt.Key_Right)
        attendre(qtbot, w)
        assert all(w.navigation.chargeur.en_memoire(c) for c in w.navigation.chemins)
        assert w.navigation.chargeur.octets() == sum(i.octets for i in w.vue.images)
    w = fenetre(serie / '1.png')
    w.comparer(str(serie / '3.png'))
    attendre(qtbot, w)
    assert all(w.navigation.chargeur.en_memoire(str(serie / f'{n}.png')) for n in (1, 2, 3, 4))


def test_depot(fenetre, qtbot, serie):
    a, b, c, d = (serie / f'{n}.png' for n in (1, 2, 3, 4))
    w = fenetre(taille=(801, 601))
    assert depot(w, [a], 600) == ['Ouvrir']
    attendre(qtbot, w)
    assert noms(w) == ['1.png', None] and not w.vue.mode
    assert depot(w, [b], 100) == ['Ouvrir', 'Comparer']
    attendre(qtbot, w)
    assert noms(w) == ['2.png', None] and not w.vue.mode
    assert depot(w, [c], 600) == ['Ouvrir', 'Comparer']
    attendre(qtbot, w)
    assert noms(w) == ['2.png', '3.png'] and w.vue.actif == 1
    assert depot(w, [d], 100) == ['Remplacer 2.png', 'Remplacer 3.png']
    attendre(qtbot, w)
    assert noms(w) == ['4.png', '3.png'] and w.vue.actif == 0
    w.disposer(RIDEAU)
    assert depot(w, [a, b], 100) == ['Comparer les deux images']
    attendre(qtbot, w)
    assert noms(w) == ['1.png', '2.png'] and w.vue.mode == RIDEAU
    assert depot(w, [c, d, a], 600) == ['Ouvrir']    # plus de deux : le premier
    attendre(qtbot, w)
    assert noms(w) == ['3.png', None] and not w.vue.mode
    w = fenetre()
    assert depot(w, [a, b], 600) == ['Comparer les deux images']
    attendre(qtbot, w)
    assert noms(w) == ['1.png', '2.png'] and w.vue.mode == COTE


@pytest.mark.parametrize('mode', [COTE, RIDEAU])
def test_duree_en_comparaison(fenetre, qtbot, ecrire, mode):
    w = fenetre(ecrire('n/a.tif', fabrique.hasard(2000, 3000, 3, np.uint16), compression=None),
                taille=(1920, 1080))
    w.comparer(str(ecrire('n/b.tif', fabrique.hasard(2400, 3200, 3, np.uint16, graine=3), compression=None)))
    attendre(qtbot, w)
    w.disposer(mode)
    v = w.vue
    for z in (1, .51, .27):
        v.zoomer(z / v.zoom())
        sens, durees = 1, []
        for _ in range(15):
            sens = -sens
            debut = time.perf_counter()
            v.deplacer(7 * sens, 5 * sens)
            v.repaint()
            durees.append((time.perf_counter() - debut) * 1000)
        ms = sorted(durees)[7]
        print(f'comparaison {mode}, zoom {z} : {ms:.1f} ms')
        assert ms < 16, (mode, z)


def test_menu_le_nom_ne_recouvre_pas_le_libelle(fenetre, ecrire):
    long = 'releve_complet_face_avant_2024_4_5'
    ecrire(f'm/{long}-b.png', np.zeros((5, 5, 3), np.uint8))
    w = fenetre(ecrire(f'm/{long}-a.png', np.zeros((5, 5, 3), np.uint8)))
    menu = menus.menu_choix(w)
    menu.ensurePolished()
    mesure = menu.fontMetrics()
    for a in menu.actions():
        if a.data():
            assert menu.actionGeometry(a).width() >= mesure.horizontalAdvance(a.text() + a.data()) + 30
