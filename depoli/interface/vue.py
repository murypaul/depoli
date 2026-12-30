"""La zone d'image : géométrie en pixels physiques, souris, dessin.

Une ou deux images (`images`, côtés 0 et 1) partagent zoom et position. Chaque côté a ses aides (`aides`) :
orientation, tons, lumière, grille, zones écrêtées, outils d'analyse, règle, pipette ; liées (`lie`), un réglage
va aux deux.
Chaque côté a son volet : le rectangle où l'image est centrée, et la bande de colonnes et de rangées où elle est
calculée. En bascule et en différence, les deux volets sont la vue entière.

Les traits de la règle et les étalonnages sont rangés par image, en mémoire seulement, en pixels de l'image.

La position commune est le décalage du centre affiché depuis le milieu de l'image, dans le sens de l'écran, en
parts de sa largeur et de sa hauteur telles que les tourne `_pose_commune` : la pose que les deux côtés ont
suivie ensemble. Tourner un seul côté ne la change donc pas.

Recalage : en comparaison, l'image d'un côté peut être décalée de (dx, dy) pixels et tournée autour de son centre,
avant la pose. Le repère tourné (origine, centre, point_vue, dims) reste celui de l'image non recalée ; seul le
passage entre l'image et ce repère change (vers_vue, _affine). Une paire calée (outil actif ou recalage non nul)
est liée au pixel : la position commune se mesure sur la taille du côté 0."""
import math
from dataclasses import dataclass, replace

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QColorSpace, QImage, QPainter
from PySide6.QtWidgets import QWidget

from depoli import pipette, rendu, textes
from depoli.filtres import AUCUN, Filtres, Mesure
from depoli.interface import dessin
from depoli.interface.finesse import Finesse
from depoli.interface.lumiere import depuis_disque
from depoli.interface.rognage import Rognage
from depoli.lecture import rti, zones
from depoli.lecture.charge import Cible, zoom_entier
from depoli.orientation import DROIT, MIROIR_H, MIROIR_V, appliquer, composer, transposee

FOND_MOYEN, FOND_SOMBRE = 0x77, 0x1e
ZOOM_MAXI = 32.0
FACTEUR = 1.25
MARGE = 24    # autour d'une image ajustée, en pixels logiques
SEUIL_GLISSER = 4
GRILLE_MAXI = 50
COTE, RIDEAU, BASCULE, DIFFERENCE = 'cote', 'rideau', 'bascule', 'difference'    # comparaison ; '' : une seule image
SUPERPOSES = (BASCULE, DIFFERENCE)    # les deux images occupent la même place
FACTEURS = (1, 2, 4, 8, 16, 32, 64)   # amplification de la différence
COTE_LOUPE = 321                      # pixels physiques, impair : un pixel au centre
COUPE_MINI = .02
TRAIT = '#464646'    # entre les deux vues côte à côte
FACE = (0.0, 0.0)    # lumière de face
SANS_RECALAGE = (0.0, 0.0, 0)    # dx, dy en pixels de l'image ; angle en centièmes de degré : entier, sans dérive
ANGLE_MAXI = 4500
REPOS = 120          # ms sans changement avant de refaire le calcul exact après un rendu approché


@dataclass(frozen=True)
class Aides:
    """Ce qui règle l'affichage d'un côté."""
    pose: tuple = DROIT
    miroirs: tuple = (False, False)    # retournements demandés, à l'écran
    reglages: rendu.Reglages = rendu.NEUTRE
    lumiere: tuple = FACE              # RTI, repère de l'image : attachée à l'objet
    rendu_rti: str = rti.NATUREL
    force: float = rti.FORCE
    ecretage: bool = False
    grille: bool = False
    colonnes: int = 6
    rangees: int = 4
    filtres: Filtres = AUCUN
    regle: bool = False
    pipette: bool = False
    porte: tuple = None                # pose en cours d'écriture sur l'original : les retournements d'alors

    def sans_reglage(self):
        """La grille et les zones écrêtées restent."""
        return Aides(ecretage=self.ecretage, grille=self.grille, colonnes=self.colonnes, rangees=self.rangees)


def _tourne(x, y, angle):
    """(x, y) tourné de `angle` centièmes de degré, dans le sens horaire de l'écran."""
    t = math.radians(angle / 100)
    c, s = math.cos(t), math.sin(t)
    return c * x - s * y, s * x + c * y


def _sens(pose):
    """-1 si la pose retourne l'image : un angle y change de sens."""
    p, q, r, s = pose
    return p * s - q * r


def _du_cote_actif(champ):
    return property(lambda vue: getattr(vue.aides[vue.actif], champ))


class Vue(QWidget):
    change = Signal()               # zoom, position ou image
    survol = Signal(object)         # dict du pixel sous le pointeur, ou None
    menu = Signal(QPointF, QPoint)  # position dans la vue, position à l'écran
    actif_change = Signal()         # l'autre côté devient actif
    lecture_change = Signal()       # une zone attend son segment, ou ne l'attend plus
    mesure = Signal()               # les statistiques des couleurs décorrélées sont mesurées
    sonde = Signal()                # la pipette vise un autre pixel
    lecteur = None                  # lit les segments des images montrées par zones
    # ce que montrent les commandes
    pose, miroirs, reglages = map(_du_cote_actif, ('pose', 'miroirs', 'reglages'))
    ecretage, grille = map(_du_cote_actif, ('ecretage', 'grille'))
    colonnes, rangees = map(_du_cote_actif, ('colonnes', 'rangees'))

    def __init__(self):
        super().__init__()
        self.images, self.messages = [None, None], ['', '']
        self.hors = [None, None]    # image qui ne s'affiche pas mais peut s'enregistrer
        self.actif, self.mode, self.coupure = 0, '', .5    # coupure : place du rideau, en part de la vue
        self.horizontal = False    # sens de la ligne du rideau
        self.ecran = rendu.Ecran()
        self.fond = FOND_MOYEN
        self.ajuste = True
        self._zoom, self._fx, self._fy = 1.0, 0.0, 0.0    # position commune, voir l'en-tête du module
        self._pose_commune = DROIT
        self.aides, self.lie = [Aides(), Aides()], True
        self._exact = False        # vrai : le prochain dessin refait sans approximation
        self._approche = False     # vrai : les tampons sont un rendu de mouvement, pas le rendu exact
        self.finesse = Finesse()
        self._repos = QTimer(self)
        self._repos.setSingleShot(True)
        self._repos.setInterval(REPOS)
        self._repos.timeout.connect(self.affiner)
        self._eclaire = False      # Ctrl + glisser en cours
        self._etats = []
        self._mesures = []
        self.traits, self.etalons = {}, {}    # par image : les deux points de la règle ; mm par pixel
        self.facteur = 8                      # amplification de la différence
        self.recalages = {}                   # par paire d'images : le recalage brut de chaque côté
        self.recalant = False                 # outil « Recaler » actif
        self._avant_cale = None               # paire, vue d'avant de la caler, vue une fois calée
        self._avant = COTE                    # disposition à retrouver après la bascule ou la différence
        self.loupe = False
        self.cote_pipette = 5
        self.figees, self._suivie = {}, None    # pipette : pixel figé par image ; (côté, image, pixel) suivi
        self._frac = (0.0, 0.0)    # décalage du widget par rapport à la grille physique
        self._tampon = self._cle = None
        self.pointeur = None
        self._appui = self._dernier = None
        self._glisse = False
        self.rognage = Rognage(self)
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

    def montres(self):
        """Côtés dessinés."""
        return (self.actif,) if self.mode in SUPERPOSES else self.cotes()

    def vises(self, k=None):
        """Côtés que change une commande adressée au côté `k` (l'actif)."""
        return (0, 1) if self.lie else (self.actif if k is None else k,)

    def _changer(self, k=None, **valeurs):
        for c in self.vises(k):
            self.aides[c] = replace(self.aides[c], **valeurs)

    def lier(self, lie):
        """Lier ne change rien à l'écran : le réglage suivant ira aux deux côtés."""
        self.lie = lie
        self.actualiser()

    # RTI : lumière et rendu
    def cotes_rti(self):
        return [k for k in self.cotes() if isinstance(self.images[k], rti.Rti)]

    @property
    def cote_lumiere(self):
        """Côté que règlent le disque et les boutons de rendu : l'actif, sinon l'autre ; None sans RTI."""
        cotes = self.cotes_rti()
        return (self.actif if self.actif in cotes else cotes[0]) if cotes else None

    def direction(self, k=None):
        """La lumière telle qu'on la voit : (x vers la droite de l'écran, y vers le haut)."""
        a = self.aides[self.cote_lumiere or 0 if k is None else k]
        x, y = a.lumiere
        u, v = appliquer(a.pose, x, -y)
        return u + 0.0, 0.0 - v

    def eclairer(self, x, y, k=None):
        """Place la lumière vue à l'écran en (x, y) ; ramenée au bord du disque si elle en sort."""
        n = math.hypot(x, y)
        if n > 1:
            x, y = x / n, y / n
        for c in self.vises(self.cote_lumiere if k is None else k):
            p, q, r, s = self.aides[c].pose
            u, v = p * x - r * y, q * x - s * y    # transposée : l'inverse de la pose
            self.aides[c] = replace(self.aides[c], lumiere=(u + 0.0, -v + 0.0))
        self.actualiser()

    def choisir_rendu(self, nom):
        self._changer(self.cote_lumiere, rendu_rti=nom)
        self.actualiser()

    def doser(self, force):
        self._changer(self.cote_lumiere, force=force)
        self.actualiser()

    def montree(self, k):
        """Ce que le rendu lit du côté `k` : l'image, ou le RTI sous sa lumière."""
        image, a = self.images[k], self.aides[k]
        if isinstance(image, rti.Rti):
            return image.eclairer(a.lumiere, a.rendu_rti, a.force)
        return image

    def affiner(self):
        """Refait sans approximation ce qui a été rendu pendant un mouvement."""
        self._repos.stop()
        self._exact, self._tampon = True, None
        self.update()
        self._signaler()    # la valeur sous le pointeur attendait le rendu exact

    # géométrie, en pixels physiques
    def taille(self):
        d = self.devicePixelRatioF()
        return math.floor(self.width() * d + .5), math.floor(self.height() * d + .5)

    def coupe(self):
        """Colonne qui sépare les deux côtés ; rangée quand le rideau est couché."""
        L, H = self.taille()
        return L >> 1 if self.mode == COTE else math.floor((H if self.couche else L) * self.coupure + .5)

    @property
    def couche(self):
        """Rideau à ligne horizontale : le côté 0 en haut, le côté 1 en bas."""
        return self.mode == RIDEAU and self.horizontal

    def volet(self, k):
        """(x, largeur) du volet où l'image est centrée ; colonnes [s0, s1) du tampon qu'elle occupe."""
        L = self.taille()[0]
        if not self.mode or self.mode in SUPERPOSES or self.couche:
            return 0, L, 0, L + 1    # une colonne de plus couvre les arrondis
        m = self.coupe()
        if self.mode == RIDEAU:
            return (0, L, 0, m) if k == 0 else (0, L, m, L + 1)
        return (0, m - 1, 0, m - 1) if k == 0 else (m + 1, L - m - 1, m + 1, L + 1)

    def bande(self, k):
        """Rangées [r0, r1) du tampon qu'occupe le côté `k`."""
        H = self.taille()[1]
        if not self.couche:
            return 0, H + 1    # une rangée de plus couvre les arrondis
        return (0, self.coupe()) if k == 0 else (self.coupe(), H + 1)

    def cote_sous(self, pos):
        if self.mode in SUPERPOSES:
            return self.actif
        return int(bool(self.mode) and self.pixel_ecran(pos)[1 if self.couche else 0] >= self.coupe())

    # recalage
    def _paire(self):
        if not self.mode or None in self.images:
            return None
        return self._cle_image(0), self._cle_image(1)

    def _brut(self, k):
        return self.recalages.get(self._paire(), (SANS_RECALAGE,) * 2)[k]

    def recalage(self, k):
        """(dx, dy, angle) employé et affiché pour le côté `k`, ou None. Sans rotation, le décalage est entier."""
        dx, dy, angle = self._brut(k)
        if not angle:
            dx, dy = math.floor(dx + .5), math.floor(dy + .5)
        return (dx, dy, angle) if dx or dy or angle else None

    @property
    def cale(self):
        """Les deux côtés sont liés au pixel."""
        return self._paire() is not None and (self.recalant or any(self.recalage(k) for k in (0, 1)))

    def _sans_sauter(self, action, zoom=True):
        """Une action qui cale ou décale la paire : le côté actif garde sa place, et son zoom si `zoom`."""
        k, image = self.actif, self.image
        if image is None:
            action()
            return
        avant, z, (cx, cy) = self.cale, self.zoom(k), self.centre(k)
        vue = self._cadrage()
        action()
        if self.cale == avant or self.images[k] is not image:
            return
        if zoom and self.ajuste and self.zoom(k) != z:
            self.ajuste, self._zoom = False, z
        if not self.ajuste:
            self._poser_centre(cx, cy, k)
        if self.cale:
            self._avant_cale = self._paire(), vue, self._cadrage()
        elif self._avant_cale and self._avant_cale[::2] == (self._paire(), vue):    # rien n'a bougé entre-temps
            self.ajuste, self._zoom, self._fx, self._fy, _ = self._avant_cale[1]

    def _cadrage(self):
        return self.ajuste, self._zoom, self._fx, self._fy, self._pose_commune

    def recaler(self, actif):
        """Ouvre ou ferme l'outil ; le recalage reste."""
        if actif == self.recalant or actif and not self.mode:
            return
        self._sans_sauter(lambda: setattr(self, 'recalant', actif))
        self._curseur()
        self.actualiser()

    @property
    def deplacable(self):
        """Vrai si l'outil peut déplacer l'image du côté actif."""
        return self.recalant and self._paire() is not None

    def recalage_vu(self):
        """(x, y, angle) du côté actif dans le sens de l'écran : x vers la droite, y vers le bas, sens horaire."""
        dx, dy, angle = self.recalage(self.actif) or SANS_RECALAGE
        pose = self.aides[self.actif].pose
        return *appliquer(pose, dx, dy), angle * _sens(pose)

    def _ecrire_recalage(self, k, dx, dy, angle):
        paire = self._paire()
        w, h = self.images[k].largeur, self.images[k].hauteur
        cotes = list(self.recalages.get(paire, (SANS_RECALAGE,) * 2))
        cotes[k] = min(max(dx, -w), w), min(max(dy, -h), h), angle
        self._sans_sauter(lambda: self.recalages.__setitem__(paire, tuple(cotes)))
        self.actualiser()

    def _effacer_recalage(self, cotes):
        paire = self._paire()
        if paire not in self.recalages:
            return
        reste = tuple(SANS_RECALAGE if k in cotes else r for k, r in enumerate(self.recalages[paire]))
        self._sans_sauter(lambda: self.recalages.__setitem__(paire, reste))

    def annuler_recalage(self):
        self._effacer_recalage((0, 1))
        self.actualiser()

    def decaler(self, x, y, entier=False):
        """Déplace la seule image du côté actif de (x, y) de ses pixels, dans le sens de l'écran. entier : depuis le
        décalage affiché (flèches) ; sinon depuis la valeur brute, que le glisser accumule."""
        if self._paire() is None:
            return
        k = self.actif
        dx, dy, angle = (self.recalage(k) or SANS_RECALAGE) if entier else self._brut(k)
        u, v = appliquer(transposee(self.aides[k].pose), x, y)
        self._ecrire_recalage(k, dx + u, dy + v, angle)

    def pivoter(self, pas):
        """Tourne l'image du côté actif de `pas` centièmes de degré, dans le sens horaire de l'écran : le
        point au centre de la vue y reste."""
        if self._paire() is None:
            return
        k = self.actif
        dx, dy, angle = self.recalage(k) or SANS_RECALAGE
        nouveau = min(max(angle + pas * _sens(self.aides[k].pose), -ANGLE_MAXI), ANGLE_MAXI)
        (cx, cy), (w, h) = self.centre(k), self.dims(k)
        x, y = appliquer(transposee(self.aides[k].pose), cx - w / 2, cy - h / 2)
        u, v = _tourne(x - dx, y - dy, nouveau - angle)
        self._ecrire_recalage(k, x - u, y - v, nouveau)

    def _recale(self, k, u, v):
        """Point du repère tourné, de l'image non recalée vers l'image recalée."""
        r = self.recalage(k)
        if r is None:
            return u, v
        (w, h), pose = self.dims(k), self.aides[k].pose
        x, y = _tourne(*appliquer(transposee(pose), u - w / 2, v - h / 2), r[2])
        x, y = appliquer(pose, x + r[0], y + r[1])
        return x + w / 2, y + h / 2

    def _derecale(self, k, u, v):
        """L'inverse de _recale."""
        r = self.recalage(k)
        if r is None:
            return u, v
        (w, h), pose = self.dims(k), self.aides[k].pose
        x, y = appliquer(transposee(pose), u - w / 2, v - h / 2)
        x, y = appliquer(pose, *_tourne(x - r[0], y - r[1], -r[2]))
        return x + w / 2, y + h / 2

    def _coins(self, k):
        """Les quatre coins de l'image recalée, dans le repère tourné."""
        w, h = self.dims(k)
        return [self._recale(k, u, v) for u, v in ((0, 0), (w, 0), (0, h), (w, h))]

    def dims(self, k=None):
        """Taille de l'image telle qu'affichée, quarts de tour compris."""
        k = self.ref if k is None else k
        return self._tournee(k, self.aides[k].pose)

    def _tournee(self, k, pose):
        w, h = self.images[k].largeur, self.images[k].hauteur
        return (w, h) if pose[0] else (h, w)

    def zoom_ajuste(self, k=None):
        k = self.ref if k is None else k
        return min(self._zoom_entier(c) for c in ((0, 1) if self.cale else (k,)))

    def _zoom_entier(self, k):
        (w, h), L, H = self.dims(k), self.volet(k)[1], self.taille()[1]
        marge = MARGE * self.devicePixelRatioF()
        if self.images[k].vectoriel:    # un dessin s'agrandit jusqu'à la fenêtre, sans rien perdre
            return max(min((L - marge) / w, (H - marge) / h), 1 / max(w, h))
        return zoom_entier(w, h, L, H, marge)

    def cible(self, pose):
        """Le plus grand affichage d'une image entière sous la pose `pose` : la vue sur tout son écran."""
        d, (L, H), ecran = self.devicePixelRatioF(), self.taille(), self.screen()
        if ecran is not None:
            taille = ecran.geometry().size()
            L, H = max(L, math.ceil(taille.width() * d)), max(H, math.ceil(taille.height() * d))
        return Cible(L, H, MARGE * d, not pose[0])

    def zoom(self, k=None):
        return self.zoom_ajuste(k) if self.ajuste else self._zoom

    def centre(self, k=None):
        """Centre dans le repère tourné de l'image du côté `k` : même position relative des deux côtés ; calés,
        même écart en pixels."""
        k = self.ref if k is None else k
        (w, h), (ex, ey) = self.dims(k), self._appoint(k)
        if self.ajuste:
            return w / 2 + ex, h / 2 + ey
        W, H = self._tournee(0 if self.cale else k, self._pose_commune)
        return w / 2 + ex + self._fx * W, h / 2 + ey + self._fy * H

    def _appoint(self, k):
        """Calés, de tailles différentes : les centres coïncident à un demi-pixel près, pour que l'écart entre les
        deux grilles de pixels soit entier et reste le même pendant le défilement."""
        if not self.cale:
            return 0, 0
        return tuple((a - b) // 2 - (a - b) / 2 for a, b in zip(self.dims(k), self.dims(0), strict=True))

    def origine(self, k=None):
        """Pixel physique entier où tombe le coin haut gauche de l'image."""
        k = self.ref if k is None else k
        (x, L, _, _), H, z, (cx, cy) = self.volet(k), self.taille()[1], self.zoom(k), self.centre(k)
        # le millionième absorbe l'arrondi du passage d'une image à l'autre quand le bord tombe juste
        return x + math.floor(L / 2 - z * cx + .5 + 1e-6), math.floor(H / 2 - z * cy + .5 + 1e-6)

    def affine(self, k=None):
        """Bande du côté `k` vers son image : X = a0 x + a1 y + a2, Y = a3 x + a4 y + a5."""
        k = self.ref if k is None else k
        ox, oy = self.origine(k)
        return self._affine(k, self.zoom(k), ox - self.volet(k)[2], oy - self.bande(k)[0])

    def _affine(self, k, z, ox, oy):
        """Tampon vers image au zoom `z`, le coin de l'image tournée tombant en (ox, oy)."""
        image, i = self.images[k], 1 / z
        p, q, r, s = self.aides[k].pose
        tx = image.largeur if p + r < 0 else 0
        ty = image.hauteur if q + s < 0 else 0
        a = [p * i, r * i, tx - (p * ox + r * oy) * i, q * i, s * i, ty - (q * ox + s * oy) * i]
        recalage = self.recalage(k)
        if recalage is None:
            return a
        dx, dy, angle = recalage
        if not angle:
            a[2] -= dx
            a[5] -= dy
            return a
        cx, cy = image.largeur / 2, image.hauteur / 2
        (a0, a3), (a1, a4) = _tourne(a[0], a[3], -angle), _tourne(a[1], a[4], -angle)
        x, y = _tourne(a[2] - cx - dx, a[5] - cy - dy, -angle)
        return [a0, a1, cx + x, a3, a4, cy + y]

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
        bx, by = bx - self.volet(k)[2], by - self.bande(k)[0]
        a = self.affine(k)
        return a[0] * (bx + .5) + a[1] * (by + .5) + a[2], a[3] * (bx + .5) + a[4] * (by + .5) + a[5]

    def vers_vue(self, X, Y, k=None):
        """Point de l'image vers le repère tourné."""
        k = self.ref if k is None else k
        u, v = appliquer(self.aides[k].pose, X - self.images[k].largeur / 2, Y - self.images[k].hauteur / 2)
        w, h = self.dims(k)
        return self._recale(k, u + w / 2, v + h / 2)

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
    def montrer(self, image, k=None):
        """Zoom, position et réglages sont conservés ; `reinitialiser` les oublie."""
        k = self.actif if k is None else k
        self._remplacer(k, image, '', None)
        if isinstance(image, zones.ImageZones) or image is not None and image.vectoriel:
            image.lecteur = self.lecteur
        self.actualiser()

    def vider(self, message='', k=None, hors=None):
        k = self.actif if k is None else k
        self._remplacer(k, None, message, hors)
        self.actualiser()

    def _remplacer(self, k, image, message, hors):
        def poser():
            self.images[k], self.messages[k], self.hors[k] = image, message, hors
        # l'autre côté change : une paire qui se cale ou se décale ne déplace pas le côté actif
        if k == self.actif:
            poser()
        else:
            self._sans_sauter(poser, zoom=False)

    def comparer(self, mode=COTE):
        """Ouvre le côté droit, vide, et l'active."""
        self.mode, self.actif, self.coupure = mode, 1, .5
        self._avant, self.recalant = COTE, False
        self.rognage.actif = False
        self._curseur()
        self.images[1], self.messages[1], self.hors[1] = None, '', None
        self.aides[1], self.lie = self.aides[0], True
        self.actualiser()

    def seul(self):
        """Ferme la comparaison : l'image du côté actif reste, avec ses réglages, là où elle est."""
        k = self.actif
        if self.images[k] is not None:
            z, (cx, cy), (w, h) = self.zoom(k), self.centre(k), self.dims(k)
            # sans son recalage, au même zoom, le point au centre de la vue y reste
            if self.recalage(k) or self.ajuste and self.cale and z != self._zoom_entier(k):
                self.ajuste, self._zoom = False, z
                cx, cy = self._derecale(k, cx, cy)
            if not self.ajuste:
                self._fx, self._fy = cx / w - .5, cy / h - .5
        self.recalant = False
        self._curseur()
        self._pose_commune = self.aides[k].pose
        self.aides, self.lie = [self.aides[k]] * 2, True
        self.images, self.messages = [self.images[k], None], [self.messages[k], '']
        self.hors = [self.hors[k], None]
        self.mode, self.actif = '', 0
        self.actualiser()

    def disposer(self, mode):
        self.mode = mode
        self.actualiser()

    def superposer(self, mode):
        """Bascule ou différence : entre dans ce mode, ou revient à la disposition d'avant s'il y est."""
        if not self.mode:
            return
        if self.mode == mode:
            self.disposer(self._avant)
            return
        if self.mode not in SUPERPOSES:
            self._avant = self.mode
        self.disposer(mode)

    def basculer_images(self):
        """L'autre image, à la même place."""
        if self.mode:
            if self.mode != BASCULE:
                self.superposer(BASCULE)
            self.activer(1 - self.actif)

    def amplifier(self, sens):
        i = FACTEURS.index(self.facteur) + sens
        self.facteur = FACTEURS[min(max(i, 0), len(FACTEURS) - 1)]
        self.actualiser()

    def refus_difference(self):
        """Cause qui empêche la différence des deux images, ou ''."""
        if self.mode != DIFFERENCE or None in self.images:
            return ''
        (w, h), (W, H) = self.dims(0), self.dims(1)
        if (w, h) != (W, H) and not self.cale:
            return textes.DIFF_TAILLES.format(w, h, W, H)
        # deux étalements différents : une même valeur aurait deux codes
        a, b = (i.origine.echelle if i.origine else (0.0, 1.0) for i in self.images)
        return '' if a == b or a is None or b is None else textes.DIFF_ETALEMENTS

    def coucher(self, horizontal):
        """Rideau : ligne horizontale ou verticale, à la même place relative."""
        self.horizontal = horizontal
        self.actualiser()

    def tirer(self, coupure):
        self.coupure = min(max(coupure, COUPE_MINI), 1 - COUPE_MINI)
        self.actualiser()

    def activer(self, k):
        if not self.mode or k == self.actif:
            return
        self.actif = k
        self.actif_change.emit()
        self.actualiser()

    def reinitialiser(self):
        """Image entière, sans rotation ni réglage."""
        self.ajuste, self._pose_commune = True, DROIT
        self.aides = [a.sans_reglage() for a in self.aides]

    def tout(self):
        self.ajuste = True
        self.actualiser()

    def _placer(self, zoom, cx, cy, k=None):
        """(cx, cy) : centre dans les pixels du côté `k`."""
        k = self.ref if k is None else k
        (w, h), coins = self.dims(k), self._coins(k)
        xs, ys = zip((0.0, 0.0), (float(w), float(h)), *coins, strict=True)    # ce qu'un recalage sort du cadre
        self.ajuste = False
        self._zoom = 1.0 if abs(zoom - 1) < 1e-9 else zoom
        self._poser_centre(min(max(cx, min(xs)), max(xs)), min(max(cy, min(ys)), max(ys)), k)
        self.actualiser()

    def _poser_centre(self, cx, cy, k):
        (w, h), (ex, ey) = self.dims(k), self._appoint(k)
        W, H = self._tournee(0 if self.cale else k, self._pose_commune)
        self._fx, self._fy = (cx - w / 2 - ex) / W, (cy - h / 2 - ey) / H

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
        maxi = ZOOM_MAXI * (max(1.0, self.zoom_ajuste(k)) if self.images[k].vectoriel else 1)
        z = min(max(self.zoom(k) * facteur, self.zoom_ajuste(k) / 4), maxi)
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
    def _modifie_en(self, k):
        a = self.aides[k]
        f = a.filtres
        return (self.recalage(k) is not None or a.pose != DROIT or a.reglages != rendu.NEUTRE or f.local > 0
                or f.canal is not None or f.couleurs is not None and f.couleurs.matrice is not None
                or isinstance(self.images[k], rti.Rti) and (a.lumiere != FACE or a.rendu_rti != rti.NATUREL))

    @property
    def modifie(self):
        return self.mode == DIFFERENCE or any(map(self._modifie_en, self.cotes()))

    @property
    def retablissable(self):
        return self.mode == DIFFERENCE or any(self._modifie_en(k) for k in self.cotes() if k in self.vises())

    def tourner(self, t):
        """t : DROITE, GAUCHE, MIROIR_H ou MIROIR_V, par rapport à l'écran."""
        for c in self.vises():
            a = self.aides[c]
            h, v = a.miroirs
            if t == MIROIR_H:
                miroirs = not h, v
            elif t == MIROIR_V:
                miroirs = h, not v
            else:    # après un quart de tour, le retournement horizontal est devenu vertical
                miroirs = v, h
            self.aides[c] = replace(a, pose=composer(t, a.pose), miroirs=miroirs)
        if self.lie:    # les deux côtés tournent : le point au centre de la fenêtre y reste
            self._tourner_position(t)
        self.actualiser()

    def _tourner_position(self, t):
        self._fx, self._fy = appliquer(t, self._fx, self._fy)
        self._pose_commune = composer(t, self._pose_commune)

    def porter(self, pose):
        """Un enregistrement sur l'original écrit `pose` : retient les côtés qui la montrent."""
        self.aides = [replace(a, porte=a.miroirs if pose != DROIT and a.pose == pose else None) for a in self.aides]

    def au_repos(self, cotes, pose, reglages):
        """La pose et les tons viennent d'être écrits dans le fichier que montrent ces côtés. Il reste à l'écran
        l'écart exact : la pose courante composée avec l'inverse de la pose écrite. Des tons écrits reviennent au
        neutre, même changés depuis : l'ordre des calculs ne permet pas d'exprimer l'écart. Un côté remis à zéro
        depuis le lancement, et non retouché, montre déjà le fichier tel qu'il est."""
        tournes = set()
        for k in cotes:
            a = self.aides[k]
            if pose != DROIT and (a.porte is not None or a.pose != DROIT):
                reste = composer(a.pose, transposee(pose))
                miroirs = (False, False) if reste == DROIT else a.miroirs
                if a.porte is not None:
                    h, v = a.porte if reste[0] else a.porte[::-1]    # un quart de tour les échange
                    miroirs = a.miroirs[0] ^ h, a.miroirs[1] ^ v
                a = replace(a, pose=reste, miroirs=miroirs)
                tournes.add(k)
            if reglages is not None:
                a = replace(a, reglages=rendu.NEUTRE)
            self.aides[k] = replace(a, porte=None)
        if tournes.issuperset(self.cotes()):
            self._pose_commune = composer(self._pose_commune, transposee(pose))

    def regler(self, **valeurs):
        for c in self.vises():
            self.aides[c] = replace(self.aides[c], reglages=replace(self.aides[c].reglages, **valeurs))
        self.actualiser()

    def retablir(self):
        self._effacer_recalage(self.vises())
        for c in self.vises():
            if self.images[c] is not None:
                self.traits.pop(self._cle_image(c), None)
                self.figees.pop(self._cle_image(c), None)
            self.aides[c] = self.aides[c].sans_reglage()
        if self.mode in SUPERPOSES:
            self.mode = self._avant
        if self.lie:
            self._tourner_position(transposee(self._pose_commune))
        self.actualiser()

    # outils d'analyse
    def _filtrer(self, **valeurs):
        for c in self.vises():
            self.aides[c] = replace(self.aides[c], filtres=replace(self.aides[c].filtres, **valeurs))
        self.actualiser()

    def decorreler(self, active):
        """Couleurs décorrélées, mesurées au prochain dessin sur la partie visible du côté actif (liés), puis
        figées. Appelée de nouveau : nouvelle mesure."""
        if active:
            self._filtrer(couleurs=Mesure(), canal=None)
        else:
            self._filtrer(couleurs=None)

    def contraster(self, dosage):
        self._filtrer(local=dosage)

    def isoler(self, canal):
        """canal : 0, 1, 2, ou None. Un canal seul n'a pas de couleurs à décorréler."""
        if canal is None:
            self._filtrer(canal=None)
        elif not any(i is not None and i.origine and i.origine.converti for i in map(self.images.__getitem__,
                                                                                    self.vises())):
            self._filtrer(canal=canal, couleurs=None)

    # règle
    def mesurer(self, active):
        for c in self.vises():
            if not active and self.images[c] is not None:
                self.traits.pop(self._cle_image(c), None)
            self.aides[c] = replace(self.aides[c], regle=active)
        self.update()
        self.change.emit()

    def _cle_image(self, k):
        i = self.images[k]
        return i.chemin, i.largeur, i.hauteur, i.signature

    def points(self, k=None):
        """Points posés sur l'image du côté `k`, si la règle y est : au plus deux, en pixels de l'image."""
        k = self.actif if k is None else k
        if self.images[k] is None or not self.aides[k].regle:
            return []
        return self.traits.get(self._cle_image(k), [])

    def poser_point(self, pos, k):
        """Point au centre du pixel visé ; un troisième commence un nouveau trait."""
        if self.pixel_sous(pos) is None:
            return
        X, Y = self.point_image(pos, k)
        point = math.floor(X) + .5, math.floor(Y) + .5
        points = self.points(k)
        if points[-1:] == [point]:
            return
        self.traits[self._cle_image(k)] = [point] if len(points) == 2 else [*points, point]
        self.update()
        self.change.emit()

    def etalonnage(self, k=None):
        """mm par pixel du fichier pour l'image du côté `k`, ou None."""
        k = self.actif if k is None else k
        return None if self.images[k] is None else self.etalons.get(self._cle_image(k))

    def etalonner(self, mm):
        """Le trait du côté actif mesure `mm` ; vaut pour cette image seulement."""
        points = self.points()
        if len(points) == 2 and mm > 0:
            self.etalons[self._cle_image(self.actif)] = mm / math.dist(*points)
            self.update()
            self.change.emit()

    def _place(self, point, k):
        """Point de l'image vers le tampon de la fenêtre."""
        (ox, oy), z, (u, v) = self.origine(k), self.zoom(k), self.vers_vue(*point, k)
        return ox + z * u, oy + z * v

    # loupe
    def louper(self, active):
        if active != self.loupe:
            self.loupe = active
            self.update()

    def composer_loupe(self):
        """(tampon au 1:1 autour du pixel sous le pointeur, zone attendue) ; None sans image sous le pointeur."""
        if not self.loupe or self.pointeur is None:
            return None
        k = self.cote_sous(self.pointeur)
        if self.images[k] is None or self.refus_difference():
            return None
        u, v = self.point_vue(self.pointeur, k)
        ox, oy = COTE_LOUPE // 2 - math.floor(u), COTE_LOUPE // 2 - math.floor(v)
        cotes = (0, 1) if self.mode == DIFFERENCE else (k,)
        if any(self.images[c] is None for c in cotes):
            return None
        if any((self.recalage(c) or SANS_RECALAGE)[2] for c in cotes):
            # grilles non parallèles : le pointeur lui-même au centre, pour y montrer le pixel que lit la pipette
            ox, oy = COTE_LOUPE / 2 - u, COTE_LOUPE / 2 - v
        # ce que la fenêtre montre reste dit par `etat` : la loupe le rend ensuite
        avant = [getattr(i, 'etat', None) for i in self.images]
        if self.mode == DIFFERENCE:
            cx, cy = self.centre(k)
            def autour(c):    # calés et de tailles différentes, chaque côté a son repère
                x, y = self.centre(c)
                return self._affine(c, 1.0, ox - math.floor(x - cx + .5), oy - math.floor(y - cy + .5))
            tampon = self._differer(COTE_LOUPE, COTE_LOUPE, autour)[0]
        else:
            a = self.aides[k]
            tampon = rendu.rendre(self.montree(k), self.ecran, self._affine(k, 1.0, ox, oy), COTE_LOUPE, COTE_LOUPE,
                                  self.fond, a.reglages, a.ecretage, a.filtres)
        attente = False
        for image, etat in zip(self.images, avant, strict=True):
            if etat is not None:
                attente |= image.etat[0]
                image.etat = etat
        return tampon, attente

    def _differer(self, largeur, hauteur, affine, vite=False, cran=0):
        """(tampon de la différence, vrai si l'un des côtés est calculé en réduction)."""
        images = [self.montree(c) for c in (self.actif, 1 - self.actif)]
        cotes = [(image, affine(c), self.aides[c].reglages, self.aides[c].filtres)
                 for image, c in zip(images, (self.actif, 1 - self.actif), strict=True)]
        tampon = rendu.differer(cotes, self.ecran, largeur, hauteur, self.fond, self.facteur, vite, cran)
        return tampon, any(getattr(i, 'approche', False) or rendu.a_demi(i, vite, cran, c[3], c[1])
                           for i, c in zip(images, cotes, strict=True))

    def ecreter(self, actif):
        self._changer(ecretage=actif)
        self.actualiser()

    @property
    def ecretees(self):
        """Vrai si un côté montre ses zones écrêtées."""
        return any(self.aides[k].ecretage for k in self.cotes())

    def quadriller(self, active=None, colonnes=None, rangees=None):
        valeurs = {} if active is None else {'grille': active}
        for nom, n in (('colonnes', colonnes), ('rangees', rangees)):
            if n:
                valeurs[nom] = min(max(n, 1), GRILLE_MAXI)
        self._changer(**valeurs)
        self.update()
        self.change.emit()

    def changer_ecran(self, ecran):
        self.ecran = ecran
        self.actualiser()

    def changer_fond(self, fond):
        self.fond = fond
        self.actualiser()

    def actualiser(self):
        """Tout redessiner après un changement d'état."""
        self._tampon, self._exact, self._approche = None, False, False
        self._suivre()
        self.update()
        self.change.emit()
        self._signaler()

    # survol
    def lire(self, pos):
        """Valeur lue dans le fichier et couleur affichée sous `pos`, dans la vue survolée."""
        p = self.pixel_sous(pos)
        if p is None or self.refus_difference():
            return None
        k = self.cote_sous(pos)
        image = self.images[k]
        valeurs = self.montree(k).valeur(*p)
        if valeurs is None:    # pas encore lu : aucune valeur approchée
            return None
        calcule = isinstance(image, rti.Rti)
        bx, by = self.pixel_ecran(pos)
        bx, by = bx - self.volet(k)[2], by - self.bande(k)[0]
        tampon = self.composer()[k]
        if self._approche:    # aucune valeur tirée d'un rendu allégé : voir _signaler
            return None
        if tampon is None or not (0 <= by < tampon.shape[0] and 0 <= bx < tampon.shape[1]):
            return None
        x, y = image.coordonnees_fichier(*p)
        return {'x': x, 'y': y, 'valeurs': valeurs, 'couleur': int(tampon[by, bx]) & 0xffffff,
                'appareil': bool(image.apercu_appareil),
                'calcule': calcule, 'noms': image.origine.noms if image.origine else ()}

    def _signaler(self):
        lu = None if self.pointeur is None else self.lire(self.pointeur)
        # pendant un mouvement, le relevé garde sa dernière valeur exacte : les gestes laissent le même pixel sous
        # le pointeur, et `affiner` le relit
        if lu is not None or self.pointeur is None or not self._approche:
            self.survol.emit(lu)

    # dessin
    def composer(self):
        """Un tampon par côté (None sans image) : chaque pixel de la fenêtre n'est calculé qu'une fois."""
        cle = tuple((self.volet(k), self.bande(k)) for k in self.cotes())
        if self._tampon is None or self._cle != cle:
            if self._cle != cle:    # un mouvement après le repos redevient approchable
                self._exact = False
            self._cle = cle
            self._tampon, approche = self._chronometrer(vite=not self._exact)
            self._approche = approche
            if approche:
                self._repos.start()
            else:
                self._repos.stop()
            etats = [getattr(i, 'etat', None) for i in self.images]
            if etats != self._etats:
                self._etats = etats
                self.lecture_change.emit()
            mesures = [None if m is None else (m, m.grise, m.figee, m.matrice is None)
                       for m in (a.filtres.couleurs for a in self.aides)]
            if mesures != self._mesures:
                self._mesures = mesures
                QTimer.singleShot(0, self.mesure.emit)    # hors du dessin
        return self._tampon

    def _chronometrer(self, vite):
        """_calculer ; en mouvement, au cran de finesse que la durée des rendus précédents demande."""
        cotes = [k for k in self.montres() if self.images[k] is not None]
        # une mesure des couleurs décorrélées rend ce dessin exact : sa durée ne dit rien du mouvement
        if not vite or not cotes or any(self.aides[k].filtres.a_mesurer for k in cotes):
            return self._calculer(vite)
        cle = all(self.zoom(k) > .9999 for k in cotes), self.mode, *(self._nature(k) for k in cotes)
        cran = self.finesse.cran(cle)
        debut = self.finesse.horloge()
        resultat = self._calculer(vite, cran)
        self.finesse.noter(cle, (self.finesse.horloge() - debut) * 1000)
        return resultat

    def _nature(self, k):
        """Ce qui, hors zoom, place et valeurs des réglages, fait la durée d'un rendu du côté `k`."""
        image, a = self.images[k], self.aides[k]
        return (type(image), image.largeur, image.hauteur, a.reglages != rendu.NEUTRE, a.ecretage,
                bool(a.filtres.local), a.filtres.couleurs is not None, a.rendu_rti, bool(self._brut(k)[2]))

    def _calculer(self, vite, cran=0):
        """(tampons des côtés, vrai si l'un est approché)."""
        tampons, approche = [None] * len(self.cotes()), False
        # le côté actif d'abord : liés, c'est sur lui que se mesurent les couleurs décorrélées
        for k in sorted(self.montres(), key=lambda c: c != self.actif):
            image, (_, _, s0, s1), (r0, r1), a = self.montree(k), self.volet(k), self.bande(k), self.aides[k]
            if self.mode == DIFFERENCE:
                if None not in self.images and not self.refus_difference():
                    tampons[k], reduit = self._differer(s1 - s0, r1 - r0, self.affine, vite, cran)
                    approche |= reduit
            elif image is not None:
                tampons[k] = rendu.rendre(image, self.ecran, self.affine(k), s1 - s0, r1 - r0, self.fond,
                                          a.reglages, a.ecretage, a.filtres, vite, cran)
                approche |= rendu.a_demi(image, vite, cran, a.filtres, self.affine(k))
            approche |= getattr(image, 'approche', False)
        return tampons, approche

    def rect_cote(self, k):
        """Bande du côté `k`, en pixels logiques."""
        d = self.devicePixelRatioF()
        (_, _, s0, s1), (r0, r1) = self.volet(k), self.bande(k)
        haut = (r0 - self._frac[1]) / d if r0 else 0.0
        bas = (r1 - self._frac[1]) / d if r1 <= self.taille()[1] else self.height()
        return QRectF((s0 - self._frac[0]) / d, haut, (s1 - s0) / d, bas - haut)

    def paintEvent(self, _):
        p = QPainter(self)
        t = p.deviceTransform()
        self._frac = (t.dx() - math.floor(t.dx() + .5), t.dy() - math.floor(t.dy() + .5))
        self._peindre(p, self.composer(), self._frac, outils=True)

    def _peindre(self, p, tampons, frac, outils=False):
        """frac : décalage de la surface peinte par rapport à la grille physique. Rend les rectangles, en pixels
        physiques, de ce qui peut dépasser de l'image (longueur de la règle, loupe). outils : le cadre de rognage,
        qui n'est que de l'interface."""
        d = self.devicePixelRatioF()
        fond = QColor(self.fond, self.fond, self.fond)
        depasse = []
        for k in self.montres():
            tampon = tampons[k]
            if tampon is None:
                zone = self.rect_cote(k) if self.mode else QRectF(self.rect())
                p.fillRect(zone, fond)
                message = self.messages[k] or self.messages[1 - k if self.mode == DIFFERENCE else k]
                if message or self.refus_difference():
                    dessin.dire(p, message or self.refus_difference(), zone.toRect())
                continue
            h, w = tampon.shape
            image = QImage(tampon.data, w, h, 4 * w, QImage.Format_RGB32)
            image.setDevicePixelRatio(d)
            p.drawImage(QPointF((self.volet(k)[2] - frac[0]) / d, (self.bande(k)[0] - frac[1]) / d), image)
        if self.mode == COTE:
            x = (self.coupe() - 1 - frac[0]) / d
            p.fillRect(QRectF(x, 0, 2 / d, self.height()), QColor(TRAIT))
        for k in self.montres():
            if self.images[k] is None:
                continue
            (_, _, s0, s1), (r0, r1) = self.volet(k), self.bande(k)
            zone = QRectF(s0, r0, s1 - s0, r1 - r0)
            if self.aides[k].grille:
                if (self.recalage(k) or SANS_RECALAGE)[2]:
                    dessin.grille_tournee(p, self.traits_grille(k), zone, d, frac)
                else:
                    dessin.grille(p, *self.lignes_grille(k), zone, d, frac)
            self._dessiner_pipette(p, k, zone, frac)
            depasse.append(self._dessiner_regle(p, k, zone, frac))
        if outils:
            self.rognage.peindre(p, frac)
        depasse.append(self._dessiner_loupe(p, frac))
        return [r for r in depasse if r is not None]

    def _dessiner_pipette(self, p, k, zone, frac):
        visee = self.visee()
        if visee is None or visee[0] != k:
            return
        x0, y0, x1, y1 = self.zone_visee(*visee)
        xs, ys = zip(*(self._place((x, y), k) for x in (x0, x1) for y in (y0, y1)), strict=True)
        rectangle = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
        dessin.zone(p, rectangle, zone, self.devicePixelRatioF(), frac)

    def _dessiner_regle(self, p, k, zone, frac):
        points = self.points(k)
        if not points:
            return None
        places = [self._place(point, k) for point in points]
        fin = places[-1]
        longueur = math.dist(points[0], points[-1])
        if len(points) == 1 and self.pointeur is not None and self.pixel_sous(self.pointeur) is not None \
                and self.cote_sous(self.pointeur) == k:    # le trait suit le pointeur jusqu'au second point
            X, Y = self.point_image(self.pointeur, k)
            vise = math.floor(X) + .5, math.floor(Y) + .5
            fin, longueur = self._place(vise, k), math.dist(points[0], vise)
        texte = textes.longueur(longueur, self.etalonnage(k)) if longueur else ''
        return dessin.regle(p, places[0], fin, texte, zone, self.devicePixelRatioF(), frac)

    def _dessiner_loupe(self, p, frac):
        loupe = self.composer_loupe()
        if loupe is None:
            return None
        tampon, attente = loupe
        d = self.devicePixelRatioF()
        bx, by = self.pixel_ecran(self.pointeur)
        x, y = bx - COTE_LOUPE // 2, by - COTE_LOUPE // 2
        image = QImage(tampon.data, COTE_LOUPE, COTE_LOUPE, 4 * COTE_LOUPE, QImage.Format_RGB32)
        image.setDevicePixelRatio(d)
        place = QPointF((x - frac[0]) / d, (y - frac[1]) / d)
        p.drawImage(place, image)
        bord = QRectF(place.x(), place.y(), COTE_LOUPE / d, COTE_LOUPE / d)
        p.setPen(QColor('#d0d0d0'))
        p.drawRect(bord.adjusted(-1, -1, 0, 0))
        if attente:
            dessin.dire(p, textes.LECTURE, bord.toRect())
        return QRectF(x - 1, y - 1, COTE_LOUPE + 2, COTE_LOUPE + 2)

    # copie de la vue
    def instantane(self):
        """(QImage, '') de la partie visible des images avec leurs aides, à la définition de l'écran, en sRGB et
        au rendu exact ; (None, cause) quand il n'y a rien à copier ou pas encore. Rien de l'interface."""
        if all(self.images[k] is None for k in self.montres()) or self.refus_difference():
            return None, ''
        if any(getattr(self.images[k], 'apercu', None) for k in self.montres()):
            return None, textes.COPIE_ATTENDRE
        self.composer()    # ce qui se mesure sur l'écran l'est avant de changer d'espace
        L, H = self.taille()
        d = self.devicePixelRatioF()
        ecran, etats = self.ecran, [getattr(i, 'etat', None) for i in self.images]
        self.ecran = rendu.Ecran()    # sans profil : sRGB
        try:
            tampons = self._calculer(vite=False)[0]
            if any(getattr(self.images[k], 'etat', (False,))[0] for k in self.montres() if self.images[k] is not None):
                return None, textes.COPIE_ATTENDRE
            image = QImage(L, H, QImage.Format_RGB32)
            image.setDevicePixelRatio(d)
            image.fill(QColor(self.fond, self.fond, self.fond))
            p = QPainter(image)
            p.setFont(self.font())
            depasse = self._peindre(p, tampons, (0.0, 0.0))
            p.end()
        finally:
            self.ecran = ecran
            for i, etat in zip(self.images, etats, strict=True):
                if etat is not None:
                    i.etat = etat
        cadre = QRect()
        for k in self.montres():
            if self.images[k] is None:
                continue
            (ox, oy), z, (w, h) = self.origine(k), self.zoom(k), self.dims(k)
            (_, _, s0, s1), (r0, r1) = self.volet(k), self.bande(k)
            # pixels dont le centre tombe dans l'image, comme le noyau
            dedans = QRect(ox, oy, math.ceil(w * z - .5), math.ceil(h * z - .5))
            if self.recalage(k):    # la boîte englobante de l'image recalée
                xs, ys = zip(*self._coins(k), strict=True)
                x0, y0 = math.ceil(ox + z * min(xs) - .5), math.ceil(oy + z * min(ys) - .5)
                x1, y1 = math.ceil(ox + z * max(xs) - .5), math.ceil(oy + z * max(ys) - .5)
                dedans = QRect(x0, y0, x1 - x0, y1 - y0)
            cadre |= dedans & QRect(s0, r0, s1 - s0, r1 - r0)
        for r in depasse:
            cadre |= r.toAlignedRect()
        copie = image.copy(cadre & QRect(0, 0, L, H))
        copie.setDevicePixelRatio(1)
        copie.setColorSpace(QColorSpace(QColorSpace.SRgb))
        return copie, ''

    # pipette
    def pipeter(self, active):
        for c in self.vises():
            if not active and self.images[c] is not None:
                self.figees.pop(self._cle_image(c), None)
            self.aides[c] = replace(self.aides[c], pipette=active)
        self._suivre()
        self.update()
        self.change.emit()

    def tailler(self, sens):
        """Côté suivant ou précédent de la zone de la pipette."""
        i = pipette.COTES.index(self.cote_pipette) + sens
        self.cote_pipette = pipette.COTES[min(max(i, 0), len(pipette.COTES) - 1)]
        self.update()
        self.change.emit()

    def zone_visee(self, k, i, j):
        return pipette.zone(i, j, self.cote_pipette, self.images[k].largeur, self.images[k].hauteur)

    def figee(self, k):
        """Pixel figé de l'image du côté `k`, si la pipette y est ; None sinon."""
        if self.images[k] is None or not self.aides[k].pipette:
            return None
        return self.figees.get(self._cle_image(k))

    def visee(self):
        """(côté, i, j) du pixel mesuré : le pixel figé, sinon le dernier survolé ; None sans pipette."""
        for k in sorted(self.montres(), key=lambda c: c != self.actif):
            if self.figee(k) is not None:
                return (k, *self.figee(k))
        if self._suivie is None:
            return None
        k, cle, pixel = self._suivie
        if k not in self.montres() or self.images[k] is None or not self.aides[k].pipette or self._cle_image(k) != cle:
            return None
        return (k, *pixel)

    def _suivre(self):
        """La pipette non figée suit le pointeur ; hors de l'image, le dernier pixel reste."""
        if self.pointeur is None:
            return
        k, pixel = self.cote_sous(self.pointeur), self.pixel_sous(self.pointeur)
        if pixel is None or not self.aides[k].pipette:
            return
        suivie = k, self._cle_image(k), pixel
        if suivie != self._suivie:
            self._suivie = suivie
            if all(self.figee(c) is None for c in self.montres()):
                self.update()
                self.sonde.emit()

    def figer(self, pos, k):
        """Maj + clic : fige la zone sur le pixel visé ; dans la zone figée, la libère."""
        pixel = self.pixel_sous(pos)
        if pixel is None:
            return
        figee = self.figee(k)
        if figee is not None:
            x0, y0, x1, y1 = self.zone_visee(k, *figee)
            if x0 <= pixel[0] < x1 and y0 <= pixel[1] < y1:
                del self.figees[self._cle_image(k)]
                pixel = None
        for c in (0, 1):    # une seule zone figée parmi les images montrées
            if self.images[c] is not None:
                self.figees.pop(self._cle_image(c), None)
        if pixel is not None:
            self.figees[self._cle_image(k)] = pixel
        self.update()
        self.sonde.emit()

    def lignes_grille(self, k=None):
        """Abscisses et ordonnées des traits, en pixels physiques du tampon ; bords compris."""
        k = self.ref if k is None else k
        (ox, oy), z, (w, h), a = self.origine(k), self.zoom(k), self.dims(k), self.aides[k]
        if self.recalage(k):    # sans rotation : la grille suit le décalage
            x, y = self._recale(k, 0, 0)
            ox, oy = ox + z * x, oy + z * y
        def places(o, taille, n):
            return [min(math.floor(o + z * taille * i / n), math.floor(o + z * taille + .5) - 1)
                    for i in range(n + 1)]
        return places(ox, w, a.colonnes), places(oy, h, a.rangees)

    def traits_grille(self, k):
        """Image tournée par le recalage : les traits en segments ((x, y), (x, y)) du tampon."""
        (ox, oy), z, (w, h), a = self.origine(k), self.zoom(k), self.dims(k), self.aides[k]
        traits = [((w * i / a.colonnes, 0), (w * i / a.colonnes, h)) for i in range(a.colonnes + 1)]
        traits += [((0, h * i / a.rangees), (w, h * i / a.rangees)) for i in range(a.rangees + 1)]
        def place(point):
            u, v = self._recale(k, *point)
            return ox + z * u, oy + z * v
        return [(place(a), place(b)) for a, b in traits]

    # souris
    def mousePressEvent(self, e):
        if self.rognage.presser(e):
            return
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
        self.pointeur = e.position()
        if self._eclaire:
            self._viser(e.position())
            return
        if self.rognage.bouger(e):
            if self.loupe:
                self.update()
            self._signaler()
            return
        if self._appui is not None and self.ref is not None:
            if not self._glisse and (e.position() - self._appui).manhattanLength() >= SEUIL_GLISSER:
                self._glisse = True
                self.setCursor(Qt.SizeAllCursor if self.recalant else Qt.ClosedHandCursor)
            if self._glisse:
                delta = (e.position() - self._dernier) * self.devicePixelRatioF()
                self._dernier = e.position()
                if self.deplacable:
                    z = self.zoom(self.actif)
                    self.decaler(delta.x() / z, delta.y() / z)
                else:
                    self.deplacer(delta.x(), delta.y())
                return
        if self.loupe or len(self.points(self.cote_sous(e.position()))) == 1:
            self.update()
        self._suivre()
        self._signaler()

    def _curseur(self):
        """Curseur hors de l'outil « Rogner », qui pose les siens."""
        self.setCursor(Qt.SizeAllCursor if self.recalant else Qt.OpenHandCursor)

    def _viser(self, pos):
        """Ctrl + glisser : la vue sert de disque, centré sur elle."""
        k = self.cote_lumiere
        x, L = self.volet(k)[:2]
        H = self.taille()[1]
        bx, by = self.pixel_ecran(pos)
        rayon = max(min(L, H) / 2, 1)
        self.eclairer(*depuis_disque((bx - x - L / 2) / rayon, (H / 2 - by) / rayon), k)

    def mouseReleaseEvent(self, e):
        pris = self.rognage.relacher(e)
        if pris:
            if pris == 'clic':
                self._cliquer(e)
            return
        if e.button() == Qt.LeftButton and self._eclaire:
            self._eclaire = False
            return
        if e.button() != Qt.LeftButton or self._appui is None:
            return
        self._appui = None
        self._curseur()
        if not self._glisse:
            self._cliquer(e)

    def _cliquer(self, e):
        self.pointeur = e.position()
        k = self.cote_sous(e.position())
        if e.modifiers() & Qt.ShiftModifier and self.aides[k].pipette and self.images[k] is not None:
            self.figer(e.position(), k)
        elif self.aides[k].regle and self.images[k] is not None:    # avec la règle, un clic pose un point
            self.poser_point(e.position(), k)
        else:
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
        self.pointeur = None
        self.survol.emit(None)
        if self.loupe or any(len(self.points(k)) == 1 for k in self.montres()):
            self.update()

    def resizeEvent(self, _):
        self._tampon = None
        self.change.emit()
