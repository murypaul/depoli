"""Lecture et décodage d'un fichier. Appelé hors du fil de l'interface."""
import io
import logging
import os
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from depoli import couleur, noyau, textes

Image.MAX_IMAGE_PIXELS = None
logging.getLogger('tifffile').setLevel(logging.CRITICAL)

TRANCHE = 4 << 20
PLUS_PETIT_NIVEAU = 512
_TIFF = (b'II*\0', b'MM\0*', b'II+\0', b'MM\0+')


class Illisible(Exception):
    """Cause affichable à l'écran."""


class Annule(Exception):
    pass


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

    @property
    def largeur(self):
        return self.valeurs.shape[1]

    @property
    def hauteur(self):
        return self.valeurs.shape[0]

    @property
    def bits(self):
        return self.valeurs.dtype.itemsize * 8

    @property
    def octets(self):
        n = self.valeurs.nbytes + sum(a.nbytes for a in self.niveaux[1:]) + sum(a.nbytes for a in self.marques or ())
        return n + (self.affichage.nbytes if self.affichage is not self.valeurs else 0)

    def coordonnees_fichier(self, x, y):
        """Repère affiché vers repère du fichier (avant orientation)."""
        L, H = self.largeur, self.hauteur
        return {1: (x, y), 2: (L - 1 - x, y), 3: (L - 1 - x, H - 1 - y), 4: (x, H - 1 - y),
                5: (y, x), 6: (y, L - 1 - x), 7: (H - 1 - y, L - 1 - x), 8: (H - 1 - y, x)}[self.orientation]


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
        _verifier(self.annule)
        return super().read(*args)


def _verifier(annule):
    if annule is not None and annule.is_set():
        raise Annule


def _lire_octets(chemin, annule):
    with open(chemin, 'rb', buffering=0) as f:
        etat = os.fstat(f.fileno())
        tampon = bytearray(etat.st_size)
        vue, lu = memoryview(tampon), 0
        while lu < len(tampon):
            _verifier(annule)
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


def _tiff(flux):
    """(tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution))"""
    import tifffile

    with tifffile.TiffFile(flux) as tif:
        pages = len(tif.pages)
        page = tif.pages.first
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
        fin = flux.seek(0, os.SEEK_END)
        if (len(positions) < attendus or len(tailles) < attendus
                or any(n <= 0 or p <= 0 or p + n > fin for p, n in zip(positions, tailles, strict=False))):
            raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
        a = page.asarray(squeeze=False, maxworkers=noyau.FILS)    # (plans, z, h, w, contigus)
        if page.planarconfig == 2 and a.shape[0] > 1:
            a = np.moveaxis(a[:, 0, :, :, 0], 0, -1)
        else:
            a = a[0, 0]
        couleurs = 1 if photo.startswith('MINIS') else 3
        supplementaires = page.extrasamples
        alpha = 0
        if a.shape[2] > couleurs and supplementaires and supplementaires[0] in (1, 2):
            alpha = int(supplementaires[0])
        a = np.ascontiguousarray(a[:, :, :couleurs + bool(alpha)], a.dtype.newbyteorder('='))
        orientation = page.tags.valueof(274, 1)
        profil = page.tags.valueof(34675)
        compression = page.compression.name
        infos = ('TIFF', _COMPRESSIONS.get(compression, compression),
                 _unites(page.tags.valueof(282), page.tags.valueof(283), page.tags.valueof(296, 2)))
        return a, orientation, profil, pages, alpha, photo == 'MINISWHITE', infos


def _png(donnees, flux):
    import imagecodecs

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


def _jpeg(flux):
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
        a = np.array(im)
    if a.ndim == 2:
        a = a[:, :, None]
    return a, orientation, profil, 1, 0, False, ('JPEG', 'JPEG', resolution)


def _decoder(donnees, annule):
    tete = bytes(donnees[:8])
    flux = _Flux(donnees)
    flux.annule = annule
    if tete[:4] in _TIFF:
        return _tiff(flux)
    if tete == b'\x89PNG\r\n\x1a\n':
        return _png(donnees, flux)
    if tete[:3] == b'\xff\xd8\xff':
        return _jpeg(flux)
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
    image.affichage = image.valeurs
    if not profil.exact:
        image.approchee = True
        _convertir(image, profil)
        profil = couleur.SRGB
    image.matrice = profil.matrice
    image.il = couleur.table_fichier(profil.courbes, image.affichage.dtype.itemsize * 8, inverse)


def _convertir(image, profil):
    """Profil à tables : lcms vers sRGB, sur 8 bits (approché)."""
    from PIL import ImageCms

    a = image.valeurs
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
    image.affichage = np.ascontiguousarray(rvb)


def _pyramide(image, annule):
    niveaux = [image.affichage]
    il, premul = image.il, image.premul
    while max(niveaux[-1].shape[:2]) > PLUS_PETIT_NIVEAU:
        _verifier(annule)
        niveaux.append(noyau.moitie(niveaux[-1], il, premul))
        il, premul = couleur.TABLE_NIVEAUX, True
    image.niveaux = niveaux


def charger(chemin, annule=None):
    """Charge une image. Lève Illisible (cause à afficher) ou Annule."""
    try:
        donnees, signature = _lire_octets(chemin, annule)
        a, orientation, profil, pages, alpha, inverse, (genre, compression, resolution) = _decoder(donnees, annule)
        del donnees
        _verifier(annule)
        orientation = orientation if orientation in range(1, 9) else 1
        if resolution and orientation in (5, 6, 7, 8):
            resolution = resolution[::-1]
        image = Charge(str(chemin), orienter(a, orientation), orientation, pages,
                       premul=alpha == 1, signature=signature, format=genre, compression=compression,
                       resolution=resolution)
        _preparer_couleur(image, profil, inverse)
        _pyramide(image, annule)
        return image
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
        _verifier(annule)
        raise Illisible(textes.DEFECTUEUX.format(e.strerror or e)) from e
    except Exception as e:
        _verifier(annule)    # un décodeur peut envelopper l'interruption
        raise Illisible(textes.DEFECTUEUX.format(f'{type(e).__name__} : {e}'[:200])) from e
