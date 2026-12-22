"""La zone d'image : géométrie en pixels physiques, souris, dessin."""
import math
from dataclasses import replace

from PySide6.QtCore import QLineF, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from depoli import rendu, textes

FOND_MOYEN, FOND_SOMBRE = 0x77, 0x1e
ZOOM_MAXI = 32.0
FACTEUR = 1.25
MARGE = 24    # autour d'une image ajustée, en pixels logiques
SEUIL_GLISSER = 4
GRILLE_MAXI = 50
# orientation d'affichage (p, q, r, s) : écran = [[p, q], [r, s]] appliquée à l'image
DROITE, GAUCHE, MIROIR_H, MIROIR_V = (0, -1, 1, 0), (0, 1, -1, 0), (-1, 0, 0, 1), (1, 0, 0, -1)
DROIT = (1, 0, 0, 1)


def _appliquer(m, x, y):
    return m[0] * x + m[1] * y, m[2] * x + m[3] * y


def _composer(t, m):
    """Produit t x m."""
    return (t[0] * m[0] + t[1] * m[2], t[0] * m[1] + t[1] * m[3],
            t[2] * m[0] + t[3] * m[2], t[2] * m[1] + t[3] * m[3])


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
        self._zoom, self._cx, self._cy = 1.0, 0.0, 0.0    # centre : repère tourné, en pixels
        self._dims = None          # taille tournée de l'image à laquelle se rapporte le centre
        self.pose, self.miroirs = DROIT, (False, False)
        self.reglages = rendu.NEUTRE
        self.ecretage = False
        self.grille, self.colonnes, self.rangees = False, 6, 4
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

    def dims(self):
        """Taille de l'image telle qu'affichée, quarts de tour compris."""
        w, h = self.image.largeur, self.image.hauteur
        return (w, h) if self.pose[0] else (h, w)

    def zoom_ajuste(self):
        L, H = self.taille()
        w, h = self.dims()
        if w <= L and h <= H:
            return 1.0
        m = MARGE * self.devicePixelRatioF()
        return max(min((L - m) / w, (H - m) / h), 1 / max(w, h))

    def zoom(self):
        return self.zoom_ajuste() if self.ajuste else self._zoom

    def centre(self):
        if self.ajuste:
            w, h = self.dims()
            return w / 2, h / 2
        return self._cx, self._cy

    def origine(self):
        """Pixel physique entier où tombe le coin haut gauche de l'image."""
        (L, H), z, (cx, cy) = self.taille(), self.zoom(), self.centre()
        return math.floor(L / 2 - z * cx + .5), math.floor(H / 2 - z * cy + .5)

    def affine(self):
        """Écran vers image : X = a0 x + a1 y + a2, Y = a3 x + a4 y + a5."""
        k = 1 / self.zoom()
        ox, oy = self.origine()
        p, q, r, s = self.pose
        tx = self.image.largeur if p + r < 0 else 0
        ty = self.image.hauteur if q + s < 0 else 0
        return [p * k, r * k, tx - (p * ox + r * oy) * k, q * k, s * k, ty - (q * ox + s * oy) * k]

    def pixel_ecran(self, pos):
        """Pixel du tampon sous la position `pos` (pixels logiques de la vue)."""
        d = self.devicePixelRatioF()
        return (math.floor(pos.x() * d + self._frac[0] + 1e-6),
                math.floor(pos.y() * d + self._frac[1] + 1e-6))

    def point_vue(self, pos):
        """Point de l'image tournée au centre du pixel d'écran visé."""
        bx, by = self.pixel_ecran(pos)
        k = 1 / self.zoom()
        ox, oy = self.origine()
        return k * (bx + .5) - ox * k, k * (by + .5) - oy * k

    def point_image(self, pos):
        """Point de l'image au centre du pixel d'écran visé. Même calcul que le noyau."""
        bx, by = self.pixel_ecran(pos)
        a = self.affine()
        return a[0] * (bx + .5) + a[1] * (by + .5) + a[2], a[3] * (bx + .5) + a[4] * (by + .5) + a[5]

    def vers_vue(self, X, Y):
        """Point de l'image vers le repère tourné."""
        u, v = _appliquer(self.pose, X - self.image.largeur / 2, Y - self.image.hauteur / 2)
        w, h = self.dims()
        return u + w / 2, v + h / 2

    def pixel_sous(self, pos):
        """(i, j) affiché sous le pointeur, ou None."""
        if self.image is None:
            return None
        X, Y = self.point_image(pos)
        if 0 <= X < self.image.largeur and 0 <= Y < self.image.hauteur:
            return int(X), int(Y)
        return None

    # actions
    def montrer(self, image):
        """Zoom, position et réglages sont conservés ; `reinitialiser` les oublie."""
        self.image, self.message = image, ''
        dims = self.dims()
        if self._dims and dims != self._dims and not self.ajuste:    # même position, en fraction de l'image
            self._cx *= dims[0] / self._dims[0]
            self._cy *= dims[1] / self._dims[1]
        self._dims = dims
        self._actualiser()

    def vider(self, message=''):
        self.image, self.message, self._tampon = None, message, None
        self._actualiser()

    def reinitialiser(self):
        """Image entière, sans rotation ni réglage."""
        self.ajuste, self._dims = True, None
        self.pose, self.miroirs, self.reglages = DROIT, (False, False), rendu.NEUTRE

    def tout(self):
        self.ajuste = True
        self._actualiser()

    def _placer(self, zoom, cx, cy):
        self.ajuste = False
        self._zoom = 1.0 if abs(zoom - 1) < 1e-9 else zoom
        w, h = self.dims()
        self._cx = min(max(cx, 0.0), float(w))
        self._cy = min(max(cy, 0.0), float(h))
        self._actualiser()

    def un_pour_un(self, pos=None):
        """1:1 ; le pixel visé, s'il y en a un, passe au centre."""
        if self.image is None:
            return
        if pos is None:
            self._placer(1.0, *self.centre())
        else:
            X, Y = self.point_image(pos)
            self._placer(1.0, *self.vers_vue(math.floor(X) + .5, math.floor(Y) + .5))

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
        (L, H), (bx, by), (X, Y) = self.taille(), self.pixel_ecran(pos), self.point_vue(pos)
        self._placer(z, X + (L / 2 - bx - .5) / z, Y + (H / 2 - by - .5) / z)

    def deplacer(self, dx, dy):
        """Déplace l'image de (dx, dy) pixels physiques."""
        if self.image is None:
            return
        z, (cx, cy) = self.zoom(), self.centre()
        self._placer(z, cx - dx / z, cy - dy / z)

    # aides d'analyse, à l'écran seulement
    @property
    def modifie(self):
        return self.pose != DROIT or self.reglages != rendu.NEUTRE

    def _tourner(self, t):
        """Applique t à l'écran ; le point au centre de la fenêtre y reste."""
        self.pose = _composer(t, self.pose)
        if self._dims:
            w, h = self._dims
            u, v = _appliquer(t, self._cx - w / 2, self._cy - h / 2)
            if not t[0]:
                w, h = h, w
            self._dims = w, h
            self._cx, self._cy = u + w / 2, v + h / 2

    def tourner(self, t):
        """t : DROITE, GAUCHE, MIROIR_H ou MIROIR_V, par rapport à l'écran."""
        h, v = self.miroirs
        if t == MIROIR_H:
            self.miroirs = not h, v
        elif t == MIROIR_V:
            self.miroirs = h, not v
        else:    # après un quart de tour, le retournement horizontal est devenu vertical
            self.miroirs = v, h
        self._tourner(t)
        self._actualiser()

    def regler(self, **valeurs):
        self.reglages = replace(self.reglages, **valeurs)
        self._actualiser()

    def retablir(self):
        p, q, r, s = self.pose
        self._tourner((p, r, q, s))    # transposée : l'inverse
        self.miroirs, self.reglages = (False, False), rendu.NEUTRE
        self._actualiser()

    def ecreter(self, actif):
        self.ecretage = actif
        self._actualiser()

    def quadriller(self, active=None, colonnes=None, rangees=None):
        if active is not None:
            self.grille = active
        self.colonnes = min(max(colonnes or self.colonnes, 1), GRILLE_MAXI)
        self.rangees = min(max(rangees or self.rangees, 1), GRILLE_MAXI)
        self.update()
        self.change.emit()

    def changer_ecran(self, ecran):
        self.ecran = ecran
        self._actualiser()

    def changer_fond(self, fond):
        self.fond = fond
        self._actualiser()

    def actualiser(self):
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
            self._tampon = rendu.rendre(self.image, self.ecran, self.affine(), L + 1, H + 1, self.fond,
                                        self.reglages, self.image.marques if self.ecretage else None)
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
        if self.grille:
            self._tracer_grille(p)

    def lignes_grille(self):
        """Abscisses et ordonnées des traits, en pixels physiques du tampon ; bords compris."""
        (ox, oy), z, (w, h) = self.origine(), self.zoom(), self.dims()
        def places(o, taille, n):
            return [min(math.floor(o + z * taille * i / n), math.floor(o + z * taille + .5) - 1)
                    for i in range(n + 1)]
        return places(ox, w, self.colonnes), places(oy, h, self.rangees)

    def _tracer_grille(self, p):
        xs, ys = self.lignes_grille()
        d = self.devicePixelRatioF()
        p.scale(1 / d, 1 / d)
        p.translate(-self._frac[0], -self._frac[1])
        traits = [QLineF(x + .5, ys[0], x + .5, ys[-1] + 1) for x in xs]
        traits += [QLineF(xs[0], y + .5, xs[-1] + 1, y + .5) for y in ys]
        for couleur, largeur in ((QColor(0, 0, 0, 102), 3), (QColor(255, 255, 255, 204), 1)):
            plume = QPen(couleur, largeur)
            plume.setCosmetic(True)
            plume.setCapStyle(Qt.FlatCap)
            p.setPen(plume)
            p.drawLines(traits)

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
