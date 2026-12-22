"""La zone d'image : géométrie en pixels physiques, souris, dessin."""
import math

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from depoli import rendu, textes

FOND_MOYEN, FOND_SOMBRE = 0x77, 0x1e
ZOOM_MAXI = 32.0
FACTEUR = 1.25
MARGE = 24    # autour d'une image ajustée, en pixels logiques
SEUIL_GLISSER = 4


class Vue(QWidget):
    change = Signal()               # zoom, position ou image
    survol = Signal(object)         # dict du pixel sous le pointeur, ou None
    menu = Signal(QPointF, QPoint)  # position dans la vue, position à l'écran

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = None
        self.message = ''
        self.ecran = rendu.Ecran()
        self.fond = FOND_MOYEN
        self.ajuste = True
        self._zoom, self._cx, self._cy = 1.0, 0.0, 0.0
        self._frac = (0.0, 0.0)    # décalage du widget par rapport à la grille physique
        self._tampon = None
        self._pointeur = None
        self._appui = self._dernier = None
        self._glisse = False
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.OpenHandCursor)
        self.setMinimumSize(64, 64)

    # géométrie, en pixels physiques
    def taille(self):
        d = self.devicePixelRatioF()
        return math.floor(self.width() * d + .5), math.floor(self.height() * d + .5)

    def zoom_ajuste(self):
        L, H = self.taille()
        w, h = self.image.largeur, self.image.hauteur
        if w <= L and h <= H:
            return 1.0
        m = MARGE * self.devicePixelRatioF()
        return max(min((L - m) / w, (H - m) / h), 1 / max(w, h))

    def zoom(self):
        return self.zoom_ajuste() if self.ajuste else self._zoom

    def centre(self):
        if self.ajuste:
            return self.image.largeur / 2, self.image.hauteur / 2
        return self._cx, self._cy

    def origine(self):
        """Pixel physique entier où tombe le coin haut gauche de l'image."""
        (L, H), z, (cx, cy) = self.taille(), self.zoom(), self.centre()
        return math.floor(L / 2 - z * cx + .5), math.floor(H / 2 - z * cy + .5)

    def affine(self):
        k = 1 / self.zoom()
        ox, oy = self.origine()
        return [k, 0.0, -ox * k, 0.0, k, -oy * k]

    def pixel_ecran(self, pos):
        """Pixel du tampon sous la position `pos` (pixels logiques de la vue)."""
        d = self.devicePixelRatioF()
        return (math.floor(pos.x() * d + self._frac[0] + 1e-6),
                math.floor(pos.y() * d + self._frac[1] + 1e-6))

    def point_image(self, pos):
        """Point de l'image au centre du pixel d'écran visé. Même calcul que le noyau."""
        bx, by = self.pixel_ecran(pos)
        a = self.affine()
        return a[0] * (bx + .5) + a[2], a[4] * (by + .5) + a[5]

    def pixel_sous(self, pos):
        """(i, j) affiché sous le pointeur, ou None."""
        if self.image is None:
            return None
        X, Y = self.point_image(pos)
        if 0 <= X < self.image.largeur and 0 <= Y < self.image.hauteur:
            return int(X), int(Y)
        return None

    # actions
    def montrer(self, image, garder=False):
        self.image, self.message = image, ''
        if not garder:
            self.ajuste = True
        self._actualiser()

    def vider(self, message=''):
        self.image, self.message, self._tampon = None, message, None
        self.ajuste = True
        self._actualiser()

    def tout(self):
        self.ajuste = True
        self._actualiser()

    def _placer(self, zoom, cx, cy):
        self.ajuste = False
        self._zoom = 1.0 if abs(zoom - 1) < 1e-9 else zoom
        self._cx = min(max(cx, 0.0), float(self.image.largeur))
        self._cy = min(max(cy, 0.0), float(self.image.hauteur))
        self._actualiser()

    def un_pour_un(self, pos=None):
        """1:1 ; le pixel visé, s'il y en a un, passe au centre."""
        if self.image is None:
            return
        if pos is None:
            self._placer(1.0, *self.centre())
        else:
            X, Y = self.point_image(pos)
            self._placer(1.0, math.floor(X) + .5, math.floor(Y) + .5)

    def basculer(self, pos=None):
        if self.image is None:
            return
        if not self.ajuste and self._zoom == 1.0:
            self.tout()
        else:
            self.un_pour_un(pos)

    def zoomer(self, facteur, pos=None):
        if self.image is None:
            return
        z = min(max(self.zoom() * facteur, self.zoom_ajuste() / 4), ZOOM_MAXI)
        if pos is None:
            self._placer(z, *self.centre())
            return
        (L, H), (bx, by), (X, Y) = self.taille(), self.pixel_ecran(pos), self.point_image(pos)
        self._placer(z, X + (L / 2 - bx - .5) / z, Y + (H / 2 - by - .5) / z)

    def deplacer(self, dx, dy):
        """Déplace l'image de (dx, dy) pixels physiques."""
        if self.image is None:
            return
        z, (cx, cy) = self.zoom(), self.centre()
        self._placer(z, cx - dx / z, cy - dy / z)

    def changer_ecran(self, ecran):
        self.ecran = ecran
        self._actualiser()

    def changer_fond(self, fond):
        self.fond = fond
        self._actualiser()

    def _actualiser(self):
        self._tampon = None
        self.update()
        self.change.emit()
        self._signaler()

    # survol
    def lire(self, pos):
        """Valeur lue dans le fichier et couleur affichée sous `pos`."""
        p = self.pixel_sous(pos)
        if p is None:
            return None
        bx, by = self.pixel_ecran(pos)
        tampon = self.composer()
        if not (0 <= by < tampon.shape[0] and 0 <= bx < tampon.shape[1]):
            return None
        x, y = self.image.coordonnees_fichier(*p)
        return {'x': x, 'y': y, 'valeurs': [int(v) for v in self.image.valeurs[p[1], p[0]]],
                'couleur': int(tampon[by, bx]) & 0xffffff}

    def _signaler(self):
        self.survol.emit(None if self._pointeur is None else self.lire(self._pointeur))

    # dessin
    def composer(self):
        """Tampon de la fenêtre ; une ligne et une colonne de plus couvrent les arrondis."""
        L, H = self.taille()
        if self._tampon is None or self._tampon.shape != (H + 1, L + 1):
            self._tampon = rendu.rendre(self.image, self.ecran, self.affine(), L + 1, H + 1, self.fond)
        return self._tampon

    def paintEvent(self, _):
        p = QPainter(self)
        t = p.deviceTransform()
        d = self.devicePixelRatioF()
        self._frac = (t.dx() - math.floor(t.dx() + .5), t.dy() - math.floor(t.dy() + .5))
        if self.image is None:
            p.fillRect(self.rect(), QColor(self.fond, self.fond, self.fond))
            if self.message:
                self._dire(p)
            return
        tampon = self.composer()
        h, w = tampon.shape
        image = QImage(tampon.data, w, h, 4 * w, QImage.Format_RGB32)
        image.setDevicePixelRatio(d)
        p.drawImage(QPointF(-self._frac[0] / d, -self._frac[1] / d), image)

    def _dire(self, p):
        marge = self.rect().adjusted(24, 24, -24, -24)
        options = Qt.AlignCenter | Qt.TextWordWrap
        boite = p.boundingRect(marge, options, self.message).adjusted(-14, -10, 14, 10)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor('#464646'))
        p.setBrush(QColor('#262626'))
        p.drawRoundedRect(boite, 8, 8)
        p.setPen(QColor('#ededed'))
        p.drawText(marge, options, self.message)

    # souris
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._appui = self._dernier = e.position()
            self._glisse = False

    def mouseDoubleClickEvent(self, e):
        self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        self._pointeur = e.position()
        if self._appui is not None and self.image is not None:
            if not self._glisse and (e.position() - self._appui).manhattanLength() >= SEUIL_GLISSER:
                self._glisse = True
                self.setCursor(Qt.ClosedHandCursor)
            if self._glisse:
                delta = (e.position() - self._dernier) * self.devicePixelRatioF()
                self._dernier = e.position()
                self.deplacer(delta.x(), delta.y())
                return
        self._signaler()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._appui is None:
            return
        self._appui = None
        self.setCursor(Qt.OpenHandCursor)
        if not self._glisse:
            self._pointeur = e.position()
            self.basculer(e.position())

    def wheelEvent(self, e):
        crans = e.angleDelta().y() / 120
        if crans:
            self.zoomer(FACTEUR ** crans, e.position())
        e.accept()

    def contextMenuEvent(self, e):
        if self.image is not None or self.message not in ('', textes.LECTURE):
            self.menu.emit(QPointF(e.pos()), e.globalPos())

    def leaveEvent(self, _):
        self._pointeur = None
        self.survol.emit(None)

    def resizeEvent(self, _):
        self._tampon = None
        self.change.emit()
