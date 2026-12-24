"""En-têtes et décodage des TIFF, PNG, JPEG, HEIF et BMP.

Un décodage rend (tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution)),
dans le repère du fichier."""
import io
import math
import os
import struct

import numpy as np
from PIL import Image

from depoli import couleur, noyau, systeme, textes
from depoli.lecture import bmp, memoire
from depoli.lecture.erreurs import Illisible, verifier

SIGNATURES_TIFF = (b'II*\0', b'MM\0*', b'II+\0', b'MM\0+')


class Flux(io.BytesIO):
    """Fichier en mémoire qui interrompt le décodage d'un chargement abandonné."""
    annule = None

    def read(self, *args):
        verifier(self.annule)
        return super().read(*args)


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


def controler(page, fin):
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


def en_tete(page):
    compression = page.compression.name
    return (page.tags.valueof(274, 1), page.tags.valueof(34675),
            ('TIFF', _COMPRESSIONS.get(compression, compression),
             _unites(page.tags.valueof(282), page.tags.valueof(283), page.tags.valueof(296, 2))))


def budget(annule):
    return getattr(annule, 'budget', None) or memoire.BUDGET_MAXI


class ParZones(Exception):
    """L'image dépasse le budget : elle se lit par son chemin."""


def niveaux_fichier(tif):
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


def decoupee(page):
    return page.is_tiled or page.rowsperstrip <= 1024


def zonable(tif, taille, annule):
    """Vrai si la page dépasse le budget (ou la mémoire libre) et se lit par zones."""
    page = tif.pages.first
    couleurs, alpha = controler(page, taille)
    besoin = memoire.besoin(page.imagewidth, page.imagelength, couleurs + bool(alpha), page.bitspersample // 8)
    return (decoupee(page) and (page.is_tiled or bool(niveaux_fichier(tif)))
            and besoin > min(budget(annule), systeme.memoire_disponible() - memoire.RESERVE))


def _tiff(flux, annule):
    """(tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution))"""
    import tifffile

    with tifffile.TiffFile(flux) as tif:
        pages = len(tif.pages)
        page = tif.pages.first
        fin = flux.seek(0, os.SEEK_END)
        if zonable(tif, fin, annule):
            raise ParZones
        couleurs, alpha = controler(page, fin)
        try:
            memoire.exiger(memoire.besoin(page.imagewidth, page.imagelength, page.samplesperpixel,
                                          page.bitspersample // 8), annule)
        except Illisible:
            raise ParZones from None    # la lecture par le chemin dit pourquoi et ce qui reste possible
        a = page.asarray(squeeze=False, maxworkers=noyau.FILS)    # (plans, z, h, w, contigus)
        if page.planarconfig == 2 and a.shape[0] > 1:
            a = np.moveaxis(a[:, 0, :, :, 0], 0, -1)
        else:
            a = a[0, 0]
        a = np.ascontiguousarray(a[:, :, :couleurs + bool(alpha)], a.dtype.newbyteorder('='))
        orientation, profil, infos = en_tete(page)
        return a, orientation, profil, pages, alpha, page.photometric.name == 'MINISWHITE', infos


def _png(donnees, flux, annule):
    import imagecodecs

    # avant Pillow, qui peut décoder l'image pour trouver ses balises
    largeur, hauteur = struct.unpack_from('>II', donnees, 16)
    canaux, octets_valeur = {0: 1, 2: 3, 4: 2}.get(donnees[25], 4), 2 if donnees[24] == 16 else 1
    memoire.exiger(memoire.besoin(largeur, hauteur, canaux, octets_valeur), annule)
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


def jpeg(flux, annule):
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
        memoire.exiger(memoire.besoin(*im.size, len(im.getbands()), 1), annule)
        a = np.array(im)
    if a.ndim == 2:
        a = a[:, :, None]
    return a, orientation, profil, 1, 0, False, ('JPEG', 'JPEG', resolution)


def pillow_heif():
    """La bibliothèque, chargée à la première image HEIF : ni vignettes, ni profondeur, ni gain."""
    import pillow_heif

    options = pillow_heif.options
    options.THUMBNAILS = options.DEPTH_IMAGES = options.AUX_IMAGES = False
    options.DECODE_THREADS = noyau.FILS
    return pillow_heif


def _complet(donnees):
    """Vrai si aucune boîte du fichier n'en dépasse la fin. libheif ne le dit pas toujours : d'une grille
    incomplète, il rend des tuiles vertes sans erreur."""
    debut = 0
    while debut + 8 <= len(donnees):
        taille = struct.unpack_from('>I', donnees, debut)[0]
        if taille == 1 and debut + 16 <= len(donnees):
            taille = struct.unpack_from('>Q', donnees, debut + 8)[0]
        if taille == 0:    # jusqu'à la fin
            return True
        if taille < 8:
            return False
        debut += taille
    return debut == len(donnees)


def _heif(donnees, annule):
    """Image principale. La bibliothèque applique irot, imir et le recadrage du fichier : l'orientation de l'EXIF,
    qui les redit, n'est pas appliquée. 10 et 12 bits : étendus sur 16 bits, le maximum restant le maximum."""
    if not _complet(donnees):
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    try:
        fichier_ = pillow_heif().open_heif(bytes(donnees), convert_hdr_to_8bit=False)
        image = fichier_[fichier_.primary_index]
        profondeur = image.info['bit_depth']
        canaux = len(image.mode.split(';')[0]) if image.mode.startswith(('RGB', 'LA')) else 1
        largeur, hauteur = image.size
        octets = 2 if profondeur > 8 else 1
        # le décodeur garde son propre tampon le temps de la copie
        memoire.exiger(memoire.besoin(largeur, hauteur, canaux, octets) + largeur * hauteur * canaux * octets, annule)
        verifier(annule)
        a = np.array(image)
        exif = Image.Exif()
        exif.load(image.info.get('exif'))
    except SyntaxError as e:
        raise Illisible(textes.FORMAT) from e
    except (ValueError, RuntimeError, EOFError, OSError, IndexError) as e:
        raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES)) from e
    verifier(annule)
    if a.ndim == 2:
        a = a[:, :, None]
    if a.dtype == np.uint16:
        a |= a >> profondeur
    profil = image.info.get('icc_profile')
    nclx = image.info.get('nclx_profile')
    if not profil and nclx:
        profil = couleur.profil_nclx(nclx)
        if a.shape[2] <= 2 and isinstance(profil, couleur.Profil):
            profil = couleur.SRGB    # gris : pas de profil RVB à reporter
    alpha = (1 if image.premultiplied_alpha else 2) if image.has_alpha else 0
    resolution = _unites(exif.get(282), exif.get(283), exif.get(296, 2))
    return a, 1, profil, len(fichier_), alpha, False, ('HEIF', 'HEVC', resolution, profondeur)


def decoder(donnees, annule):
    tete = bytes(donnees[:8])
    if tete[4:] == b'ftyp':
        return _heif(donnees, annule)
    flux = Flux(donnees)
    flux.annule = annule
    if tete[:4] in SIGNATURES_TIFF:
        return _tiff(flux, annule)
    if tete == b'\x89PNG\r\n\x1a\n':
        return _png(donnees, flux, annule)
    if tete[:3] == b'\xff\xd8\xff':
        return jpeg(flux, annule)
    if tete[:2] == b'BM':
        *image, (nom, compression, par_metre, profondeur) = bmp.decoder(donnees, annule)
        return *image, (nom, compression, _resolution(*par_metre, .0254), profondeur)
    raise Illisible(textes.FORMAT)
