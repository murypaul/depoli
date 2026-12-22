"""E1.9 : le 1:1 à un facteur d'échelle donné (QT_SCALE_FACTOR). Usage : python echelle.py image.tif

La preuve ne s'appuie pas sur la géométrie du code : chaque pixel de l'image code sa position, et la
capture de la fenêtre doit avancer d'exactement un pixel du fichier par pixel physique."""
import math
import sys

import numpy as np
from outils import coords, pixels
from PySide6.QtCore import QEventLoop, QPoint, QPointF, QRectF
from PySide6.QtWidgets import QApplication

from depoli import textes
from depoli.fenetre import Fenetre
from depoli.vue import DROITE, MIROIR_H


def attendre(w):
    while w.chargeur.occupe() or w.vue.image is None:
        assert w.vue.message in ('', textes.LECTURE), w.vue.message
        QApplication.processEvents(QEventLoop.AllEvents, 20)


def verifier(w, d):
    v = w.vue
    w.puce.hide()    # la pastille couvrirait des pixels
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


def main(chemin):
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
    # E2.1 : le 1:1 reste au pixel physique dans les huit orientations
    for t in (DROITE, DROITE, DROITE, MIROIR_H, DROITE, DROITE, DROITE, DROITE):
        v.tourner(t)
        v.tout()
        v.un_pour_un(QPointF(v.width() / 3, v.height() / 4))
        for dx, dy in ((0, 0), (13, -7), (-33.3, 21.7)):
            v.deplacer(dx, dy)
            verifier(w, d)
    w.close()
    if d % 1:
        assert len(decalages) > 1, decalages
    print('ok', d, n)


if __name__ == '__main__':
    main(sys.argv[1])
