"""SVG : dessiné par QtSvg à l'échelle de l'affichage, hors du fil de l'interface.

QtSvg lit les fichiers qu'un dessin désigne : il ne reçoit qu'une réécriture sans référence externe, où un
`href` ne mène qu'à un élément du dessin ou à un PNG ou un JPEG inclus."""
import base64
import binascii
import io
import math
import os
import re
import threading
import zlib
from collections import OrderedDict, deque
from xml.etree import ElementTree
from xml.parsers import expat

import numpy as np
from PIL import Image
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from depoli import couleur, textes
from depoli.lecture import memoire
from depoli.lecture.charge import Charge, Source, preparer_couleur
from depoli.lecture.erreurs import Illisible, verifier

EXTENSIONS = ('.svg', '.svgz')
SVG, XLINK, XML = 'http://www.w3.org/2000/svg', 'http://www.w3.org/1999/xlink', 'http://www.w3.org/XML/1998/namespace'
OCTETS_MAXI = 32 << 20          # décompressé
ELEMENTS_MAXI = 200_000
PROFONDEUR_MAXI = 200
DESSINES_MAXI = 1_000_000       # éléments une fois les `use` développés
INCLUS_MAXI = 64_000_000        # pixels des images incluses, ensemble
COTE_MAXI = 100_000             # dimensions déclarées
FOND = 2048                     # plus grand côté du dessin gardé en entier
MARGE = 256
ZONE_MAXI = 8192

_URL = re.compile(r'url\s*\(\s*(?![\'"]?\s*#)[^)]*\)?', re.I)
_IMPORT = re.compile(r'@import[^;]*;?', re.I)


def reconnaitre(tete, chemin):
    nom = chemin.lower()
    if nom.endswith(EXTENSIONS):
        return tete[:2] == b'\x1f\x8b' or tete.lstrip(b'\xef\xbb\xbf \t\r\n')[:1] == b'<' or tete[:2] in (
            b'\xff\xfe', b'\xfe\xff')
    debut = tete.lstrip(b'\xef\xbb\xbf \t\r\n')
    return debut.startswith((b'<svg', b'<?xml')) or debut.startswith(b'<!DOCTYPE svg')


def _complexe():
    return Illisible(textes.SVG_COMPLEXE)


def _inclus(valeur, compte):
    """Vrai si ce `data:` est un PNG ou un JPEG de taille admise : un SVG inclus pourrait désigner des fichiers."""
    trouve = re.match(r'data:image/(png|jpe?g);base64,', valeur, re.I)
    if not trouve:
        return False
    try:
        octets = base64.b64decode(valeur[trouve.end():])
        if not octets.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
            return False
        with Image.open(io.BytesIO(octets), formats=['PNG', 'JPEG']) as im:
            compte[0] += im.width * im.height
    except (binascii.Error, ValueError, OSError, SyntaxError):
        return False
    if compte[0] > INCLUS_MAXI:
        raise _complexe()
    return True


def _nom(complet):
    """(espace, nom local) d'un nom rendu par expat."""
    espace, _, local = complet.rpartition('}')
    return espace, local


def assainir(octets):
    """(SVG réécrit, nombre de références externes retirées). Lève Illisible."""
    constructeur = ElementTree.TreeBuilder()
    pile, ecarts, compte = [], [0], [0, 0, 0]    # pixels inclus, éléments, caractères

    def debut(nom, attributs):
        espace, local = _nom(nom)
        pile.append(espace in (SVG, '') and local != 'script' and (not pile or pile[-1]))
        compte[1] += 1
        if compte[1] > ELEMENTS_MAXI or len(pile) > PROFONDEUR_MAXI:
            raise _complexe()
        if len(pile) == 1 and local != 'svg':
            raise Illisible(textes.FORMAT)
        if not pile[-1]:
            return
        gardes = {}
        for cle, valeur in attributs.items():
            e, a = _nom(cle)
            compte[2] += len(valeur)
            if e not in ('', SVG, XLINK, XML):
                continue
            if a == 'base' or a.startswith('on'):
                continue
            if a == 'href':
                if not (valeur.strip().startswith('#') or _inclus(valeur.strip(), compte)):
                    ecarts[0] += 1
                    continue
                cle = f'{{{XLINK}}}href'
                valeur = valeur.strip()
            elif _URL.search(valeur) or _IMPORT.search(valeur) or '\\' in valeur and 'url' in valeur.lower():
                ecarts[0] += 1
                continue
            else:
                cle = f'{{{e}}}{a}' if e in (XLINK, XML) else a
            gardes[cle] = valeur
        if compte[2] > 4 * OCTETS_MAXI:
            raise _complexe()
        constructeur.start(f'{{{SVG}}}{local}', gardes)

    def fin(nom):
        if pile.pop():
            constructeur.end(f'{{{SVG}}}{_nom(nom)[1]}')

    def texte(t):
        compte[2] += len(t)
        if compte[2] > 4 * OCTETS_MAXI:
            raise _complexe()
        if pile and pile[-1]:
            constructeur.data(t)

    analyseur = expat.ParserCreate(namespace_separator='}')    # entités : limite d'amplification d'expat
    analyseur.StartElementHandler, analyseur.EndElementHandler = debut, fin
    analyseur.CharacterDataHandler = texte
    try:
        analyseur.Parse(octets, True)
        racine = constructeur.close()
    except (expat.ExpatError, ElementTree.ParseError, ValueError, LookupError) as e:
        raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES)) from e
    for style in racine.iter(f'{{{SVG}}}style'):
        css = ''.join(style.itertext())
        propre, n = _URL.subn('none', css)
        propre, m = _IMPORT.subn('', propre)
        ecarts[0] += n + m
        for enfant in list(style):
            style.remove(enfant)
        style.text = propre
    _mesurer(racine)
    ElementTree.register_namespace('', SVG)
    ElementTree.register_namespace('xlink', XLINK)
    return ElementTree.tostring(racine), ecarts[0]


def _mesurer(racine):
    """Refuse des `use` qui se développent sans fin ou en trop d'éléments."""
    par_nom = {e.get('id'): e for e in racine.iter() if e.get('id')}
    couts = {}

    def cout(e, chemin):
        if e in couts:
            return couts[e]
        if e in chemin or len(chemin) > PROFONDEUR_MAXI:
            raise _complexe()
        chemin.add(e)
        total = 1 + sum(cout(f, chemin) for f in e)
        if e.tag == f'{{{SVG}}}use':
            cible = par_nom.get(e.get(f'{{{XLINK}}}href', '')[1:])
            if cible is not None:
                total += cout(cible, chemin)
        chemin.discard(e)
        if total > DESSINES_MAXI:
            raise _complexe()
        couts[e] = total
        return total

    cout(racine, set())


class Vectoriel(Charge):
    """Dessin sans pixels : sa zone visible est tracée à l'échelle demandée par le fil des lectures.

    Une unité de l'image est un pixel à 100 %."""
    vectoriel = True
    reductible = False

    def __init__(self, chemin, donnees, taille, signature, compresse, externes):
        self.donnees, (self.fin_l, self.fin_h) = donnees, taille
        entiere = math.ceil(taille[0] - 1e-6), math.ceil(taille[1] - 1e-6)
        super().__init__(chemin, np.empty((0, 0, 4), np.uint8), taille=entiere, premul=True, signature=signature,
                         format='SVG', compression='gzip' if compresse else 'Aucune',
                         mention=textes.REFERENCES_IGNOREES.format(externes) if externes else '')
        preparer_couleur(self, couleur.SRGB, False)
        self.lecteur, self.erreur, self.attendu = None, None, False
        self.etat = (False, False, None)
        self.pointeur, self.sonde = [], []
        self._local = threading.local()
        self._verrou = threading.Lock()
        self._traces = OrderedDict()       # clé (échelle, x0, y0, x1, y1) -> pixels
        self._demandes = deque(maxlen=3)
        self.echelle_fond = min(FOND / max(entiere), 1.0) if max(entiere) > 256 else 256 / max(entiere)
        w, h = self.dims_niveau(self.echelle_fond)
        self.fond = self.tracer((self.echelle_fond, 0, 0, w, h))

    def dire_profondeur(self):
        return textes.DESSIN

    def valeur(self, i, j):
        return None

    def zone(self, x0, y0, x1, y1):
        return None

    @property
    def octets(self):
        with self._verrou:
            return len(self.donnees) + self.fond.nbytes + sum(a.nbytes for a in self._traces.values())

    def dims_niveau(self, k):
        return max(math.ceil(self.largeur * k - 1e-6), 1), max(math.ceil(self.hauteur * k - 1e-6), 1)

    def tracer(self, cle):
        """Pixels RVBA prémultipliés de la zone (x0, y0, x1, y1) du dessin à l'échelle k."""
        k, x0, y0, x1, y1 = cle
        rendu = getattr(self._local, 'rendu', None)    # un par fil
        if rendu is None:
            rendu = self._local.rendu = QSvgRenderer(QByteArray(self.donnees))
            rendu.setAspectRatioMode(Qt.KeepAspectRatio)
        image = QImage(x1 - x0, y1 - y0, QImage.Format_RGBA8888_Premultiplied)
        if image.isNull():
            raise MemoryError
        image.fill(0)
        peintre = QPainter(image)
        peintre.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        rendu.render(peintre, QRectF(-x0, -y0, self.fin_l * k, self.fin_h * k))
        peintre.end()
        pas = image.bytesPerLine() // 4
        a = np.frombuffer(image.constBits(), np.uint8, pas * 4 * image.height()).reshape(image.height(), pas, 4)
        return a[:, :image.width()].copy()

    # comme ImageZones, pour zones.Lecteur
    def a_lire(self):
        with self._verrou:
            return [c for c in dict.fromkeys(self._demandes) if c not in self._traces]

    def montrables(self):
        return not self.a_lire()

    def lire_segment(self, cle):
        pixels = self.tracer(cle)
        with self._verrou:
            self._traces[cle] = pixels
            while len(self._traces) > 4:
                vieille = next((c for c in self._traces if c not in self._demandes), None)
                if vieille is None:
                    break
                del self._traces[vieille]

    def oublier_demandes(self):
        with self._verrou:
            self._demandes.clear()

    def _boite(self, a, largeur, hauteur, k, marge):
        w, h = self.dims_niveau(k)
        bornes = []
        for p, q, r, maxi in ((a[0], a[1], a[2], w), (a[3], a[4], a[5], h)):
            bas = (r + min(0, p * largeur) + min(0, q * hauteur)) * k
            haut = (r + max(0, p * largeur) + max(0, q * hauteur)) * k
            x0 = min(max(math.floor(bas) - marge, 0), maxi - 1)
            x1 = max(min(math.ceil(haut) + marge, maxi, x0 + ZONE_MAXI), x0 + 1)
            bornes.append((x0, x1))
        return bornes[0][0], bornes[1][0], bornes[0][1], bornes[1][1]

    def source(self, a, largeur, hauteur, marquer=False, vite=False, lourd=False):
        k = float(f'{1 / math.hypot(a[0], a[3]):.9g}')    # pixels d'écran par unité du dessin
        x0, y0, x1, y1 = self._boite(a, largeur, hauteur, k, 2)
        with self._verrou:
            trace = next((c for c in self._traces if c[0] == k and c[1] <= x0 and c[2] <= y0 and c[3] >= x1
                          and c[4] >= y1), None)
            pixels = self._traces.get(trace)
        if trace is None:
            voulue = (k, *self._boite(a, largeur, hauteur, k, MARGE))
            with self._verrou:
                self._demandes.append(voulue)
                self.attendu = True
            if self.lecteur is not None:
                self.lecteur.demander(self)
            self.approche, self.etat = True, (True, False, None)
            e = 1 / self.echelle_fond
            return Source(self.fond, self.il, True, e, e)
        with self._verrou:
            self._demandes.append(trace)
        self.approche, self.etat = False, (False, False, None)
        return Source(pixels, self.il, True, 1 / k, 1 / k, trace[1], trace[2], niveau=self.dims_niveau(k))


def lire(chemin, annule):
    etat = os.stat(chemin)
    if etat.st_size > OCTETS_MAXI:
        raise _complexe()
    with open(chemin, 'rb') as f:
        octets = f.read()
    compresse = octets[:2] == b'\x1f\x8b'
    if compresse:
        try:
            flux = zlib.decompressobj(31)
            octets = flux.decompress(octets, OCTETS_MAXI + 1)
        except zlib.error as e:
            raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES)) from e
        if len(octets) > OCTETS_MAXI:
            raise _complexe()
        if not flux.eof:
            raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    donnees, externes = assainir(octets)
    verifier(annule)
    memoire.exiger(FOND * FOND * 4 * 8 + len(donnees) * 20, annule)
    rendu = QSvgRenderer(QByteArray(donnees))
    if not rendu.isValid():
        raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES))
    taille = rendu.defaultSize()
    largeur, hauteur = float(taille.width()), float(taille.height())
    if not (0 < largeur <= COTE_MAXI and 0 < hauteur <= COTE_MAXI):
        raise Illisible(textes.SVG_SANS_TAILLE)
    return Vectoriel(chemin, donnees, (largeur, hauteur), (etat.st_mtime_ns, etat.st_size), compresse, externes)
