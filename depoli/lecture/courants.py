"""WebP, AVIF, JPEG XL, JPEG 2000 et GIF : première image, dans la profondeur du fichier. Mêmes sorties que
formats.decoder."""
import io
import struct

import numpy as np
from PIL import Image

from depoli import couleur, noyau, textes
from depoli.lecture import etalement, jxl, memoire
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.lecture.origine import Origine

_HDR = {16: 'PQ', 18: 'HLG'}    # courbes de transfert (ITU-T H.273)


def reconnaitre(tete):
    if tete[:4] == b'RIFF' and tete[8:12] == b'WEBP':
        return 'webp'
    if tete[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if tete[4:8] == b'ftyp':
        marques = [tete[8:12], *(tete[k:k + 4] for k in range(16, len(tete) - 3, 4))]
        return 'avif' if b'avif' in marques or b'avis' in marques else None
    if tete[:2] == b'\xff\x0a' or tete[:12] == b'\0\0\0\x0cJXL \r\n\x87\n':
        return 'jxl'
    if tete[:4] == b'\xff\x4f\xff\x51' or tete[:12] == b'\0\0\0\x0cjP  \r\n\x87\n':
        return 'jp2'
    return None


def _defectueux(cause=textes.DONNEES):
    return Illisible(textes.DEFECTUEUX.format(cause))


def _refuser_hdr(transfert, icc=None):
    """Une image HDR montrée par une courbe ordinaire serait fausse : refusée."""
    if icc and len(icc) > 132:    # la courbe d'un profil ICC se dit dans sa balise cicp
        for k in range(min(struct.unpack_from('>I', icc, 128)[0], 200)):
            signature, debut, _ = struct.unpack_from('>4sII', icc, 132 + 12 * k)
            if signature == b'cicp' and debut + 12 <= len(icc):
                transfert = icc[debut + 9]
    if transfert in _HDR:
        raise Illisible(textes.HDR.format(_HDR[transfert]))


def _exiger(largeur, hauteur, canaux, octets, annule):
    # le décodeur garde ses plans et son tampon le temps de la copie
    memoire.exiger(memoire.besoin(largeur, hauteur, canaux, octets) + largeur * hauteur * canaux * octets * 2, annule)
    verifier(annule)


def porter(a, bits):
    """Valeurs de `bits` bits (9 à 15) étendues sur 16, le maximum restant le maximum."""
    return a << (16 - bits) | a >> (2 * bits - 16)


def _sortie(a, orientation, profil, pages, premul, genre, bits=0):
    if a.ndim == 2:
        a = a[:, :, None]
    if a.dtype == np.uint16 and 8 < bits < 16:
        a = porter(a, bits)
        genre = (*genre, bits)
    alpha = (1 if premul else 2) if a.shape[2] in (2, 4) else 0
    return np.ascontiguousarray(a), orientation, profil, pages, alpha, False, genre


def _resolution(exif):
    from depoli.lecture.formats import _unites

    return _unites(exif.get(282), exif.get(283), exif.get(296, 2))


# WebP et GIF
def _taille_webp(d):
    if len(d) < 30 or struct.unpack_from('<I', d, 4)[0] + 8 > len(d):
        raise _defectueux(textes.TRONQUE)
    genre = bytes(d[12:16])
    if genre == b'VP8X':
        return (int.from_bytes(d[24:27], 'little') + 1, int.from_bytes(d[27:30], 'little') + 1), True
    if genre == b'VP8 ':
        return tuple(v & 0x3fff for v in struct.unpack_from('<HH', d, 26)), False
    if genre == b'VP8L':
        v = struct.unpack_from('<I', d, 21)[0]
        return ((v & 0x3fff) + 1, (v >> 14 & 0x3fff) + 1), False
    raise _defectueux('en-tête')


def _webp(donnees, annule):
    (largeur, hauteur), _ = _taille_webp(donnees)
    _exiger(largeur, hauteur, 4, 1, annule)
    with Image.open(io.BytesIO(donnees), formats=['WEBP']) as im:
        pages = getattr(im, 'n_frames', 1)
        exif, icc = im.getexif(), im.info.get('icc_profile')
        im.load()
        a = np.array(im)
    compression = 'VP8L' if b'VP8L' in bytes(donnees[:4096]) else 'VP8'
    return _sortie(a, exif.get(274, 1), icc, pages, False, ('WebP', compression, _resolution(exif)))


def _gif(donnees, annule):
    if len(donnees) < 13:
        raise _defectueux(textes.TRONQUE)
    largeur, hauteur = struct.unpack_from('<HH', donnees, 6)
    _exiger(largeur, hauteur, 4, 1, annule)
    with Image.open(io.BytesIO(donnees), formats=['GIF']) as im:
        _exiger(*im.size, 4, 1, annule)
        icc = im.info.get('icc_profile')
        transparente = 'transparency' in im.info
        im.load()
        if im.mode in ('L', '1'):
            image = im.convert('LA' if transparente else 'L')
        else:
            image = im.convert('RGBA' if transparente or im.mode == 'RGBA' else 'RGB')
        a = np.array(image)
        pages = getattr(im, 'n_frames', 1)
    return _sortie(a, 1, icc, pages, False, ('GIF', 'LZW', None))


# AVIF : boîtes ISOBMFF
def _boites(d, debut, fin):
    """(type, début du contenu, fin) des boîtes entre deux positions."""
    while debut + 8 <= fin:
        taille, genre = struct.unpack_from('>I4s', d, debut)
        tete = 8
        if taille == 1 and debut + 16 <= fin:
            taille, tete = struct.unpack_from('>Q', d, debut + 8)[0], 16
        elif taille == 0:
            taille = fin - debut
        if taille < tete or debut + taille > fin:
            return
        yield genre, debut + tete, debut + taille
        debut += taille


def _proprietes(d):
    """(propriétés de l'image principale, toutes les propriétés, alpha associé) ; une propriété : (type, octets)."""
    principale, toutes, associations, iref = 0, [], {}, b''
    for genre, a, b in _boites(d, 0, len(d)):
        if genre != b'meta':
            continue
        for g, x, y in _boites(d, a + 4, b):
            if g == b'pitm':
                principale = int.from_bytes(d[x + 4:y], 'big')
            elif g == b'iref':
                iref = bytes(d[x:y])
            elif g == b'iprp':
                for h, u, v in _boites(d, x, y):
                    if h == b'ipco':
                        toutes = [(t, bytes(d[i:j])) for t, i, j in _boites(d, u, v)]
                    elif h == b'ipma':
                        version, large = d[u], d[u + 3] & 1
                        nombre, p = struct.unpack_from('>I', d, u + 4)[0], u + 8
                        for _ in range(min(nombre, 100_000)):
                            n = 4 if version else 2
                            item, p = int.from_bytes(d[p:p + n], 'big'), p + n
                            liste, p = d[p], p + 1
                            indices = []
                            for _ in range(liste):
                                n = 2 if large else 1
                                valeur, p = int.from_bytes(d[p:p + n], 'big'), p + n
                                indices.append(valeur & (0x7fff if large else 0x7f))
                            associations[item] = indices
    propres = [toutes[i - 1] for i in associations.get(principale, []) if 0 < i <= len(toutes)]
    return propres, toutes, b'prem' in iref


def _chercher(d, genre):
    """Contenu de la première boîte `genre` de la description d'une séquence."""
    i = bytes(d).find(genre)
    if i < 4:
        return None
    taille = struct.unpack_from('>I', d, i - 4)[0]
    return bytes(d[i + 4:i - 4 + taille])


def _avif(donnees, annule):
    import imagecodecs

    propres, toutes, premul = _proprietes(donnees)
    if any(t == b'clap' for t, _ in propres):
        raise Illisible(textes.RECADRAGE)
    av1c = next((v for t, v in [*propres, *toutes] if t == b'av1C'), None) or _chercher(donnees, b'av1C')
    if av1c is None or len(av1c) < 3:
        raise Illisible(textes.FORMAT)
    bits = (12 if av1c[2] & 0x20 else 10) if av1c[2] & 0x40 else 8
    couleurs = [v for t, v in propres if t == b'colr']
    if not couleurs and (sequence := _chercher(donnees, b'colr')):
        couleurs = [sequence]
    nclx = next((v for v in couleurs if v[:4] == b'nclx'), None)
    for t, v in propres:
        if t == b'ispe' and len(v) >= 12:
            _exiger(*struct.unpack_from('>II', v, 4), 4, 1 + (bits > 8), annule)
    with Image.open(io.BytesIO(donnees), formats=['AVIF']) as im:
        _exiger(*im.size, 4, 1 + (bits > 8), annule)
        pages = getattr(im, 'n_frames', 1)
        exif, icc = im.getexif(), im.info.get('icc_profile')    # l'orientation de l'EXIF redit irot et imir
    profil = icc
    if nclx:
        primaires, transfert = struct.unpack_from('>HH', nclx, 4)
        _refuser_hdr(transfert, icc)
        if not icc:
            profil = couleur.profil_nclx({'color_primaries': primaires, 'transfer_characteristics': transfert})
    else:
        _refuser_hdr(None, icc)
    a = imagecodecs.avif_decode(bytes(donnees), index=0, numthreads=noyau.FILS)
    if a.ndim == 4:
        a = a[0]
    if (a.ndim == 2 or a.shape[2] == 2) and isinstance(profil, couleur.Profil):
        profil = couleur.SRGB    # gris : pas de profil RVB à reporter
    return _sortie(a, exif.get(274, 1), profil, pages, premul, ('AVIF', 'AV1', _resolution(exif)), bits)


def _jxl(donnees, annule):
    if jxl.bibliotheque() is None:
        raise Illisible(textes.FORMAT)
    try:
        with jxl.Lecture(donnees, jxl.INFOS | jxl.COULEUR | jxl.IMAGE) as lecture:
            infos = icc = transfert = a = None
            large = False
            while True:
                evenement = lecture.suivant()
                if evenement == jxl.INFOS:
                    infos = lecture.infos()
                    canaux = infos.couleurs + bool(infos.alpha_bits)
                    octets = 4 if infos.exposant else 2 if infos.bits > 8 else 1
                    if infos.bits > 16 and not infos.exposant:
                        raise Illisible(textes.PROFONDEUR.format(infos.bits))
                    _exiger(infos.largeur, infos.hauteur, canaux, octets, annule)
                elif evenement == jxl.COULEUR:
                    large = not infos.profil_origine and not infos.exposant and lecture.elargir()
                    icc, transfert = lecture.profil()
                    if icc and icc[16:20] == b'CMYK':
                        raise Illisible(textes.CMJN)
                    _refuser_hdr(transfert, icc)
                elif evenement == jxl.TAMPON:
                    largeur, hauteur = infos.largeur, infos.hauteur
                    if infos.orientation > 4:    # libjxl applique l'orientation
                        largeur, hauteur = hauteur, largeur
                    genre = jxl.FLOTTANT if infos.exposant else jxl.MOT if infos.bits > 8 or large else jxl.OCTET
                    a = lecture.destination((hauteur, largeur, canaux), genre, origine=not large)
                else:
                    break    # première image complète, ou fin
        if a is None or evenement != jxl.IMAGE:
            raise _defectueux(textes.TRONQUE)
        pages = jxl.nombre_d_images(donnees) if infos.animation else 1
    except ValueError as e:
        raise _defectueux(textes.TRONQUE if str(e) == 'incomplet' else textes.DONNEES) from e
    # pixels rendus dans d'autres primaires que celles du fichier : voir jxl.elargir
    genre = ('JPEG XL', 'JPEG XL', None, *((textes.JXL_TRANSPOSE,) if large else ()))
    premul = bool(infos.alpha_associe)
    if not infos.exposant:
        return _sortie(a, 1, icc, pages, premul, genre, 16 if large else infos.bits)
    alpha = (1 if premul else 2) if infos.alpha_bits else 0
    e = etalement.etaler(a, alpha, annule)
    identite = (e.bas, e.haut) == (0.0, 1.0)
    if alpha == 1 and not identite:
        raise Illisible(textes.ALPHA_ASSOCIE)
    mention = textes.ETALE.format(textes.nombre(e.bas), textes.nombre(e.haut))
    if e.nan:
        mention += textes.NON_NUMERIQUES.format(e.nan)
    if e.infinis:
        mention += textes.NON_FINIS.format(e.infinis)
    origine = Origine(a, textes.BITS_FLOTTANTS.format(infos.bits), mention, echelle=(e.bas, e.haut))
    return e.ecran, 1, icc if identite else None, pages, alpha, False, genre, origine


# JPEG 2000
def _entete_jp2(d):
    """(position du flux de codes, profil ICC, espace énuméré, définitions des canaux)."""
    if bytes(d[:4]) == b'\xff\x4f\xff\x51':
        return 0, None, None, []
    flux, icc, espace, canaux = None, None, None, []
    for genre, a, b in _boites(d, 0, len(d)):
        if genre == b'jp2c':
            flux = a
        elif genre == b'jp2h':
            for g, x, y in _boites(d, a, b):
                if g == b'colr' and espace is None and icc is None:
                    if d[x] == 1:
                        espace = struct.unpack_from('>I', d, x + 3)[0]
                    else:
                        icc = bytes(d[x + 3:y])
                elif g == b'cdef':
                    canaux = [struct.unpack_from('>HHH', d, x + 2 + 6 * k)
                              for k in range(struct.unpack_from('>H', d, x)[0])]
    if flux is None:
        raise _defectueux(textes.TRONQUE)
    return flux, icc, espace, canaux


def _sans_conversion(d):
    """JP2 dont le décodeur ignore le profil : sinon il convertit les valeurs vers sRGB."""
    d = bytearray(d)
    for genre, a, b in _boites(d, 0, len(d)):
        if genre == b'jp2h':
            for g, x, _ in _boites(d, a, b):
                if g == b'colr' and d[x] != 1:
                    d[x] = 0    # méthode inconnue : boîte sautée
    return bytes(d)


def _jp2(donnees, annule):
    import imagecodecs

    flux, icc, espace, definitions = _entete_jp2(donnees)
    if len(donnees) < flux + 45 or bytes(donnees[flux:flux + 4]) != b'\xff\x4f\xff\x51':
        raise _defectueux(textes.TRONQUE)
    x1, y1, x0, y0 = struct.unpack_from('>IIII', donnees, flux + 8)
    n = struct.unpack_from('>H', donnees, flux + 40)[0]
    if not 0 < n <= 4 or x1 <= x0 or y1 <= y0:
        raise Illisible(textes.FORMAT)
    composantes = {bytes(donnees[flux + 42 + 3 * k:flux + 45 + 3 * k]) for k in range(n)}
    profondeur, pas_x, pas_y = next(iter(composantes))
    bits = (profondeur & 0x7f) + 1
    # canaux de profondeurs différentes, signés, sous-échantillonnés, CMJN ou YCC : le décodeur ne les rend pas
    if len(composantes) != 1 or profondeur & 0x80 or (pas_x, pas_y) != (1, 1) or bits > 16 or espace in (12, 18):
        raise Illisible(textes.FORMAT)
    premul = False
    for canal, genre, _ in definitions:
        if genre in (1, 2):
            if canal != n - 1:
                raise Illisible(textes.FORMAT)
            premul = genre == 2
    _exiger(x1 - x0, y1 - y0, n, 1 + (bits > 8), annule)
    a = imagecodecs.jpeg2k_decode(_sans_conversion(donnees) if icc else bytes(donnees), numthreads=noyau.FILS)
    genre = ('JPEG 2000', 'JPEG 2000', None)
    if bits < 8:    # 1 à 7 bits : répétés sur 8, la valeur se retrouve par décalage
        porte = np.zeros_like(a)
        for d in range(8 - bits, -bits, -bits):
            porte |= a << d if d >= 0 else a >> -d
        a, genre = porte, (*genre, bits)
    return _sortie(a, 1, icc, 1, premul, genre, bits)


def decoder(famille, donnees, annule):
    lire = {'webp': _webp, 'gif': _gif, 'avif': _avif, 'jxl': _jxl, 'jp2': _jp2}[famille]
    try:
        return lire(donnees, annule)
    except (Illisible, Annule, MemoryError):
        raise
    except Exception as e:
        verifier(annule)
        raise _defectueux() from e
