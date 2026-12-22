"""Lecture et décodage d'un fichier. Appelé hors du fil de l'interface."""
import io
import logging
import math
import os
import struct
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np
from PIL import Image

from depoli import couleur, noyau, segments, systeme, textes
from depoli.segments import Annule

Image.MAX_IMAGE_PIXELS = None
logging.getLogger('tifffile').setLevel(logging.CRITICAL)

TRANCHE = 4 << 20
PLUS_PETIT_NIVEAU = 512
LONG = 256 << 20          # octets : au-delà, aperçu d'abord, et pas de préchargement
DIRECT = 48 << 20         # octets : au-delà, un TIFF se décode pendant qu'il se lit
RESERVE = 512 << 20       # mémoire laissée au reste du système
BUDGET_MAXI = 8 << 30
memoire_disponible = systeme.memoire_disponible
_TIFF = (b'II*\0', b'MM\0*', b'II+\0', b'MM\0+')


class Illisible(Exception):
    """Cause affichable à l'écran."""


class Source(NamedTuple):
    """Pixels à donner au noyau : pixel (x, y) de `px` = pixel (x0 + x, y0 + y) du niveau réduit ex, ey fois."""
    px: np.ndarray
    il: np.ndarray
    premul: bool
    ex: int = 1
    ey: int = 1
    x0: int = 0
    y0: int = 0
    marques: np.ndarray = None
    niveau: tuple = None    # (largeur, hauteur) du niveau entier, quand px n'en est qu'une zone


def niveau_utile(a):
    """Rang de la moitié successive à lire pour l'application écran vers image `a`."""
    pas = math.hypot(a[0], a[3])    # pixels de l'image par pixel d'écran
    return int(math.log2(pas) + 1e-9) if pas >= 2 - 1e-9 else 0


def vers_fichier(orientation, x, y, L, H):
    """Repère affiché (image de L x H) vers repère du fichier, avant orientation."""
    return {1: (x, y), 2: (L - 1 - x, y), 3: (L - 1 - x, H - 1 - y), 4: (x, H - 1 - y),
            5: (y, x), 6: (y, L - 1 - x), 7: (H - 1 - y, L - 1 - x), 8: (H - 1 - y, x)}[orientation]


@dataclass(eq=False)
class Charge:
    """Image décodée, prête à être rendue."""
    chemin: str
    valeurs: np.ndarray             # valeurs du fichier, orientées, (h, w, canaux)
    orientation: int = 1
    pages: int = 1
    profil: couleur.Profil = couleur.SRGB
    sans_profil: bool = False
    approchee: bool = False
    premul: bool = False
    signature: tuple = ()           # (date, taille) du fichier lu
    affichage: np.ndarray = None    # valeurs, sauf conversion lcms
    il: np.ndarray = None
    matrice: np.ndarray = None      # RVB linéaire vers XYZ D50
    niveaux: list = field(default_factory=list)
    format: str = ''
    compression: str = ''
    resolution: tuple = None        # (x, y) en points par pouce, repère affiché ; None si non lue
    marques: list = None            # niveaux des zones écrêtées, calculés à la demande
    histogramme: np.ndarray = None  # (1 ou 3, 256), valeurs du fichier, calculé à la demande
    taille: tuple = None            # (largeur, hauteur) affichées, si `valeurs` n'est pas l'image entière
    apercu: tuple = None            # (ex, ey) : `valeurs` est un pixel sur ex, ey, en attendant l'image
    nef: bool = False               # aperçu JPEG d'un NEF

    @property
    def largeur(self):
        return self.taille[0] if self.taille else self.valeurs.shape[1]

    @property
    def hauteur(self):
        return self.taille[1] if self.taille else self.valeurs.shape[0]

    @property
    def bits(self):
        return self.valeurs.dtype.itemsize * 8

    @property
    def octets(self):
        n = self.valeurs.nbytes + sum(a.nbytes for a in self.niveaux[1:]) + sum(a.nbytes for a in self.marques or ())
        return n + (self.affichage.nbytes if self.affichage is not self.valeurs else 0)

    def coordonnees_fichier(self, x, y):
        """Repère affiché vers repère du fichier (avant orientation)."""
        return vers_fichier(self.orientation, x, y, self.largeur, self.hauteur)

    def valeur(self, i, j):
        """Valeurs lues dans le fichier au pixel affiché (i, j) ; None tant qu'il n'est pas lu."""
        return None if self.apercu else [int(v) for v in self.valeurs[j, i]]

    def source(self, a, largeur, hauteur, marquer=False):
        """Ce que le noyau lit pour une fenêtre de largeur x hauteur ; a : écran vers pixels de l'image."""
        if self.apercu:
            return Source(self.affichage, self.il, self.premul, *self.apercu)
        n = min(niveau_utile(a), len(self.niveaux) - 1)
        il, premul = (self.il, self.premul) if n == 0 else (couleur.TABLE_NIVEAUX, True)
        return Source(self.niveaux[n], il, premul, 1 << n, 1 << n,
                      marques=self.marques[n] if marquer and self.marques else None)


def orienter(a, orientation):
    """Seul endroit où l'orientation EXIF est appliquée."""
    if orientation == 1:
        return a
    if orientation in (5, 6, 7, 8):
        a = a.swapaxes(0, 1)
    if orientation in (2, 3, 6, 7):
        a = a[:, ::-1]
    if orientation in (3, 4, 7, 8):
        a = a[::-1]
    return np.ascontiguousarray(a)


class _Flux(io.BytesIO):
    """Fichier en mémoire qui interrompt le décodage d'un chargement abandonné."""
    annule = None

    def read(self, *args):
        segments.verifier(self.annule)
        return super().read(*args)


def _lire_octets(chemin, annule):
    with open(chemin, 'rb', buffering=0) as f:
        etat = os.fstat(f.fileno())
        tampon = bytearray(etat.st_size)
        vue, lu = memoryview(tampon), 0
        while lu < len(tampon):
            segments.verifier(annule)
            n = f.readinto(vue[lu:lu + TRANCHE])
            if not n:
                break
            lu += n
    del vue
    del tampon[lu:]
    return tampon, (etat.st_mtime_ns, etat.st_size)


_COMPRESSIONS = {'NONE': 'Aucune', 'ADOBE_DEFLATE': 'Deflate', 'DEFLATE': 'Deflate', 'PACKBITS': 'PackBits',
                 'OJPEG': 'JPEG'}


def _resolution(x, y, par_pouce):
    """(x, y) en points par pouce, ou None. x, y : nombres ou fractions (n, d) ; par_pouce : 1 ou 2,54."""
    try:
        x, y = (float(v[0]) / v[1] if isinstance(v, tuple) else float(v) for v in (x, y))
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return (x * par_pouce, y * par_pouce) if x > 0 and y > 0 else None


def _unites(x, y, unite):
    """Balises XResolution, YResolution, ResolutionUnit (2 : pouce, 3 : cm, 1 : sans unité)."""
    return _resolution(x, y, {2: 1, 3: 2.54}[unite]) if unite in (2, 3) else None


def _controler(page, fin):
    """(couleurs, alpha) de la page ; lève Illisible si elle n'est pas gérée ou incomplète."""
    photo = page.photometric.name
    if photo == 'SEPARATED':
        raise Illisible(textes.CMJN)
    if photo in ('CIELAB', 'ICCLAB', 'ITULAB'):
        raise Illisible(textes.LAB)
    if page.sampleformat == 3:
        raise Illisible(textes.FLOTTANT)
    if page.bitspersample == 1:
        raise Illisible(textes.UN_BIT)
    if page.sampleformat != 1 or page.bitspersample not in (8, 16):
        raise Illisible(textes.PROFONDEUR.format(page.bitspersample))
    jpeg = page.compression.name in ('JPEG', 'OJPEG')
    if photo not in ('MINISBLACK', 'MINISWHITE', 'RGB') and not (photo == 'YCBCR' and jpeg):
        raise Illisible(textes.FORMAT)
    if page.imagedepth != 1:
        raise Illisible(textes.FORMAT)
    # tifffile remplit de zéros les bandes manquantes : refuser avant d'afficher du noir
    attendus = int(np.prod(page.chunked))
    positions, tailles = page.dataoffsets, page.databytecounts
    if (len(positions) < attendus or len(tailles) < attendus
            or any(n <= 0 or p <= 0 or p + n > fin for p, n in zip(positions, tailles, strict=False))):
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    couleurs = 1 if photo.startswith('MINIS') else 3
    supplementaires = page.extrasamples
    alpha = 0
    if page.samplesperpixel > couleurs and supplementaires and supplementaires[0] in (1, 2):
        alpha = int(supplementaires[0])
    return couleurs, alpha


def _balises(page):
    compression = page.compression.name
    return (page.tags.valueof(274, 1), page.tags.valueof(34675),
            ('TIFF', _COMPRESSIONS.get(compression, compression),
             _unites(page.tags.valueof(282), page.tags.valueof(283), page.tags.valueof(296, 2))))


def besoin_memoire(largeur, hauteur, canaux, octets_valeur):
    """Octets d'une image entière : valeurs et niveaux réduits (16 bits, un tiers de plus de pixels)."""
    return largeur * hauteur * canaux * (3 * octets_valeur + 2) // 3


def exiger(besoin, annule=None):
    """Lève Illisible, avant toute allocation, si `besoin` octets ne tiennent pas dans la mémoire libre."""
    disponible = memoire_disponible() - RESERVE
    if besoin > disponible and getattr(annule, 'liberer', None):
        annule.liberer()    # les images préchargées passent après l'image demandée
        disponible = memoire_disponible() - RESERVE
    if besoin > disponible:
        def go(n):
            return f'{max(n, 0) / 1e9:.1f}'.replace('.', ',')
        raise Illisible(textes.TROP_GRAND.format(go(besoin), go(disponible)))


def _budget(annule):
    return getattr(annule, 'budget', None) or BUDGET_MAXI


class _ParZones(Exception):
    """L'image dépasse le budget et se lit par zones."""


def _niveaux_fichier(tif):
    """{m : page réduite 2^m fois} des pyramides en SubIFD ou en pages « reduced »."""
    plein = tif.pages.first
    candidates = [*(plein.pages or ()), *(p for p in tif.pages[1:] if p.is_reduced)]
    niveaux = {}
    for page in candidates:
        m = round(math.log2(plein.imagewidth / max(page.imagewidth, 1)))
        tailles = ((plein.imagewidth, page.imagewidth), (plein.imagelength, page.imagelength))
        if (m >= 1 and m not in niveaux and all(q in (p >> m, -(-p >> m)) for p, q in tailles)
                and page.samplesperpixel == plein.samplesperpixel and page.bitspersample == plein.bitspersample
                and page.photometric == plein.photometric and page.planarconfig == plein.planarconfig):
            niveaux[m] = page
    return niveaux


def _decoupee(page):
    return page.is_tiled or page.rowsperstrip <= 1024


def _zonable(tif, taille, annule):
    """Vrai si la page dépasse le budget (ou la mémoire libre) et se lit par zones."""
    page = tif.pages.first
    couleurs, alpha = _controler(page, taille)
    besoin = besoin_memoire(page.imagewidth, page.imagelength, couleurs + bool(alpha), page.bitspersample // 8)
    return (_decoupee(page) and (page.is_tiled or bool(_niveaux_fichier(tif)))
            and besoin > min(_budget(annule), memoire_disponible() - RESERVE))


def _tiff(flux, annule):
    """(tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution))"""
    import tifffile

    with tifffile.TiffFile(flux) as tif:
        pages = len(tif.pages)
        page = tif.pages.first
        fin = flux.seek(0, os.SEEK_END)
        if _zonable(tif, fin, annule):
            raise _ParZones
        couleurs, alpha = _controler(page, fin)
        exiger(besoin_memoire(page.imagewidth, page.imagelength, page.samplesperpixel, page.bitspersample // 8),
               annule)
        a = page.asarray(squeeze=False, maxworkers=noyau.FILS)    # (plans, z, h, w, contigus)
        if page.planarconfig == 2 and a.shape[0] > 1:
            a = np.moveaxis(a[:, 0, :, :, 0], 0, -1)
        else:
            a = a[0, 0]
        a = np.ascontiguousarray(a[:, :, :couleurs + bool(alpha)], a.dtype.newbyteorder('='))
        orientation, profil, infos = _balises(page)
        return a, orientation, profil, pages, alpha, page.photometric.name == 'MINISWHITE', infos


def _png(donnees, flux, annule):
    import imagecodecs

    # avant Pillow, qui peut décoder l'image pour trouver ses balises
    largeur, hauteur = struct.unpack_from('>II', donnees, 16)
    exiger(besoin_memoire(largeur, hauteur, {0: 1, 2: 3, 4: 2}.get(donnees[25], 4), 2 if donnees[24] == 16 else 1),
           annule)
    with Image.open(flux) as im:
        profil, exif = im.info.get('icc_profile'), im.getexif()
        orientation = exif.get(274, 1)
        srgb = 'srgb' in im.info
        # Pillow ne rend « dpi » d'un PNG que si le bloc pHYs est en mètres
        dpi = im.info.get('dpi')
        resolution = _resolution(*dpi, 1) if dpi else None
    profondeur, genre = donnees[24], donnees[25]
    if profondeur == 1 and genre == 0:
        raise Illisible(textes.UN_BIT)
    a = imagecodecs.png_decode(bytes(donnees))
    if a.ndim == 2:
        a = a[:, :, None]
    if a.dtype not in (np.uint8, np.uint16):
        raise Illisible(textes.FORMAT)
    alpha = 2 if a.shape[2] in (2, 4) else 0
    return (np.ascontiguousarray(a), orientation, profil or (couleur.SRGB if srgb else None), 1, alpha, False,
            ('PNG', 'Deflate', resolution))


def _jpeg(flux, annule):
    with Image.open(flux) as im:
        if im.mode == 'CMYK':
            raise Illisible(textes.CMJN)
        if im.mode not in ('L', 'RGB'):
            raise Illisible(textes.FORMAT)
        exif = im.getexif()
        profil, orientation = im.info.get('icc_profile'), exif.get(274, 1)
        # balises lues ici : Pillow invente 72 ppp dans info['dpi'] quand l'EXIF n'a pas de résolution
        resolution = _unites(exif.get(282), exif.get(283), exif.get(296, 2))
        if resolution is None and im.info.get('jfif_unit') in (1, 2):
            resolution = _unites(*im.info['jfif_density'], im.info['jfif_unit'] + 1)
        exiger(besoin_memoire(*im.size, len(im.getbands()), 1), annule)
        a = np.array(im)
    if a.ndim == 2:
        a = a[:, :, None]
    return a, orientation, profil, 1, 0, False, ('JPEG', 'JPEG', resolution)


def _decoder(donnees, annule):
    tete = bytes(donnees[:8])
    flux = _Flux(donnees)
    flux.annule = annule
    if tete[:4] in _TIFF:
        return _tiff(flux, annule)
    if tete == b'\x89PNG\r\n\x1a\n':
        return _png(donnees, flux, annule)
    if tete[:3] == b'\xff\xd8\xff':
        return _jpeg(flux, annule)
    raise Illisible(textes.FORMAT)


def _preparer_couleur(image, octets, inverse):
    """Profil, tables d'entrée et tableau à afficher."""
    gris = image.valeurs.shape[2] <= 2
    profil = couleur.SRGB
    if isinstance(octets, couleur.Profil):
        profil = octets
    elif not octets:
        image.sans_profil = True
    else:
        try:
            profil = couleur.lire_profil(bytes(octets))
            if profil.espace != ('GRAY' if gris else 'RGB '):
                raise couleur.ProfilIllisible('espace')
        except couleur.ProfilIllisible:
            profil, image.approchee = couleur.SRGB, True
    image.profil = profil
    image.affichage = image.valeurs if profil.exact else convertir(image.valeurs, profil)
    if not profil.exact:
        image.approchee = True
    rendu = profil if profil.exact else couleur.SRGB
    image.matrice = rendu.matrice
    image.il = couleur.table_fichier(rendu.courbes, image.affichage.dtype.itemsize * 8, inverse)


def convertir(a, profil):
    """Profil à tables : lcms vers sRGB, sur 8 bits (approché)."""
    from PIL import ImageCms

    if not a.size:
        return a.astype(np.uint8)
    if a.dtype == np.uint16:
        a = ((a.astype(np.uint32) + 128) // 257).astype(np.uint8)
    nc = a.shape[2]
    mode = 'L' if nc <= 2 else 'RGB'
    plat = a[:, :, 0] if nc <= 2 else a[:, :, :3]
    try:
        t = couleur.transformation_lcms(profil, couleur.SRGB, mode)
        rvb = np.array(ImageCms.applyTransform(Image.fromarray(np.ascontiguousarray(plat), mode), t))
    except (ImageCms.PyCMSError, OSError, ValueError):
        rvb = np.repeat(a[:, :, :1], 3, 2) if nc <= 2 else a[:, :, :3]
    if nc in (2, 4):
        rvb = np.dstack([rvb, a[:, :, -1]])
    return np.ascontiguousarray(rvb)


def _pyramide(image, annule):
    niveaux = [image.affichage]
    il, premul = image.il, image.premul
    while max(niveaux[-1].shape[:2]) > PLUS_PETIT_NIVEAU:
        segments.verifier(annule)
        niveaux.append(noyau.moitie(niveaux[-1], il, premul))
        il, premul = couleur.TABLE_NIVEAUX, True
    image.niveaux = niveaux


def _image(chemin, valeurs, orientation, profil, pages, alpha, inverse, genre, signature, annule):
    """Charge complète à partir des valeurs dans le repère du fichier."""
    segments.verifier(annule)
    format_, compression, resolution = genre
    orientation = orientation if orientation in range(1, 9) else 1
    if resolution and orientation in (5, 6, 7, 8):
        resolution = resolution[::-1]
    image = Charge(chemin, orienter(valeurs, orientation), orientation, pages, premul=alpha == 1,
                   signature=signature, format=format_, compression=compression, resolution=resolution)
    _preparer_couleur(image, profil, inverse)
    _pyramide(image, annule)
    return image


# TIFF long à lire ou plus grand que le budget : page par page, sans tout lire d'abord
def _apercu(plans, fd, orientation, annule):
    """(valeurs dans le repère du fichier, ex, ey) affichés, ou None si le fichier n'en permet pas vite."""
    plein = plans[0]
    petits = [m for m, p in plans.items() if m and 1024 <= max(p.largeur, p.hauteur) <= 2 * 4096]
    if petits:
        m = max(petits)
        p = plans[m]
        return p.lire(fd, 0, 0, p.largeur, p.hauteur, annule), 1 << m, 1 << m
    if plein.tuile or plein.separe or plein.sh > 64:
        return None
    lignes, colonnes = (3, 4, 6, 7), (2, 3, 7, 8)    # orientations qui retournent les lignes, les colonnes
    a, pas_l, pas_c = plein.echantillonner(fd, orientation in lignes, orientation in colonnes, annule)
    return (a, pas_c, pas_l) if orientation < 5 else (a, pas_l, pas_c)


def _tiff_direct(chemin, annule):
    """TIFF ouvert par son chemin : par zones s'il dépasse le budget, sinon entier avec aperçu."""
    import tifffile

    from depoli import zones

    etat = os.stat(chemin)
    signature = (etat.st_mtime_ns, etat.st_size)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        pages = len(tif.pages)
        zonable = _zonable(tif, etat.st_size, annule)
        couleurs, alpha = _controler(page, etat.st_size)
        canaux = couleurs + bool(alpha)
        orientation, profil, genre = _balises(page)
        orientation = orientation if orientation in range(1, 9) else 1
        inverse = page.photometric.name == 'MINISWHITE'
        besoin = besoin_memoire(page.imagewidth, page.imagelength, canaux, page.bitspersample // 8)
        if orientation != 1:
            besoin += page.imagewidth * page.imagelength * canaux * page.bitspersample // 8
        plans = {0: segments.Plan(page, canaux)}
        for m, reduite in sorted(_niveaux_fichier(tif).items()):
            if _decoupee(reduite):
                _controler(reduite, etat.st_size)
                plans[m] = segments.Plan(reduite, canaux)
    format_, compression, resolution = genre
    if resolution and orientation >= 5:
        resolution = resolution[::-1]
    champs = dict(orientation=orientation, pages=pages, premul=alpha == 1, signature=signature, format=format_,
                  compression=compression, resolution=resolution)
    if zonable:
        image = zones.ImageZones(chemin, plans, _budget(annule), annule, **champs)
        _preparer_couleur(image, profil, inverse)
        return image
    exiger(besoin, annule)
    fd = os.open(chemin, os.O_RDONLY)
    try:
        publier = getattr(annule, 'publier', None)
        if publier and etat.st_size >= LONG:
            apercu = _apercu(plans, fd, orientation, annule)
            if apercu:
                a, ex, ey = apercu
                taille = (plans[0].largeur, plans[0].hauteur)
                image = Charge(chemin, orienter(a, orientation), taille=taille if orientation < 5 else taille[::-1],
                               apercu=(ex, ey), **champs)
                _preparer_couleur(image, profil, inverse)
                publier(image)
        plein = plans[0]
        a = plein.lire(fd, 0, 0, plein.largeur, plein.hauteur, annule)
    finally:
        os.close(fd)
    return _image(chemin, a, orientation, profil, pages, alpha, inverse, genre, signature, annule)


# NEF : l'aperçu JPEG que l'appareil a mis dans le fichier
def _espace_nikon(note):
    """Espace de couleur réglé sur l'appareil (balise 0x001E des notes Nikon) : 1 sRGB, 2 Adobe RGB."""
    try:
        note = bytes(note)
        if not note.startswith(b'Nikon\0'):
            return None
        tiff = note[10:]
        o = '<' if tiff[:2] == b'II' else '>'
        debut = struct.unpack_from(o + 'I', tiff, 4)[0]
        for k in range(struct.unpack_from(o + 'H', tiff, debut)[0]):
            balise, _, _, valeur = struct.unpack_from(o + 'HHI4s', tiff, debut + 2 + 12 * k)
            if balise == 0x1e:
                return struct.unpack_from(o + 'H', valeur)[0]
    except (struct.error, TypeError):
        pass
    return None


def _un(valeur):
    return valeur[0] if isinstance(valeur, tuple) else valeur


def _nef(chemin, annule):
    """Aperçu JPEG intégré en pleine définition ; l'orientation est celle du NEF, pas celle du JPEG."""
    import tifffile

    etat = os.stat(chemin)
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        apercus, brut = [], 0
        for p in [page, *(page.pages or ())]:
            if p.photometric is not None and p.photometric.name == 'CFA':
                brut = max(brut, p.imagewidth)
            position, longueur = _un(p.tags.valueof(513)), _un(p.tags.valueof(514))
            if position and longueur and position + longueur <= etat.st_size:
                apercus.append((p.imagewidth, position, longueur))
        largeur, position, longueur = max(apercus, default=(0, 0, 0))
        if not apercus or largeur < .9 * brut:
            raise Illisible(textes.NEF_SANS_APERCU)
        orientation = page.tags.valueof(274, 1)
        exif = page.tags.valueof(34665) or {}
        espace = _espace_nikon(exif.get('MakerNote', b''))
        tif.filehandle.seek(position)
        octets = tif.filehandle.read(longueur)
    segments.verifier(annule)
    flux = _Flux(octets)
    flux.annule = annule
    a, _, profil, _, _, _, (_, compression, _) = _jpeg(flux, annule)    # orientation du JPEG ignorée
    profil = {1: couleur.SRGB, 2: couleur.ADOBE_RGB}.get(espace, profil)
    image = _image(chemin, a, orientation, profil, 1, 0, False, ('NEF', compression, None),
                   (etat.st_mtime_ns, etat.st_size), annule)
    image.nef = True
    return image


def _lire(chemin, annule):
    from depoli import dossier, rti

    if os.path.isdir(chemin):
        raise Illisible(textes.DOSSIER_SANS_RTI)
    if chemin.lower().endswith(rti.EXTENSIONS) or os.path.basename(chemin).lower() == dossier.INFO:
        return rti.charger(chemin, annule)
    if chemin.lower().endswith('.nef'):
        return _nef(chemin, annule)
    with open(chemin, 'rb') as f:
        tete = f.read(4)
        taille = os.fstat(f.fileno()).st_size
    if taille >= DIRECT and tete in _TIFF:
        return _tiff_direct(chemin, annule)
    if taille >= LONG:
        exiger(taille, annule)    # le fichier entier passe en mémoire avant d'être décodé
    donnees, signature = _lire_octets(chemin, annule)
    try:
        a, orientation, profil, pages, alpha, inverse, genre = _decoder(donnees, annule)
    except _ParZones:
        return _tiff_direct(chemin, annule)
    del donnees
    return _image(chemin, a, orientation, profil, pages, alpha, inverse, genre, signature, annule)


def charger(chemin, annule=None):
    """Charge une image. Lève Illisible (cause à afficher) ou Annule.

    annule : un Event ; il peut porter `budget` (octets), `publier(apercu)` et `liberer()`.
    """
    try:
        return _lire(str(chemin), annule)
    except (Illisible, Annule, noyau.NoyauAbsent):
        raise
    except FileNotFoundError as e:
        raise Illisible(textes.INTROUVABLE) from e
    except IsADirectoryError as e:
        raise Illisible(textes.FORMAT) from e
    except PermissionError as e:
        raise Illisible(textes.REFUSE) from e
    except MemoryError as e:
        raise Illisible(textes.MEMOIRE) from e
    except OSError as e:
        segments.verifier(annule)
        raise Illisible(textes.DEFECTUEUX.format(e.strerror or e)) from e
    except Exception as e:
        segments.verifier(annule)    # un décodeur peut envelopper l'interruption
        raise Illisible(textes.DEFECTUEUX.format(f'{type(e).__name__} : {e}'[:200])) from e
