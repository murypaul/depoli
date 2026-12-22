"""Comparer deux images : côte à côte, rideau, dépôt."""
import os

import fabrique
import numpy as np
import pytest
from conftest import attendre, pret
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QContextMenuEvent, QDragEnterEvent, QDropEvent, QIcon
from PySide6.QtWidgets import QApplication

from depoli import rendu, textes
from depoli.interface import menus
from depoli.interface.vue import COTE, RIDEAU
from depoli.orientation import DROIT, DROITE, composer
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
                                       ('Même image', None), ('Choisir un fichier…', None)]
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


def test_meme_image(fenetre, qtbot, ecrire):
    a = fabrique.hasard(60, 80)
    w = fenetre(ecrire('m/seule.png', a))
    next(x for x in menus.menu_choix(w).actions() if x.text() == textes.MEME_IMAGE).trigger()
    attendre(qtbot, w)
    v = w.vue
    assert noms(w) == ['seule.png', 'seule.png'] and v.mode == COTE and None not in v.images
    w.haut.b_lier.click()    # chaque côté a ses réglages
    v.activer(1)
    w.basculer_negatif()
    assert [x.reglages.negatif for x in v.aides] == [False, True]
    v.un_pour_un()
    gauche, droite = v.composer()
    assert gauche is not None and not np.array_equal(gauche, droite[:, :gauche.shape[1]])
    v.activer(0)    # en comparaison aussi : celle de l'autre côté
    assert textes.MEME_IMAGE in [x.text() for x in menus.menu_choix(w).actions()]


def test_rideau_horizontal(fenetre, qtbot, ecrire):
    a, b = fabrique.hasard(700, 900), fabrique.hasard(700, 900, graine=3)
    w = fenetre(ecrire('c/a.png', a), taille=(901, 640))
    w.comparer(str(ecrire('c/b.png', b)))
    attendre(qtbot, w)
    v, r = w.vue, w.flottants.rideau
    assert not w.haut.b_coucher.isVisible()
    w.haut.b_rideau.click()
    w.haut.b_coucher.click()
    assert v.couche and w.haut.b_coucher.isChecked() and r.isVisible() and r.width() == v.width()
    v.un_pour_un()
    L, H = v.taille()
    assert [v.bande(k) for k in (0, 1)] == [(0, v.coupe()), (v.coupe(), H + 1)]    # une fois par pixel
    # à la souris : la ligne suit ; en haut la première image, en bas la seconde, chacune à sa place
    souris(r, QEvent.MouseButtonPress, QPoint(300, 11))
    souris(r, QEvent.MouseMove, r.mapFrom(v, QPoint(300, 200)))
    assert v.coupe() == 200 and abs(r.geometry().center().y() - 200) <= 1
    e0, e1 = w.flottants.etiquettes
    assert e0.y() < 200 < e1.y() and not e0.geometry().intersects(w.flottants.puce.geometry())
    v.composer()
    haut, bas = (np.stack([(t >> d & 255).astype(np.uint8) for d in (16, 8, 0)], -1) for t in v.composer())
    (ox, oy), bord = v.origine(0), 40
    vue = np.concatenate([haut, bas])[:H, bord:L - bord]
    x, y0 = bord - ox, -oy
    assert oy <= 0 and np.array_equal(vue[:200], a[y0:y0 + 200, x:x + L - 2 * bord])
    fin = min(H, 700 - y0)
    assert np.array_equal(vue[200:fin], b[y0 + 200:y0 + fin, x:x + L - 2 * bord])
    # pointeur : le côté, le pixel et la valeur lue
    for y, k, image in ((150, 0, a), (250, 1, b)):
        lu = v.lire(QPointF(400.5, y + .5))
        assert v.cote_sous(QPointF(400.5, y + .5)) == k
        assert lu['valeurs'][:3] == image[y - oy, 400 - ox].tolist()
        assert lu['couleur'] == int.from_bytes(bytes(image[y - oy, 400 - ox].tolist()), 'big')
    # au clavier : haut et bas
    w.activateWindow()
    r.setFocus(Qt.TabFocusReason)
    qtbot.waitUntil(r.hasFocus)
    avant = v.coupure
    touche(r, Qt.Key_Down)
    assert v.coupure > avant
    w.haut.b_coucher.click()    # retour au rideau vertical
    assert not v.couche and v.mode == RIDEAU and r.height() == v.height()
    w.haut.b_coucher.click()
    w.haut.b_cote.click()    # sans effet côte à côte
    assert not v.couche and v.bande(0) == v.bande(1) == (0, H + 1) and not w.haut.b_coucher.isVisible()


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


# E13.2 : cadenas « Lier les réglages »


def _rendu_direct(v, k):
    """La vue du côté k, recalculée d'après ses seules aides."""
    a, (_, _, s0, s1) = v.aides[k], v.volet(k)
    return rendu.rendre(v.images[k], v.ecran, v.affine(k), s1 - s0, v.taille()[1] + 1, v.fond, a.reglages, a.ecretage)


@pytest.fixture
def liees(fenetre, qtbot, ecrire):
    """Deux images de même taille, non carrées, en comparaison."""
    w = fenetre(ecrire('l/a.png', fabrique.coordonnees(900, 1200)), taille=(1401, 700))
    w.comparer(str(ecrire('l/b.png', fabrique.coordonnees(900, 1200))))
    attendre(qtbot, w)
    return w


def test_e13_02_cadenas_visible_et_ferme_en_comparaison(fenetre, qtbot, serie):
    w = fenetre(serie / '1.png')
    b = w.haut.b_lier
    assert not b.isVisible() and b.text() == 'Lier les réglages'
    touche(w, Qt.Key_L, Qt.ShiftModifier)    # sans comparaison : rien
    assert w.vue.lie
    w.comparer(str(serie / '2.png'))
    attendre(qtbot, w)
    assert b.isVisible() and b.isChecked() and w.vue.lie
    ferme = b.icon().pixmap(19, 19, QIcon.Normal, QIcon.On).toImage()
    assert ferme != b.icon().pixmap(19, 19, QIcon.Normal, QIcon.Off).toImage()
    b.click()
    assert not w.vue.lie and not b.isChecked()
    touche(w, Qt.Key_L, Qt.ShiftModifier)
    assert w.vue.lie and b.isChecked()
    touche(w, Qt.Key_L, Qt.ShiftModifier)
    touche(w, Qt.Key_C)    # fermer, puis comparer de nouveau : cadenas fermé
    w.comparer(str(serie / '3.png'))
    attendre(qtbot, w)
    assert w.vue.lie and b.isChecked()
    assert ('Comparaison : lier les réglages', 'Maj+L') in textes.TOUCHES


def test_e13_02_ferme_tout_va_aux_deux(liees):
    w, v = liees, liees.vue
    for cle in (Qt.Key_R, Qt.Key_H, Qt.Key_N, Qt.Key_M, Qt.Key_G):
        touche(w, cle)
    w.bas.exposition.setValue(8)
    w.bas.contraste.setValue(25)
    w.compter('colonnes', 1)
    w.ecreter()
    assert v.aides[0] == v.aides[1]
    a = v.aides[0]
    assert (a.pose != DROIT and a.reglages == rendu.Reglages(.8, 25, True, True) and a.grille and a.ecretage
            and a.colonnes == 7)


def test_e13_02_ouvert_le_cote_actif_seul(liees, qtbot):
    w, v = liees, liees.vue
    w.haut.b_lier.click()
    for cle in (Qt.Key_V, Qt.Key_N, Qt.Key_G):
        touche(w, cle)
    w.bas.exposition.setValue(8)
    w.ecreter()
    neutre = v.aides[0]
    assert (neutre.pose, neutre.reglages, neutre.grille, neutre.ecretage) == (DROIT, rendu.NEUTRE, False, False)
    assert v.aides[1].reglages == rendu.Reglages(.8, 0, True, False) and v.aides[1].grille
    pret(qtbot, w)
    qtbot.waitUntil(lambda: v.images[1].marques is not None)
    v.actualiser()
    for k in (0, 1):
        assert np.array_equal(v.composer()[k], _rendu_direct(v, k))
    # les commandes montrent les valeurs du côté actif
    etat = lambda: (w.bas.exposition.value(), w.bas.b_negatif.isChecked(), w.bas.b_miroir_v.isChecked(),   # noqa: E731
                    w.bas.b_grille.isChecked(), w.flottants.pas.isVisibleTo(v), w.infos.ecretees.isChecked())
    assert etat() == (8, True, True, True, True, True)
    v.activer(0)
    assert etat() == (0, False, False, False, False, False)
    v.activer(1)
    assert etat() == (8, True, True, True, True, True)


def test_e13_02_refermer_ne_change_rien_puis_le_reglage_va_aux_deux(liees):
    w, v = liees, liees.vue
    w.haut.b_lier.click()
    touche(w, Qt.Key_R)
    w.bas.exposition.setValue(8)
    touche(w, Qt.Key_N)
    avant, images = list(v.aides), [t.copy() for t in v.composer()]
    w.haut.b_lier.click()
    assert v.aides == avant and all(np.array_equal(a, b) for a, b in zip(v.composer(), images, strict=True))
    touche(w, Qt.Key_R)    # un quart de tour de plus de chaque côté
    assert [a.pose for a in v.aides] == [DROITE, composer(DROITE, DROITE)]
    w.bas.exposition.setValue(-5)    # une valeur : la même ; les autres restent propres à chacun
    assert [a.reglages.exposition for a in v.aides] == [-.5, -.5]
    assert [a.reglages.negatif for a in v.aides] == [False, True]
    touche(w, Qt.Key_N)    # bascule : d'après le côté actif, la même des deux côtés
    assert [a.reglages.negatif for a in v.aides] == [False, False]
    # curseur déjà à zéro du côté actif : le double-clic remet aussi l'autre
    w.haut.b_lier.click()
    v.activer(0)
    w.bas.exposition.setValue(0)
    w.haut.b_lier.click()
    souris(w.bas.exposition, QEvent.MouseButtonDblClick, QPoint(50, 10))
    assert [a.reglages.exposition for a in v.aides] == [0, 0]


@pytest.mark.parametrize('mode', [COTE, RIDEAU])
def test_e13_02_position_commune_et_un_pour_un_apres_rotation_d_un_seul(liees, mode):
    w, v = liees, liees.vue
    w.disposer(mode)
    w.haut.b_lier.click()
    v.un_pour_un()
    centres = [v.centre(0), v.centre(1)]
    touche(w, Qt.Key_R)    # le côté droit seul : l'autre ne bouge pas, l'écran garde sa position
    assert v.centre(0) == centres[0] and v.zoom(0) == v.zoom(1) == 1
    w.flottants.rideau.hide()
    for e in (w.flottants.puce, *w.flottants.etiquettes, w.flottants.lampe):
        e.hide()

    def decalages():
        return [np.subtract(v.centre(k), np.divide(v.dims(k), 2)) for k in (0, 1)]

    for geste in ((0, 0), (37, -22), (-80, 51)):
        v.deplacer(*geste)    # dans le sens de l'écran, du même nombre de pixels
        a, b = decalages()
        assert a == pytest.approx(b)
        image = pixels(v.grab())
        for k in (0, 1):    # 1:1 exact : chaque pixel d'écran est un pixel du fichier
            gauche = (300, 800)[k] if mode == RIDEAU else v.volet(k)[2] + 250
            bloc = image[200:400, gauche:gauche + 250]
            i, j = coords(bloc)
            if k == 0:
                assert (np.diff(i, axis=1) == 1).all() and (np.diff(j, axis=0) == 1).all()
            else:    # tourné d'un quart à droite : x du fichier monte, y descend vers la droite
                assert (np.diff(j, axis=1) == -1).all() and (np.diff(i, axis=0) == 1).all()
    centres = decalages()
    v.activer(0)
    v.activer(1)
    assert [list(c) for c in decalages()] == [pytest.approx(list(c)) for c in centres]
    # clic au 1:1 sur le côté tourné : le point visé vient au centre, l'autre côté suit à l'écran
    x, L = v.volet(1)[:2]
    pos = QPointF(x + L * .5 + 40, v.taille()[1] * .5 + 30) if mode == COTE else QPointF(v.coupe() + 40, 380)
    vise = v.pixel_sous(pos)
    v.un_pour_un(pos)
    au_centre = v.pixel_sous(QPointF(x + L // 2 + (1 if mode == RIDEAU else 0), v.taille()[1] // 2))
    if mode == COTE:
        assert max(abs(au_centre[0] - vise[0]), abs(au_centre[1] - vise[1])) <= 1
    a, b = decalages()
    assert a == pytest.approx(b)


def test_e13_02_retablir_et_bandeau(liees):
    w, v = liees, liees.vue
    w.haut.b_lier.click()
    touche(w, Qt.Key_N)    # côté droit
    v.activer(0)
    # le bandeau dit que l'affichage est modifié ; rien à rétablir du côté actif
    assert w.flottants.puce.isVisibleTo(v) and not w.flottants.b_retablir.isEnabled()
    touche(w, Qt.Key_H)
    assert w.flottants.b_retablir.isEnabled()
    touche(w, Qt.Key_Backspace)    # ouvert : le côté actif
    assert v.aides[0].pose == DROIT and v.aides[1].reglages.negatif and w.flottants.puce.isVisibleTo(v)
    touche(w, Qt.Key_H)
    w.haut.b_lier.click()
    w.flottants.b_retablir.click()    # fermé : les deux
    assert [(a.pose, a.reglages) for a in v.aides] == [(DROIT, rendu.NEUTRE)] * 2
    assert not v.modifie and not w.flottants.puce.isVisibleTo(v)


@pytest.mark.parametrize('garde', [0, 1])
def test_e13_02_fermer_la_comparaison_garde_les_reglages_de_l_image(liees, garde):
    w, v = liees, liees.vue
    w.haut.b_lier.click()
    for k, cle in ((0, Qt.Key_N), (1, Qt.Key_R)):
        v.activer(k)
        touche(w, cle)
    v.un_pour_un()
    v.deplacer(100, 60)
    v.activer(garde)
    aides = v.aides[garde]
    decalage = np.subtract(v.centre(garde), np.divide(v.dims(garde), 2))
    w.fermer_comparaison()
    assert not v.mode and v.aides[0] == aides and v.lie
    assert np.subtract(v.centre(), np.divide(v.dims(), 2)) == pytest.approx(decalage)


def test_e13_02_meme_image_positif_et_negatif(fenetre, qtbot, ecrire):
    a = ecrire('m/a.png', fabrique.hasard(300, 400))
    w = fenetre(a, taille=(901, 600))
    w.comparer(str(a))
    attendre(qtbot, w)
    v = w.vue
    assert v.images[0] is v.images[1]
    w.haut.b_lier.click()
    touche(w, Qt.Key_N)
    for mode in (COTE, RIDEAU):
        w.disposer(mode)
        v.un_pour_un()
        gauche, droite = v.composer()
        assert np.array_equal(gauche, _rendu_direct(v, 0)) and np.array_equal(droite, _rendu_direct(v, 1))
        assert not v.aides[0].reglages.negatif and v.aides[1].reglages.negatif


def test_e13_02_copie_les_reglages_du_cote_actif(liees):
    w, v = liees, liees.vue
    w.haut.b_lier.click()
    touche(w, Qt.Key_R)
    touche(w, Qt.Key_N)
    for k, attendu in ((0, (DROIT, rendu.NEUTRE)), (1, (DROITE, rendu.Reglages(negatif=True)))):
        v.activer(k)
        w.copies.ouvrir()
        d = w.copies.dialogue
        assert (d.pose, d.reglages) == attendu and d.image is v.images[k]
        d.reject()
