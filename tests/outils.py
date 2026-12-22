"""Événements et captures pour les tests de la fenêtre."""
import os

import imagecodecs
import numpy as np
import tifffile
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication


def pixels(image):
    """QImage ou QPixmap vers tableau (h, w, 3)."""
    image = image if isinstance(image, QImage) else image.toImage()
    image = image.convertToFormat(QImage.Format_RGB32)
    h, w = image.height(), image.width()
    a = np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())[:, :4 * w]
    return a.reshape(h, w, 4)[:, :, 2::-1].astype(int)


def coords(rvb):
    """Décode fabrique.coordonnees."""
    r, v, b = rvb[..., 0], rvb[..., 1], rvb[..., 2]
    return r + 256 * (b // 16), v + 256 * (b % 16)


def pos_du_pixel(vue, i, j):
    """Position dans la vue (échelle 1) du centre du pixel (i, j) de l'image."""
    (ox, oy), z = vue.origine(), vue.zoom()
    return QPoint(int(ox + z * (i + .5)), int(oy + z * (j + .5)))


def touche(w, cle, mods=Qt.NoModifier, code=0):
    e = QKeyEvent(QEvent.KeyPress, cle, mods, code, 0, 0)
    QApplication.sendEvent(w, e)


def molette(vue, pos, crans):
    e = QWheelEvent(QPointF(pos), QPointF(vue.mapToGlobal(pos)), QPoint(), QPoint(0, int(120 * crans)),
                    Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(vue, e)


def souris(vue, genre, pos, bouton=Qt.LeftButton):
    boutons = Qt.NoButton if genre == QEvent.MouseButtonRelease else bouton
    e = QMouseEvent(genre, QPointF(pos), QPointF(vue.mapToGlobal(pos)), bouton, boutons, Qt.NoModifier)
    QApplication.sendEvent(vue, e)


def glisser(vue, depart, arrivee):
    souris(vue, QEvent.MouseButtonPress, depart)
    souris(vue, QEvent.MouseMove, arrivee)
    souris(vue, QEvent.MouseButtonRelease, arrivee)


def zone_image(w):
    """La vue sans ses éléments flottants, et le rectangle de l'image dans cette capture."""
    (ox, oy), z, (L, H) = w.vue.origine(), w.vue.zoom(), w.vue.dims()
    w.flottants.puce.hide()
    return pixels(w.vue.grab()), (ox, oy, round(L * z), round(H * z))


def couleur_centrale(w):
    """Couleur au milieu de la vue."""
    a = pixels(w.vue.grab())
    return a[a.shape[0] // 2, a.shape[1] // 2]


def fichiers_de(dossier):
    return sorted(os.listdir(dossier))


def lire_tiff(chemin):
    with tifffile.TiffFile(chemin) as t:
        p = t.pages.first
        return p.asarray(), p.tags


def ralentir(monkeypatch, action, a_partir=3):
    """Appelle `action` à la bande compressée numéro `a_partir`."""
    vrai, compte = imagecodecs.zlib_encode, []

    def encode(*a, **k):
        compte.append(1)
        if len(compte) >= a_partir:
            action()
        return vrai(*a, **k)

    monkeypatch.setattr(imagecodecs, 'zlib_encode', encode)
