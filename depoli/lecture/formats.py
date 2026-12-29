"""En-têtes et décodage : TIFF, PNG, JPEG, HEIF et BMP ici, les autres familles dans courants.py et anciens.py.

Un décodage rend (tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution)),
dans le repère du fichier ; un huitième élément (origine.Origine) suit quand le tableau n'est pas les valeurs du
fichier."""
import io
import math
import os
import struct

import numpy as np
from PIL import Image

from depoli import couleur, noyau, systeme, textes
from depoli.lecture import anciens, bmp, conversion, courants, memoire, retouche, science, tiff_valeurs
from depoli.lecture.erreurs import Illisible, verifier
from depoli.lecture.origine import Origine

SIGNATURES_TIFF = (b'II*\0', b'MM\0*', b'II+\0', b'MM\0+')


class Brut(Illisible):
    """Un brut d'appareil : bruts.py le lit par son aperçu."""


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


CR2 = b'CR\2\0'             # octets 8 à 11 d'un CR2
_BRUTS = (32803, 34892)    # mosaïque de capteur, brut linéaire


def refuser_brut(tif):
    """Un brut d'appareil, ou un fichier dont la première page n'est qu'une vignette, ne s'ouvre pas comme elle."""
    premiere = tif.pages.first
    sous = list(premiere.pages or ())
    suivantes = [tif.pages[k] for k in range(1, min(len(tif.pages), 8))]
    tif.filehandle.seek(8)
    if (tif.filehandle.read(4) == CR2 or premiere.tags.valueof(50706) is not None
            or any(p.tags.valueof(262) in _BRUTS for p in [premiere, *sous, *suivantes])):
        raise Brut(textes.SANS_APERCU.format('Brut'))
    plus_grandes = sous + (suivantes if premiere.is_reduced else [])
    aire = premiere.imagewidth * premiere.imagelength
    grande = max(plus_grandes, key=lambda p: p.imagewidth * p.imagelength, default=None)
    if grande is not None and grande.imagewidth * grande.imagelength > aire:
        raise Illisible(textes.VIGNETTE.format(premiere.imagewidth, premiere.imagelength, grande.imagewidth,
                                               grande.imagelength))


def _complet_tiff(page, fin):
    """tifffile remplit de zéros les bandes manquantes : refuser avant d'afficher du noir."""
    attendus = int(np.prod(page.chunked))
    positions, tailles = page.dataoffsets, page.databytecounts
    if (len(positions) < attendus or len(tailles) < attendus
            or any(n <= 0 or p <= 0 or p + n > fin for p, n in zip(positions, tailles, strict=False))):
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))


def couleurs_alpha(page):
    """(canaux de couleur, alpha : 0 aucun, 1 associé, 2 non associé)."""
    photo = page.photometric.name
    couleurs = 1 if photo.startswith('MINIS') or photo == 'PALETTE' else 4 if photo == 'SEPARATED' else 3
    supplementaires = page.extrasamples
    alpha = 0
    if page.samplesperpixel > couleurs and supplementaires and supplementaires[0] in (1, 2):
        alpha = int(supplementaires[0])
    return couleurs, alpha


def _motif(page):
    """Pourquoi une page de tiff_valeurs ne s'affiche pas telle quelle."""
    photo = page.photometric.name
    if photo == 'SEPARATED':
        return textes.CMJN
    if 'LAB' in photo:
        return textes.LAB
    if photo == 'PALETTE':
        return textes.PALETTE_REFUSEE
    if page.sampleformat == 3:
        return textes.FLOTTANT
    if page.bitspersample == 1:
        return textes.UN_BIT
    return textes.PROFONDEUR.format(page.bitspersample)


def canaux_montres(page, canaux):
    """Mention d'un TIFF dont des canaux supplémentaires ne sont pas montrés, ou ''."""
    total = page.samplesperpixel
    return textes.CANAUX_MONTRES.format(canaux, total) if total > canaux else ''


def controler(page, fin):
    """(couleurs, alpha) d'une page qui s'affiche telle quelle ; lève Illisible sinon, ou si elle est incomplète."""
    photo = page.photometric.name
    if page.compression == 33003:    # JPEG 2000 d'Aperio en YCbCr : le décodeur ne convertit pas
        raise Illisible(textes.APERIO_YCBC)
    if tiff_valeurs.concerne(page):
        raise Illisible(_motif(page))
    jpeg = page.compression.name in ('JPEG', 'OJPEG')
    if photo not in ('MINISBLACK', 'MINISWHITE', 'RGB') and not (photo == 'YCBCR' and jpeg):
        raise Illisible(textes.FORMAT)
    if page.imagedepth != 1:
        raise Illisible(textes.FORMAT)
    _complet_tiff(page, fin)
    return couleurs_alpha(page)


def speciale(tif, fin):
    """Vrai si la première page passe par tiff_valeurs ; lève Illisible pour un brut ou une page incomplète."""
    refuser_brut(tif)
    if not tiff_valeurs.concerne(tif.pages.first):
        return False
    _complet_tiff(tif.pages.first, fin)
    return True


def en_tete(page):
    compression = page.compression.name
    return (page.tags.valueof(274, 1), page.tags.valueof(34675),
            ('TIFF', _COMPRESSIONS.get(compression, compression),
             _unites(page.tags.valueof(282), page.tags.valueof(283), page.tags.valueof(296, 2))))


def budget(annule):
    return getattr(annule, 'budget', None) or memoire.BUDGET_MAXI


class ParZones(Exception):
    """L'image dépasse le budget : elle se lit par son chemin."""


LAME_PETITE = 4096    # plus grand côté d'une lame lue en entier ; au-delà, par zones


def lame(tif):
    """« SVS », « NDPI » (lames numérisées, dont les niveaux sont des pages ordinaires) ou ''."""
    page = tif.pages.first
    if page.is_ndpi:
        return 'NDPI'
    return 'SVS' if page.is_tiled and page.description.startswith('Aperio') else ''


def _niveaux_de_lame(tif, genre):
    """Pages qui sont des niveaux : ni l'étiquette, ni la vue d'ensemble, ni les autres plans focaux."""
    if genre == 'SVS':    # la vignette, l'étiquette et la vue d'ensemble sont en bandes
        return [p for p in tif.pages[1:] if p.is_tiled]
    return [p for p in tif.pages[1:] if (p.tags.valueof(65421) or 0) > 0 and not p.tags.valueof(65424)]


def niveaux_fichier(tif):
    """{m : page réduite 2^m fois} des pyramides en SubIFD ou en pages « reduced », et des lames."""
    plein = tif.pages.first
    genre = lame(tif)
    if genre:
        candidates = _niveaux_de_lame(tif, genre)
    else:
        candidates = [*(plein.pages or ()), *(p for p in tif.pages[1:] if p.is_reduced)]
    ecart = 2 if genre else 0    # les côtés d'une lame ne sont pas toujours divisés au plus juste
    niveaux = {}
    for page in candidates:
        m = round(math.log2(plein.imagewidth / max(page.imagewidth, 1)))
        tailles = ((plein.imagewidth, page.imagewidth), (plein.imagelength, page.imagelength))
        if (m >= 1 and m not in niveaux and all((p >> m) - ecart <= q <= -(-p >> m) + ecart for p, q in tailles)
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
    if lame(tif):
        return decoupee(page) and max(page.imagewidth, page.imagelength) > LAME_PETITE
    return (decoupee(page) and (page.is_tiled or bool(niveaux_fichier(tif)))
            and besoin > min(budget(annule), systeme.memoire_disponible() - memoire.RESERVE))


def _tiff(flux, annule):
    """(tableau (h, w, c), orientation, profil, pages, alpha, inverse, (format, compression, résolution))"""
    import tifffile

    with tifffile.TiffFile(flux) as tif:
        pages = 1 if lame(tif) else len(tif.pages)    # niveaux, étiquette : pas des pages à feuilleter
        page = tif.pages.first
        fin = flux.seek(0, os.SEEK_END)
        if speciale(tif, fin):
            return tiff_valeurs.decoder(tif, couleurs_alpha, annule)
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
        if mention := canaux_montres(page, a.shape[2]):
            infos = (*infos, mention)
        return a, orientation, profil, pages, alpha, page.photometric.name == 'MINISWHITE', infos


def _entete_png(donnees):
    """(nombre d'images d'un APNG, 1 pour un PNG ; contenu du bloc cICP, ou None)."""
    debut, images, cicp = 8, 1, None
    while debut + 8 <= len(donnees):
        taille, genre = struct.unpack_from('>I4s', donnees, debut)
        if genre == b'IDAT':
            break
        if genre == b'acTL' and taille >= 8:
            images = max(struct.unpack_from('>I', donnees, debut + 8)[0], 1)
        if genre == b'cICP' and taille >= 4:
            cicp = bytes(donnees[debut + 8:debut + 12])
        debut += taille + 12
    return images, cicp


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
    images, cicp = _entete_png(donnees)
    courants._refuser_hdr(cicp and cicp[1], None if cicp else profil)    # cICP prime sur le profil
    if cicp:    # P3 ou sRGB déclaré par ses numéros
        declare = couleur.profil_nclx({'color_primaries': cicp[0], 'transfer_characteristics': cicp[1]})
        profil = declare if isinstance(declare, couleur.Profil) else profil
    profondeur, genre = donnees[24], donnees[25]
    a = imagecodecs.png_decode(bytes(donnees))
    if profondeur == 1 and genre == 0 and a.max(initial=0) == 1:
        a = a * np.uint8(255)
    if a.ndim == 2:
        a = a[:, :, None]
    if a.dtype not in (np.uint8, np.uint16):
        raise Illisible(textes.FORMAT)
    alpha = 2 if a.shape[2] in (2, 4) else 0
    return (np.ascontiguousarray(a), orientation, profil or (couleur.SRGB if srgb else None), images, alpha, False,
            ('PNG', 'Deflate', resolution, *((1,) if profondeur == 1 and genre == 0 else ())))


def jpeg(flux, annule):
    with Image.open(flux) as im:
        if im.mode not in ('L', 'RGB', 'CMYK'):
            raise Illisible(textes.FORMAT)
        exif = im.getexif()
        profil, orientation = im.info.get('icc_profile'), exif.get(274, 1)
        # balises lues ici : Pillow invente 72 ppp dans info['dpi'] quand l'EXIF n'a pas de résolution
        resolution = _unites(exif.get(282), exif.get(283), exif.get(296, 2))
        if resolution is None and im.info.get('jfif_unit') in (1, 2):
            resolution = _unites(*im.info['jfif_density'], im.info['jfif_unit'] + 1)
        cmjn = im.mode == 'CMYK'
        adobe = 'adobe' in im.info
        memoire.exiger(memoire.besoin(*im.size, len(im.getbands()), 1) * (2 if cmjn else 1), annule)
        a = np.array(im)
    if a.ndim == 2:
        a = a[:, :, None]
    genre = ('JPEG', 'JPEG', resolution)
    if not cmjn:
        return a, orientation, profil, 1, 0, False, genre
    if not adobe:    # Pillow suppose toujours l'écriture inversée d'Adobe
        a = 255 - a
    ecran, mention, _ = conversion.cmjn(a, profil, annule)
    origine = Origine(a, textes.BITS.format(8), mention, tiff_valeurs._nom(profil), textes.NOMS_CMJN,
                      textes.COPIE_CMJN, converti=True, echelle=None)
    return ecran, orientation, couleur.SRGB, 1, 0, False, genre, origine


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


def _refuser_hdr_heif(donnees, icc, nclx):
    """PQ ou HLG, dit par la bibliothèque, par une boîte colr de l'image principale ou par son profil."""
    courants._refuser_hdr(nclx and nclx.get('transfer_characteristics'), icc)
    for genre, v in courants._proprietes(donnees)[0]:
        if genre == b'colr' and v[:4] == b'nclx' and len(v) >= 8:
            courants._refuser_hdr(struct.unpack_from('>H', v, 6)[0])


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
        if 'nsupported' in str(e):    # codec ou variante que libheif ne décode pas
            raise Illisible(textes.FORMAT) from e
        raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES)) from e
    verifier(annule)
    if a.ndim == 2:
        a = a[:, :, None]
    if a.dtype == np.uint16:
        a |= a >> profondeur
    profil = image.info.get('icc_profile')
    nclx = image.info.get('nclx_profile')
    _refuser_hdr_heif(donnees, profil, nclx)
    if not profil and nclx:
        profil = couleur.profil_nclx(nclx)
        if a.shape[2] <= 2 and isinstance(profil, couleur.Profil):
            profil = couleur.SRGB    # gris : pas de profil RVB à reporter
    alpha = (1 if image.premultiplied_alpha else 2) if image.has_alpha else 0
    resolution = _unites(exif.get(282), exif.get(283), exif.get(296, 2))
    return a, 1, profil, len(fichier_), alpha, False, ('HEIF', 'HEVC', resolution, profondeur)


def decoder(donnees, annule, chemin=''):
    """La famille se reconnaît au contenu ; `chemin` ne sert qu'au TGA, qui n'a pas de signature."""
    tete = bytes(donnees[:32])
    for signature, famille in ((science.EXR, 'exr'), (science.FITS, 'fits')):
        if tete.startswith(signature):
            return science.decoder(famille, donnees, annule)
    if tete[:4] == retouche.PSD or tete.startswith(retouche.XCF):
        return retouche.decoder(donnees, annule)
    famille = courants.reconnaitre(tete)
    if famille:
        if not _complet_boites(famille, donnees):
            raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
        return courants.decoder(famille, donnees, annule)
    if tete[4:8] == b'ftyp':
        return _heif(donnees, annule)
    flux = Flux(donnees)
    flux.annule = annule
    if tete[:4] in SIGNATURES_TIFF:
        return _tiff(flux, annule)
    if tete[:8] == b'\x89PNG\r\n\x1a\n':
        return _png(donnees, flux, annule)
    if tete[:3] == b'\xff\xd8\xff':
        return jpeg(flux, annule)
    if tete[:2] == b'BM':
        *image, (nom, compression, par_metre, profondeur) = bmp.decoder(donnees, annule)
        return *image, (nom, compression, _resolution(*par_metre, .0254), profondeur)
    famille = anciens.reconnaitre(donnees, chemin)
    if famille:
        return anciens.decoder(famille, donnees, annule, _png)
    raise Illisible(textes.FORMAT)


def _complet_boites(famille, donnees):
    """Les fichiers en boîtes (AVIF, JXL et JP2 en conteneur) : aucune ne dépasse la fin."""
    return bytes(donnees[4:8]) not in (b'ftyp', b'JXL ', b'jP  ') or _complet(donnees)
