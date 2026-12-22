"""La zone d'image : géométrie en pixels physiques, souris, dessin.

Une ou deux images (`images`, côtés 0 et 1) partagent zoom, position, orientation et réglages. Chaque côté a
son volet : le rectangle où l'image est centrée, et la bande de colonnes du tampon où elle est calculée."""
import math
from dataclasses import replace

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from depoli import rendu, rti, textes, zones

FOND_MOYEN, FOND_SOMBRE = 0x77, 0x1e
ZOOM_MAXI = 32.0
FACTEUR = 1.25
MARGE = 24    # autour d'une image ajustée, en pixels logiques
SEUIL_GLISSER = 4
GRILLE_MAXI = 50
COTE, RIDEAU = 'cote', 'rideau'    # modes de comparaison ; '' : une seule image
COUPE_MINI = .02
TRAIT = '#464646'    # entre les deux vues côte à côte
# orientation d'affichage (p, q, r, s) : écran = [[p, q], [r, s]] appliquée à l'image
DROITE, GAUCHE, MIROIR_H, MIROIR_V = (0, -1, 1, 0), (0, 1, -1, 0), (-1, 0, 0, 1), (1, 0, 0, -1)
DROIT = (1, 0, 0, 1)
FACE = (0.0, 0.0)    # lumière de face
REPOS = 120          # ms sans changement avant de refaire le calcul exact d'un RTI réduit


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
    actif_change = Signal()         # l'autre côté devient actif
    lecture_change = Signal()       # une zone attend son segment, ou ne l'attend plus
    lecteur = None                  # lit les segments des images montrées par zones

    def __init__(self, parent=None):
        super().__init__(parent)
        self.images, self.messages = [None, None], ['', '']
        self.actif, self.mode, self.coupure = 0, '', .5    # coupure : place du rideau, en part de la largeur
        self.ecran = rendu.Ecran()
        self.fond = FOND_MOYEN
        self.ajuste = True
        self._zoom, self._cx, self._cy = 1.0, 0.0, 0.0    # centre : repère tourné, en pixels
        self._dims = None          # taille tournée de l'image à laquelle se rapporte le centre
        self.pose, self.miroirs = DROIT, (False, False)
        self.reglages = rendu.NEUTRE
        self._eteindre()
        self._exact = False        # vrai : le prochain dessin refait sans approximation
        self._repos = QTimer(self)
        self._repos.setSingleShot(True)
        self._repos.setInterval(REPOS)
        self._repos.timeout.connect(self.affiner)
        self._eclaire = False      # Ctrl + glisser en cours
        self.ecretage = False
        self.grille, self.colonnes, self.rangees = False, 6, 4
        self._etats = []
        self._frac = (0.0, 0.0)    # décalage du widget par rapport à la grille physique
        self._tampon = self._cle = None
        self._pointeur = None
        self._appui = self._dernier = None
        self._glisse = False
        self.setFocusPolicy(Qt.ClickFocus)    # un clic sur l'image reprend les flèches à la lumière
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.OpenHandCursor)
        self.setMinimumSize(64, 64)

    # côtés
    @property
    def image(self):
        return self.images[self.actif]

    @property
    def message(self):
        return self.messages[self.actif]

    @property
    def ref(self):
        """Côté dont les pixels portent le zoom et le centre : l'actif, sinon l'autre ; None sans image."""
        if self.images[self.actif] is not None:
            return self.actif
        return 1 - self.actif if self.images[1 - self.actif] is not None else None

    def cotes(self):
        return (0, 1) if self.mode else (0,)

    # RTI : lumière (repère de l'image, attachée à l'objet) et rendu de chaque côté
    def _eteindre(self):
        self.lumieres, self.rendus, self.force, self.liee = [FACE, FACE], [rti.NATUREL] * 2, [rti.FORCE] * 2, True

    def cotes_rti(self):
        return [k for k in self.cotes() if isinstance(self.images[k], rti.Rti)]

    @property
    def cote_lumiere(self):
        """Côté que règlent le disque et les boutons de rendu : l'actif, sinon l'autre ; None sans RTI."""
        cotes = self.cotes_rti()
        return (self.actif if self.actif in cotes else cotes[0]) if cotes else None

    def _cibles(self, k):
        k = self.cote_lumiere if k is None else k
        return (0, 1) if self.liee or k is None else (k,)

    def direction(self, k=None):
        """La lumière telle qu'on la voit : (x vers la droite de l'écran, y vers le haut)."""
        x, y = self.lumieres[self.cote_lumiere or 0 if k is None else k]
        u, v = _appliquer(self.pose, x, -y)
        return u + 0.0, 0.0 - v

    def eclairer(self, x, y, k=None):
        """Place la lumière vue à l'écran en (x, y) ; ramenée au bord du disque si elle en sort."""
        r = math.hypot(x, y)
        if r > 1:
            x, y = x / r, y / r
        p, q, r, s = self.pose
        u, v = p * x - r * y, q * x - s * y    # transposée : l'inverse de la pose
        for c in self._cibles(k):
            self.lumieres[c] = (u + 0.0, -v + 0.0)
        self._actualiser()

    def choisir_rendu(self, nom):
        for c in self._cibles(None):
            self.rendus[c] = nom
        self._actualiser()

    def doser(self, force):
        for c in self._cibles(None):
            self.force[c] = force
        self._actualiser()

    def lier(self, liee):
        """Lier reporte sur les deux côtés la lumière et le rendu du côté réglé."""
        k = self.cote_lumiere
        self.liee = liee
        if liee and k is not None:
            for t in (self.lumieres, self.rendus, self.force):
                t[1 - k] = t[k]
        self._actualiser()

    def montree(self, k, vite=False):
        """Ce que le rendu lit du côté `k` : l'image, ou le RTI sous sa lumière."""
        image = self.images[k]
        if isinstance(image, rti.Rti):
            return image.eclairer(self.lumieres[k], self.rendus[k], self.force[k], vite)
        return image

    def affiner(self):
        """Refait sans approximation ce qui a été rendu pendant un mouvement."""
        self._repos.stop()
        self._exact, self._tampon = True, None
        self.update()

    # géométrie, en pixels physiques
    def taille(self):
        d = self.devicePixelRatioF()
        return math.floor(self.width() * d + .5), math.floor(self.height() * d + .5)

    def coupe(self):
        """Colonne qui sépare les deux côtés."""
        L = self.taille()[0]
        return L >> 1 if self.mode == COTE else math.floor(L * self.coupure + .5)

    def volet(self, k):
        """(x, largeur) du volet où l'image est centrée ; colonnes [s0, s1) du tampon qu'elle occupe."""
        L = self.taille()[0]
        if not self.mode:
            return 0, L, 0, L + 1    # une colonne de plus couvre les arrondis
        m = self.coupe()
        if self.mode == RIDEAU:
            return (0, L, 0, m) if k == 0 else (0, L, m, L + 1)
        return (0, m - 1, 0, m - 1) if k == 0 else (m + 1, L - m - 1, m + 1, L + 1)

    def cote_sous(self, pos):
        return int(bool(self.mode) and self.pixel_ecran(pos)[0] >= self.coupe())

    def dims(self, k=None):
        """Taille de l'image telle qu'affichée, quarts de tour compris."""
        image = self.images[self.ref if k is None else k]
        w, h = image.largeur, image.hauteur
        return (w, h) if self.pose[0] else (h, w)

    def zoom_ajuste(self, k=None):
        k = self.ref if k is None else k
        L, H = self.volet(k)[1], self.taille()[1]
        w, h = self.dims(k)
        if w <= L and h <= H:
            return 1.0
        m = MARGE * self.devicePixelRatioF()
        return max(min((L - m) / w, (H - m) / h), 1 / max(w, h))

    def zoom(self, k=None):
        return self.zoom_ajuste(k) if self.ajuste else self._zoom

    def centre(self, k=None):
        """Centre dans le repère tourné de l'image du côté `k` : même position relative des deux côtés."""
        w, h = self.dims(k)
        if self.ajuste:
            return w / 2, h / 2
        if (w, h) == self._dims:
            return self._cx, self._cy
        return self._cx * w / self._dims[0], self._cy * h / self._dims[1]

    def origine(self, k=None):
        """Pixel physique entier où tombe le coin haut gauche de l'image."""
        k = self.ref if k is None else k
        (x, L, _, _), H, z, (cx, cy) = self.volet(k), self.taille()[1], self.zoom(k), self.centre(k)
        # le millionième absorbe l'arrondi du passage d'une image à l'autre quand le bord tombe juste
        return x + math.floor(L / 2 - z * cx + .5 + 1e-6), math.floor(H / 2 - z * cy + .5 + 1e-6)

    def affine(self, k=None):
        """Bande du côté `k` vers son image : X = a0 x + a1 y + a2, Y = a3 x + a4 y + a5."""
        k = self.ref if k is None else k
        image, i = self.images[k], 1 / self.zoom(k)
        ox, oy = self.origine(k)
        ox -= self.volet(k)[2]
        p, q, r, s = self.pose
        tx = image.largeur if p + r < 0 else 0
        ty = image.hauteur if q + s < 0 else 0
        return [p * i, r * i, tx - (p * ox + r * oy) * i, q * i, s * i, ty - (q * ox + s * oy) * i]

    def pixel_ecran(self, pos):
        """Pixel du tampon sous la position `pos` (pixels logiques de la vue)."""
        d = self.devicePixelRatioF()
        return (math.floor(pos.x() * d + self._frac[0] + 1e-6),
                math.floor(pos.y() * d + self._frac[1] + 1e-6))

    def point_vue(self, pos, k=None):
        """Point de l'image tournée au centre du pixel d'écran visé."""
        k = self.cote_sous(pos) if k is None else k
        bx, by = self.pixel_ecran(pos)
        i = 1 / self.zoom(k)
        ox, oy = self.origine(k)
        return i * (bx + .5) - ox * i, i * (by + .5) - oy * i

    def point_image(self, pos, k=None):
        """Point de l'image au centre du pixel d'écran visé. Même calcul que le noyau."""
        k = self.cote_sous(pos) if k is None else k
        bx, by = self.pixel_ecran(pos)
        bx -= self.volet(k)[2]
        a = self.affine(k)
        return a[0] * (bx + .5) + a[1] * (by + .5) + a[2], a[3] * (bx + .5) + a[4] * (by + .5) + a[5]

    def vers_vue(self, X, Y, k=None):
        """Point de l'image vers le repère tourné."""
        k = self.ref if k is None else k
        u, v = _appliquer(self.pose, X - self.images[k].largeur / 2, Y - self.images[k].hauteur / 2)
        w, h = self.dims(k)
        return u + w / 2, v + h / 2

    def pixel_sous(self, pos):
        """(i, j) affiché sous le pointeur, ou None."""
        k = self.cote_sous(pos)
        if self.images[k] is None:
            return None
        X, Y = self.point_image(pos, k)
        if 0 <= X < self.images[k].largeur and 0 <= Y < self.images[k].hauteur:
            return int(X), int(Y)
        return None

    # actions
    def _referer(self, dims):
        """Exprime le centre dans les pixels d'une image de taille `dims` : même fraction de l'image."""
        if self._dims and dims != self._dims and not self.ajuste:
            self._cx *= dims[0] / self._dims[0]
            self._cy *= dims[1] / self._dims[1]
        self._dims = dims

    def montrer(self, image, k=None):
        """Zoom, position et réglages sont conservés ; `reinitialiser` les oublie."""
        k = self.actif if k is None else k
        self.images[k], self.messages[k] = image, ''
        if isinstance(image, zones.ImageZones):
            image.lecteur = self.lecteur
        self._referer(self.dims(self.ref))
        self._actualiser()

    def vider(self, message='', k=None):
        k = self.actif if k is None else k
        self.images[k], self.messages[k] = None, message
        if self.ref is not None:
            self._referer(self.dims(self.ref))
        self._actualiser()

    def comparer(self, mode=COTE):
        """Ouvre le côté droit, vide, et l'active."""
        self.mode, self.actif, self.coupure = mode, 1, .5
        self.images[1], self.messages[1] = None, ''
        self.lumieres[1], self.rendus[1], self.force[1] = self.lumieres[0], self.rendus[0], self.force[0]
        self._actualiser()

    def seul(self):
        """Ferme la comparaison : l'image du côté actif reste."""
        k = self.actif
        self.images, self.messages = [self.images[k], None], [self.messages[k], '']
        self.lumieres[0], self.rendus[0], self.force[0] = self.lumieres[k], self.rendus[k], self.force[k]
        self.mode, self.actif = '', 0
        if self.ref is not None:
            self._referer(self.dims(0))
        self._actualiser()

    def disposer(self, mode):
        self.mode = mode
        self._actualiser()

    def tirer(self, coupure):
        self.coupure = min(max(coupure, COUPE_MINI), 1 - COUPE_MINI)
        self._actualiser()

    def activer(self, k):
        if not self.mode or k == self.actif:
            return
        self.actif = k
        if self.images[k] is not None:
            self._referer(self.dims(k))
        self.actif_change.emit()
        self._actualiser()

    def reinitialiser(self):
        """Image entière, sans rotation ni réglage."""
        self.ajuste, self._dims = True, None
        self.pose, self.miroirs, self.reglages = DROIT, (False, False), rendu.NEUTRE
        self._eteindre()

    def tout(self):
        self.ajuste = True
        self._actualiser()

    def _placer(self, zoom, cx, cy, k=None):
        """(cx, cy) : centre dans les pixels du côté `k`."""
        ref = self.dims(self.ref)
        w, h = ref if k is None else self.dims(k)
        cx = min(max(cx, 0.0), float(w))
        cy = min(max(cy, 0.0), float(h))
        if (w, h) != ref:
            cx, cy = cx * ref[0] / w, cy * ref[1] / h
        self.ajuste = False
        self._zoom = 1.0 if abs(zoom - 1) < 1e-9 else zoom
        self._cx, self._cy, self._dims = cx, cy, ref
        self._actualiser()

    def un_pour_un(self, pos=None):
        """1:1 ; le pixel visé, s'il y en a un, passe au centre de sa vue."""
        k = self.ref if pos is None else self.cote_sous(pos)
        if k is None or self.images[k] is None:
            return
        if pos is None:
            self._placer(1.0, *self.centre())
        else:
            X, Y = self.point_image(pos, k)
            self._placer(1.0, *self.vers_vue(math.floor(X) + .5, math.floor(Y) + .5, k), k)

    def basculer(self, pos=None):
        if self.ref is None:
            return
        if not self.ajuste and self._zoom == 1.0:
            self.tout()
        else:
            self.un_pour_un(pos)

    def zoomer(self, facteur, pos=None):
        if self.ref is None:
            return
        k = self.ref
        if pos is not None:
            vise = self.cote_sous(pos)
            if self.images[vise] is None:
                pos = None
            else:
                k = vise
        z = min(max(self.zoom(k) * facteur, self.zoom_ajuste(k) / 4), ZOOM_MAXI)
        if pos is None:
            self._placer(z, *self.centre())
            return
        (x, L, _, _), H = self.volet(k), self.taille()[1]
        (bx, by), (X, Y) = self.pixel_ecran(pos), self.point_vue(pos, k)
        self._placer(z, X + (L / 2 - (bx - x) - .5) / z, Y + (H / 2 - by - .5) / z, k)

    def deplacer(self, dx, dy):
        """Déplace l'image de (dx, dy) pixels physiques."""
        if self.ref is None:
            return
        z, (cx, cy) = self.zoom(), self.centre()
        self._placer(z, cx - dx / z, cy - dy / z)

    # aides d'analyse, à l'écran seulement
    @property
    def modifie(self):
        return self.pose != DROIT or self.reglages != rendu.NEUTRE or any(
            self.lumieres[k] != FACE or self.rendus[k] != rti.NATUREL for k in self.cotes_rti())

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
        self._eteindre()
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
        self._tampon, self._exact = None, False
        self.update()
        self.change.emit()
        self._signaler()

    # survol
    def lire(self, pos):
        """Valeur lue dans le fichier et couleur affichée sous `pos`, dans la vue survolée."""
        p = self.pixel_sous(pos)
        if p is None:
            return None
        k = self.cote_sous(pos)
        image, s0 = self.images[k], self.volet(k)[2]
        valeurs = self.montree(k).valeur(*p)
        if valeurs is None:    # pas encore lu : aucune valeur approchée
            return None
        calcule = isinstance(image, rti.Rti)
        bx, by = self.pixel_ecran(pos)
        bx -= s0
        tampon = self.composer()[k]
        if not (0 <= by < tampon.shape[0] and 0 <= bx < tampon.shape[1]):
            return None
        x, y = image.coordonnees_fichier(*p)
        return {'x': x, 'y': y, 'valeurs': valeurs, 'couleur': int(tampon[by, bx]) & 0xffffff, 'nef': image.nef,
                'calcule': calcule}

    def _signaler(self):
        self.survol.emit(None if self._pointeur is None else self.lire(self._pointeur))

    # dessin
    def composer(self):
        """Un tampon par côté (None sans image) : chaque colonne de la fenêtre n'est calculée qu'une fois."""
        H = self.taille()[1]
        cle = H, tuple(self.volet(k) for k in self.cotes())
        if self._tampon is None or self._cle != cle:
            self._cle, self._tampon = cle, []
            approche = False
            for k in self.cotes():
                image, (_, _, s0, s1) = self.montree(k, vite=not self._exact), self.volet(k)
                self._tampon.append(None if image is None else rendu.rendre(
                    image, self.ecran, self.affine(k), s1 - s0, H + 1, self.fond, self.reglages, self.ecretage))
                approche |= getattr(image, 'approche', False)
            if approche:
                self._repos.start()
            else:
                self._repos.stop()
            etats = [getattr(i, 'etat', (False, False)) for i in self.images]
            if etats != self._etats:
                self._etats = etats
                self.lecture_change.emit()
        return self._tampon

    def rect_cote(self, k):
        """Bande du côté `k`, en pixels logiques."""
        d = self.devicePixelRatioF()
        _, _, s0, s1 = self.volet(k)
        return QRectF((s0 - self._frac[0]) / d, 0, (s1 - s0) / d, self.height())

    def paintEvent(self, _):
        p = QPainter(self)
        t = p.deviceTransform()
        d = self.devicePixelRatioF()
        self._frac = (t.dx() - math.floor(t.dx() + .5), t.dy() - math.floor(t.dy() + .5))
        fond = QColor(self.fond, self.fond, self.fond)
        for k, tampon in zip(self.cotes(), self.composer(), strict=True):
            if tampon is None:
                zone = self.rect_cote(k) if self.mode else QRectF(self.rect())
                p.fillRect(zone, fond)
                if self.messages[k]:
                    self._dire(p, self.messages[k], zone.toRect())
                continue
            h, w = tampon.shape
            image = QImage(tampon.data, w, h, 4 * w, QImage.Format_RGB32)
            image.setDevicePixelRatio(d)
            p.drawImage(QPointF((self.volet(k)[2] - self._frac[0]) / d, -self._frac[1] / d), image)
        if self.mode == COTE:
            x = (self.coupe() - 1 - self._frac[0]) / d
            p.fillRect(QRectF(x, 0, 2 / d, self.height()), QColor(TRAIT))
        if self.grille:
            for k in self.cotes():
                if self.images[k] is not None:
                    self._tracer_grille(p, k)

    def lignes_grille(self, k=None):
        """Abscisses et ordonnées des traits, en pixels physiques du tampon ; bords compris."""
        k = self.ref if k is None else k
        (ox, oy), z, (w, h) = self.origine(k), self.zoom(k), self.dims(k)
        def places(o, taille, n):
            return [min(math.floor(o + z * taille * i / n), math.floor(o + z * taille + .5) - 1)
                    for i in range(n + 1)]
        return places(ox, w, self.colonnes), places(oy, h, self.rangees)

    def _tracer_grille(self, p, k):
        xs, ys = self.lignes_grille(k)
        d = self.devicePixelRatioF()
        _, _, s0, s1 = self.volet(k)
        p.save()
        p.scale(1 / d, 1 / d)
        p.translate(-self._frac[0], -self._frac[1])
        p.setClipRect(QRectF(s0, 0, s1 - s0, self.taille()[1] + 1))
        traits = [QLineF(x + .5, ys[0], x + .5, ys[-1] + 1) for x in xs]
        traits += [QLineF(xs[0], y + .5, xs[-1] + 1, y + .5) for y in ys]
        for couleur, largeur in ((QColor(0, 0, 0, 102), 3), (QColor(255, 255, 255, 204), 1)):
            plume = QPen(couleur, largeur)
            plume.setCosmetic(True)
            plume.setCapStyle(Qt.FlatCap)
            p.setPen(plume)
            p.drawLines(traits)
        p.restore()

    def _dire(self, p, message, zone):
        marge = zone.adjusted(24, 24, -24, -24)
        options = Qt.AlignCenter | Qt.TextWordWrap
        boite = p.boundingRect(marge, options, message).adjusted(-14, -10, 14, 10)
        p.save()
        p.setClipRect(zone)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor('#464646'))
        p.setBrush(QColor('#262626'))
        p.drawRoundedRect(boite, 8, 8)
        p.setPen(QColor('#ededed'))
        p.drawText(marge, options, message)
        p.restore()

    # souris
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.activer(self.cote_sous(e.position()))
            if e.modifiers() & Qt.ControlModifier and self.cote_sous(e.position()) in self.cotes_rti():
                self._eclaire = True
                self._viser(e.position())
                return
            self._appui = self._dernier = e.position()
            self._glisse = False

    def mouseDoubleClickEvent(self, e):
        self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        self._pointeur = e.position()
        if self._eclaire:
            self._viser(e.position())
            return
        if self._appui is not None and self.ref is not None:
            if not self._glisse and (e.position() - self._appui).manhattanLength() >= SEUIL_GLISSER:
                self._glisse = True
                self.setCursor(Qt.ClosedHandCursor)
            if self._glisse:
                delta = (e.position() - self._dernier) * self.devicePixelRatioF()
                self._dernier = e.position()
                self.deplacer(delta.x(), delta.y())
                return
        self._signaler()

    def _viser(self, pos):
        """Ctrl + glisser : la lumière vient du point visé, mesuré depuis le centre de la vue."""
        k = self.cote_lumiere
        x, L = self.volet(k)[:2]
        H = self.taille()[1]
        bx, by = self.pixel_ecran(pos)
        rayon = max(min(L, H) / 2, 1)
        self.eclairer((bx - x - L / 2) / rayon, (H / 2 - by) / rayon, k)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._eclaire:
            self._eclaire = False
            return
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
        self.activer(self.cote_sous(QPointF(e.pos())))
        if self.image is not None or self.message not in ('', textes.LECTURE):
            self.menu.emit(QPointF(e.pos()), e.globalPos())

    def leaveEvent(self, _):
        self._pointeur = None
        self.survol.emit(None)

    def resizeEvent(self, _):
        self._tampon = None
        self.change.emit()
