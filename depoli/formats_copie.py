"""Formats d'une copie autre que TIFF : ce que chacun peut porter, écriture et relecture.

Le fichier provisoire, la mise en place et l'annulation restent dans copie.py."""
import os
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import imagecodecs
import numpy as np

from depoli import cadre as cadres
from depoli import conteneurs, jxl_ecriture, noyau, textes
from depoli.conteneurs import Echec
from depoli.lecture import balises, formats, memoire, zones
from depoli.lecture.erreurs import verifier
from depoli.orientation import orienter, poser, valide

FORMATS = ('tif', 'png', 'jxl', 'jp2', 'webp', 'jpg')
EXTENSIONS = {'tif': ('.tif', '.tiff'), 'png': ('.png',), 'jxl': ('.jxl',), 'jp2': ('.jp2',), 'webp': ('.webp',),
              'jpg': ('.jpg', '.jpeg', '.jpe', '.jfif')}
_LUS = {'TIFF': 'tif', 'PNG': 'png', 'JPEG XL': 'jxl', 'JPEG 2000': 'jp2', 'WebP': 'webp', 'JPEG': 'jpg'}
SUR_8_BITS = ('webp', 'jpg')
COTE_MAXI = {'png': 1_000_000, 'webp': 16383, 'jpg': 65500}
QUALITE = 95
# octets de travail de l'encodeur ou du décodeur par valeur, mesurés ; png : par octet de la valeur
_TRAVAIL = {'jxl': 12, 'jp2': 10, 'webp': 16, 'jpg': 3}


def du_nom(chemin):
    """Format que dit l'extension, ou None."""
    ext = os.path.splitext(chemin)[1].lower()
    return next((f for f, connues in EXTENSIONS.items() if ext in connues), None)


def extension(cle, source=''):
    """Celle de l'original si elle est de ce format, sinon la première."""
    ext = os.path.splitext(source)[1]
    return ext if ext.lower() in EXTENSIONS[cle] else EXTENSIONS[cle][0]


def de_l_original(image):
    return _LUS.get(getattr(image, 'format', None))    # un RTI n'en a pas


def sans_recompression(cle, image, cadre, tons):
    """JPEG vers JPEG, ni rognage ni tons : les données de l'original sont recopiées."""
    return cle == 'jpg' and de_l_original(image) == 'jpg' and cadre is None and not tons


def _forme(image):
    """(canaux, alpha associé) de ce qui serait écrit."""
    canaux = 3 if getattr(image, 'calculee', False) else image.valeurs.shape[2]
    return canaux, canaux in (2, 4) and getattr(image, 'premul', False)


def _inverse(image):
    """TIFF dont le blanc vaut 0."""
    il = getattr(image, 'il', None)
    return il is not None and bool(il[0][0] > il[0][-1])


def empeche(cle, image, pose, cadre=None, tons=False):
    """Cause pour laquelle ce format ne peut porter l'image, ou ''."""
    if cle == 'tif' or sans_recompression(cle, image, cadre, tons):
        return ''
    if image.origine:
        return textes.FORMAT_ORIGINE
    canaux, premul = _forme(image)
    if not tons and _inverse(image):
        return textes.FORMAT_INVERSE
    if cle == 'webp' and canaux < 3:
        return textes.FORMAT_GRIS
    if cle == 'jpg' and canaux in (2, 4):
        return textes.FORMAT_ALPHA
    if cle in ('png', 'webp') and premul:
        return textes.FORMAT_ASSOCIE
    garde = cadre or cadres.Cadre(0, 0, image.largeur, image.hauteur)
    if cle in COTE_MAXI and max(garde.largeur, garde.hauteur) > COTE_MAXI[cle]:
        return textes.FORMAT_COTE.format(COTE_MAXI[cle])
    if isinstance(image, zones.HorsMemoire) and not image.tient(garde):
        return textes.FORMAT_GRAND
    return ''


def profondeur(cle, image, tons):
    """Bits par canal de la copie."""
    if cle in SUR_8_BITS:
        return 8
    return 16 if tons else image.bits_tableau


def _iptc(entree):
    """Octets IIM ; rangés en LONG par un TIFF gros-boutiste, ils arrivent retournés par groupes de quatre."""
    octets = entree[2]
    if octets[:1] != b'\x1c' and entree[0] == 4 and octets[3:4] == b'\x1c':
        octets = np.frombuffer(octets, '>u4').astype('<u4').tobytes()
    return octets


def _rationnel(v):
    if not isinstance(v, tuple):
        v = Fraction(v).limit_denominator(10000).as_integer_ratio()
    return struct.pack('<II', *v)


def _nombre(v):
    return v[0] / v[1] if isinstance(v, tuple) else float(v)


def metadonnees(cle, source, resolution, rogne):
    """{'exif', 'xmp', 'iptc'} à écrire. resolution : (x, y, unité TIFF) ou None."""
    reprises = source.reprises(rogne)
    xmp = reprises.pop(700, None)
    iptc = reprises.pop(33723, None)
    principal = {}
    for balise, (genre, nombre, valeur) in reprises.items():
        if genre == 2:
            valeur = valeur.rstrip(b'\0') + b'\0'
            nombre = len(valeur)
        principal[balise] = (genre, nombre, valeur)
    laissees = balises.EXIF_LAISSEES + (balises.EXIF_ROGNEES if rogne else ())
    exif = {b: e for b, e in source.exif.items() if b not in laissees and e[0] <= 12}
    gps = {b: e for b, e in source.gps.items() if e[0] <= 12}
    if resolution:
        x, y, unite = resolution
        principal.update({282: (5, 1, _rationnel(x)), 283: (5, 1, _rationnel(y)),
                          296: (3, 1, struct.pack('<H', unite or 2))})
    bloc = None
    if principal or exif or gps:
        principal[274] = (3, 1, struct.pack('<H', 1))    # pixels debout
        bloc = conteneurs.bloc_exif(principal, exif, gps)
    return {'exif': bloc, 'xmp': xmp and xmp[2].rstrip(b'\0') or None, 'iptc': iptc and _iptc(iptc) or None}


def _portees(cle, meta, icc, canaux):
    """(métadonnées que le format porte, noms de celles qu'il perd)."""
    meta = dict(meta, icc=icc)
    pertes = []

    def perdre(champ, nom):
        meta[champ] = None
        pertes.append(nom)

    if meta['iptc'] and (cle in ('png', 'jxl', 'webp') or cle == 'jpg' and len(meta['iptc']) > conteneurs.IPTC_MAXI):
        perdre('iptc', 'IPTC')
    if cle == 'jpg':
        for champ, nom, entete in (('exif', 'EXIF', conteneurs.EXIF_JPEG), ('xmp', 'XMP', conteneurs.XMP_JPEG)):
            if meta[champ] and len(meta[champ]) + len(entete) > conteneurs.SEGMENT:
                perdre(champ, nom)
        if icc and len(icc) > 255 * conteneurs.ICC_MORCEAU:
            perdre('icc', textes.PROFIL_ICC)
    # libjxl refuse un profil d'un autre espace que l'image
    if cle == 'jxl' and icc and icc[16:20] != (b'GRAY' if canaux <= 2 else b'RGB '):
        perdre('icc', textes.PROFIL_ICC)
    return meta, pertes


def pertes(cle, source, image, icc, rogne=False):
    """Noms des métadonnées de `source` que ce format ne reprendra pas."""
    meta = metadonnees(cle, source, None, rogne)
    return _portees(cle, meta, icc, _forme(image)[0])[1]


def _reduire(a):
    """16 bits vers 8 : la valeur divisée par 257, arrondie une fois."""
    return ((a.astype(np.uint32) + 128) // 257).astype(np.uint8)


def pixels(cle, a, transformer, annule):
    """Valeurs à écrire : tons recalculés ou profondeur ramenée à 8 bits, par bandes."""
    huit = cle in SUR_8_BITS
    if not transformer and not (huit and a.dtype != np.uint8):
        return np.ascontiguousarray(a)
    sortie = np.empty(a.shape, np.uint8 if huit else np.uint16)
    rangees = max(1, (1 << 20) // (a.shape[1] * a.shape[2] * a.dtype.itemsize))

    def bande(y):
        verifier(annule)
        b = np.ascontiguousarray(a[y:y + rangees])
        if transformer:
            sortie[y:y + rangees] = transformer(b)    # tonalite(sortie8) rend déjà des codes de 8 bits
        else:
            sortie[y:y + rangees] = _reduire(b)

    with ThreadPoolExecutor(noyau.FILS) as ouvriers:
        list(ouvriers.map(bande, range(0, len(a), rangees)))
    return sortie


def exiger(cle, image, garde, tons, annule):
    """Lève Illisible, avant de lire, si la copie ne tient pas en mémoire."""
    canaux, _ = _forme(image)
    valeurs = garde.largeur * garde.hauteur * canaux
    source = 1 if getattr(image, 'calculee', False) else image.bits_tableau // 8
    ecrit = profondeur(cle, image, tons) // 8
    travail = _TRAVAIL.get(cle, 2 * ecrit)
    # valeurs posées, valeurs écrites, fichier en mémoire, relecture, encodeur
    memoire.exiger(valeurs * (2 * source + 3 * ecrit + travail), annule)


def _metres(resolution):
    """(x, y, unité PNG) : points par mètre, ou rapport sans unité."""
    x, y, unite = resolution
    facteur = {3: 100.0, 1: 1.0}.get(unite, 1 / .0254)
    valeurs = [round(_nombre(v) * facteur) for v in (x, y)]
    return (*valeurs, int(unite != 1)) if all(0 < v < 1 << 31 for v in valeurs) else None


def _densite(resolution):
    """(x, y, unité JFIF), ou None si les entiers de JFIF ne le disent pas."""
    x, y, unite = resolution
    valeurs = [round(_nombre(v)) for v in (x, y)]
    return (*valeurs, {2: 1, 3: 2}.get(unite, 0)) if all(0 < v < 1 << 16 for v in valeurs) else None


def ecrire(cle, f, a, source, icc, resolution, rogne, premul, qualite, annule):
    """Écrit `a` (h, w, c) dans `f` ; rend le profil ICC porté."""
    h, w, c = a.shape
    meta, _ = _portees(cle, metadonnees(cle, source, resolution, rogne), icc, c)
    exif, xmp, iptc, icc = meta['exif'], meta['xmp'], meta['iptc'], meta['icc']
    plat = a[:, :, 0] if c == 1 else a
    verifier(annule)
    if cle == 'jxl':
        jxl_ecriture.ecrire(f, a, icc, exif, xmp, premul, annule)
        return icc
    if cle == 'png':
        octets = imagecodecs.png_encode(plat)
        verifier(annule)
        phys = resolution and _metres(resolution)
        octets = conteneurs.png_habille(octets, exif, xmp, icc, phys)
    elif cle == 'jp2':
        octets = imagecodecs.jpeg2k_encode(plat, level=0, reversible=True, codecformat='jp2', numthreads=noyau.FILS)
        verifier(annule)
        metre = None
        if resolution and resolution[2] != 1 and (m := _metres(resolution)):
            metre = m[:2]
        octets = conteneurs.jp2_habille(octets, exif, xmp, icc, iptc, metre, premul)
    elif cle == 'webp':
        octets = imagecodecs.webp_encode(a, lossless=True, numthreads=noyau.FILS)
        verifier(annule)
        octets = conteneurs.webp_habille(octets, w, h, c == 4, exif, xmp, icc)
    else:
        octets = imagecodecs.jpeg8_encode(plat, level=qualite, subsampling='444' if c == 3 else None)
        verifier(annule)
        octets = conteneurs.jpeg_habille(octets, exif, xmp, icc, iptc, resolution and _densite(resolution))
    verifier(annule)
    f.write(octets)
    return icc


def verifier_fichier(cle, chemin, a, icc, premul, annule):
    """Relit le fichier provisoire par le décodeur de Dépoli : forme, orientation, profil, et les valeurs sauf en
    JPEG, à pertes."""
    with open(chemin, 'rb') as f:
        donnees = bytearray(f.read())
    lu, orientation, profil, _, alpha, _, _, *origine = _decoder(donnees, annule, chemin)
    del donnees
    if (origine or orientation != 1 or lu.shape != a.shape or lu.dtype != a.dtype
            or (alpha == 1) != bool(premul)):
        raise Echec(textes.VERIFICATION)
    if icc and (not isinstance(profil, bytes) or profil != icc):
        raise Echec(textes.VERIFICATION)
    if cle != 'jpg' and not np.array_equal(lu, a):
        raise Echec(textes.VERIFICATION)
    verifier(annule)


def _decoder(donnees, annule, chemin):
    """Décodage par Dépoli de ce qui vient d'être écrit : tout refus est celui de la relecture."""
    try:
        return formats.decoder(donnees, annule, chemin)
    except MemoryError:
        raise
    except Exception as e:
        verifier(annule)
        raise Echec(textes.VERIFICATION) from e


def recopie(image, pose, annule):
    """(octets du JPEG d'origine, dont seule l'orientation change pour dire la pose ; cette orientation)."""
    memoire.exiger(3 * os.stat(image.chemin).st_size, annule)
    with open(image.chemin, 'rb') as f:
        octets = f.read()
    verifier(annule)
    temoin = np.arange(6).reshape(2, 3, 1)
    voulu = poser(orienter(temoin, image.orientation), pose)
    orientation = next(o for o in range(1, 9)
                       if orienter(temoin, o).shape == voulu.shape and np.array_equal(orienter(temoin, o), voulu))
    if orientation == image.orientation:
        return octets, orientation
    return conteneurs.jpeg_tourne(octets, image.orientation, orientation), orientation


def verifier_recopie(chemin, octets, orientation, annule):
    """Les octets voulus sont sur le disque, ils se décodent, et Dépoli y lit l'orientation voulue."""
    with open(chemin, 'rb') as f:
        lus = bytearray(f.read())
    if len(lus) != len(octets) or zlib.crc32(lus) != zlib.crc32(octets):
        raise Echec(textes.VERIFICATION)
    if valide(_decoder(lus, annule, chemin)[1]) != orientation:
        raise Echec(textes.VERIFICATION)
    verifier(annule)
