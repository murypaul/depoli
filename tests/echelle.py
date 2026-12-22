"""Le 1:1 à un facteur d'échelle donné (QT_SCALE_FACTOR). Usage : python echelle.py a.tif b.tif

La preuve ne s'appuie pas sur la géométrie du code : chaque pixel de l'image code sa position, et la
capture de la fenêtre doit avancer d'exactement un pixel du fichier par pixel physique."""
import math
import sys

import numpy as np
from PySide6.QtCore import QEventLoop, QPoint, QPointF, QRectF
from PySide6.QtWidgets import QApplication

from depoli import textes
from depoli.interface.fenetre import Fenetre
from depoli.interface.vue import COTE, RIDEAU
from depoli.orientation import DROITE, MIROIR_H
from outils import coords, pixels


def attendre(w):
    while w.navigation.chargeur.occupe() or w.vue.image is None:
        assert w.vue.message in ('', textes.LECTURE), w.vue.message
        QApplication.processEvents(QEventLoop.AllEvents, 20)


def verifier(w, d):
    v = w.vue
    w.flottants.puce.hide()    # la pastille couvrirait des pixels
    w.grab()    # fixe la grille physique
    capture = pixels(w.grab())
    coin = QRectF(QPointF(v.mapTo(w, QPoint(0, 0))) * d, v.size() * d)
    x0, y0 = math.ceil(coin.left()) + 1, math.ceil(coin.top()) + 1
    x1, y1 = math.floor(coin.right()) - 1, math.floor(coin.bottom()) - 1
    zone = capture[y0:y1, x0:x1]
    fond = (zone == 119).all(axis=2)    # aucune couleur de l'image d'essai n'est ce gris
    x, y = coords(zone)
    dans = ~fond
    assert dans.sum() > dans.size // 8
    ligne, colonne = np.nonzero(dans)
    a, b, c, e = v.pose    # écran = pose x image
    i, j = x[ligne, colonne], y[ligne, colonne]
    ox, oy = a * i + b * j - colonne, c * i + e * j - ligne
    assert np.ptp(ox) == 0 and np.ptp(oy) == 0, ('pas un pour un', np.ptp(ox), np.ptp(oy))
    # la valeur lue sous le pointeur est celle du pixel physique visé
    origine = QPointF(v.mapTo(w, QPoint(0, 0)))
    for px in (x0, x0 + 1, (x0 + x1) // 2, x1 - 1):
        for py in (y0, y0 + 2, (y0 + y1) // 2, y1 - 1):
            p = v.lire(QPointF(px / d, py / d) - origine)
            if (capture[py, px] == 119).all():
                assert p is None, (px, py, p)
            else:
                assert (p['x'], p['y']) == tuple(map(int, coords(capture[py, px]))), (px, py, p)
    return capture, coin


def verifier_cote(w, d, k):
    """Dans la bande du côté k, la capture avance d'exactement un pixel du fichier par pixel physique."""
    v = w.vue
    for x in (*w.flottants.etiquettes, w.flottants.rideau, w.flottants.puce, w.flottants.pas):
        x.hide()
    w.grab()
    capture = pixels(w.grab())
    coin = QRectF(QPointF(v.mapTo(w, QPoint(0, 0))) * d, v.size() * d)
    _, _, s0, s1 = v.volet(k)
    base = math.floor(coin.left() + .5)
    x0, x1 = base + s0 + 1, min(base + s1 - 1, math.floor(coin.right()) - 1)
    y0, y1 = math.ceil(coin.top()) + 1, math.floor(coin.bottom()) - 1
    zone = capture[y0:y1, x0:x1]
    dans = ~(zone == 119).all(axis=2)
    assert dans.sum() > 2000, (k, v.mode, dans.sum(), dans.size)    # assez de pixels pour juger
    x, y = coords(zone)
    ligne, colonne = np.nonzero(dans)
    a, b, c, e = v.pose
    i, j = x[ligne, colonne], y[ligne, colonne]
    ox, oy = a * i + b * j - colonne, c * i + e * j - ligne
    assert np.ptp(ox) == 0 and np.ptp(oy) == 0, ('pas un pour un', k, v.mode, np.ptp(ox), np.ptp(oy))
    origine = QPointF(v.mapTo(w, QPoint(0, 0)))
    for px in (x0, (x0 + x1) // 2, x1 - 1):
        for py in (y0, (y0 + y1) // 2, y1 - 1):
            pos = QPointF(px / d, py / d) - origine
            if v.cote_sous(pos) != k:
                continue
            p = v.lire(pos)
            if (capture[py, px] == 119).all():
                assert p is None, (k, px, py, p)
            else:
                assert (p['x'], p['y']) == tuple(map(int, coords(capture[py, px]))), (k, px, py, p)


def comparaison(w, app, d, second):
    v = w.vue
    w.comparer(second)
    while w.navigation.chargeur.occupe() or v.images[1] is None:
        app.processEvents(QEventLoop.AllEvents, 20)
    largeurs = set()
    for mode in (COTE, RIDEAU):
        w.disposer(mode)
        for marge, taille in ((1, (803, 600)), (3, (799, 563))):
            w.layout().setContentsMargins(marge, marge, 0, 0)
            w.resize(*taille)
            app.processEvents()
            for t in (None, DROITE, MIROIR_H):
                if t:
                    v.tourner(t)
                for k in (0, 1):
                    largeurs.add(v.volet(k)[1] % 2)
                    v.tout()
                    x, L = v.volet(k)[:2]
                    bande = v.rect_cote(k)
                    part = (bande.center().x() - 17) if mode == COTE else v.width() * (.38, .62)[k]
                    pos = QPointF(part, v.height() * .4)
                    visee = v.pixel_sous(pos)
                    assert visee is not None and v.cote_sous(pos) == k, (mode, k, visee)
                    v.un_pour_un(pos)
                    # le point visé est au centre de sa vue (rideau : de la zone entière)
                    cx, cy = v.centre(k)
                    X, Y = v.vers_vue(visee[0] + .5, visee[1] + .5, k)
                    assert abs(cx - X) < 1e-6 and abs(cy - Y) < 1e-6
                    ox, oy = v.origine(k)
                    assert abs(ox + X - .5 - (x + L // 2)) <= 1 and abs(oy + Y - .5 - v.taille()[1] // 2) <= 1
                    for dx, dy in ((0, 0), (-33.3, 21.7)):
                        v.deplacer(dx, dy)
                        for c in (0, 1):
                            verifier_cote(w, d, c)
    assert largeurs == {0, 1}, largeurs


def main(chemin, second):
    app = QApplication(sys.argv[:1])
    d = float(app.primaryScreen().devicePixelRatio())
    w = Fenetre(profil_ecran=lambda e: None)
    w.show()
    w.ouvrir(chemin)
    attendre(w)
    n = 0
    decalages = set()
    # les marges placent la vue hors de la grille physique aux échelles fractionnaires
    for marge, taille in enumerate(((801, 601), (802, 600), (799, 563), (640, 481))):
        w.layout().setContentsMargins(marge, marge, 0, 0)
        w.resize(*taille)
        app.processEvents()
        v = w.vue
        coin = v.mapTo(w, QPoint(0, 0))
        decalages.add((coin.x() * d % 1, coin.y() * d % 1))
        v.tout()
        v.un_pour_un()
        verifier(w, d)
        for pos in (QPointF(v.width() / 3, v.height() / 4), QPointF(v.width() / 2 + .4, v.height() / 2 + .7)):
            v.tout()
            visee = v.pixel_sous(pos)
            assert visee is not None
            v.un_pour_un(pos)
            capture, coin = verifier(w, d)
            centre = capture[int(coin.center().y()), int(coin.center().x())]
            assert np.abs(np.subtract(coords(centre), visee)).max() <= 1, (coords(centre), visee)
        for dx, dy in ((1, 1), (13, -7), (.5, .25), (-33.3, 21.7)):
            v.deplacer(dx, dy)
            verifier(w, d)
            n += 1
    # le 1:1 reste au pixel physique dans les huit orientations
    for t in (DROITE, DROITE, DROITE, MIROIR_H, DROITE, DROITE, DROITE, DROITE):
        v.tourner(t)
        v.tout()
        v.un_pour_un(QPointF(v.width() / 3, v.height() / 4))
        for dx, dy in ((0, 0), (13, -7), (-33.3, 21.7)):
            v.deplacer(dx, dy)
            verifier(w, d)
    comparaison(w, app, d, second)
    w.close()
    if d % 1:
        assert len(decalages) > 1, decalages
    print('ok', d, n)


if __name__ == '__main__':
    main(*sys.argv[1:3])
