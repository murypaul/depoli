"""Décodage des BMP. Pillow tronque l'extension des canaux de 5 et 6 bits et confond certaines palettes de gris."""
import struct

import numpy as np

from depoli import couleur, textes
from depoli.lecture import memoire
from depoli.lecture.erreurs import Illisible, verifier

ENTETES = (12, 40, 52, 56, 64, 108, 124)
AUCUNE, RLE8, RLE4, MASQUES, MASQUES_ALPHA = 0, 1, 2, 3, 6
PAR_DEFAUT = {16: (0x7c00, 0x3e0, 0x1f, 0), 32: (0xff0000, 0xff00, 0xff, 0)}
SRGB, INCORPORE = 0x73524742, 0x4d424544    # espace déclaré par un en-tête V4 ou V5


def _tronque():
    return Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))


def _bits(masque):
    """Largeur du canal que désigne le masque ; Illisible s'il a des trous."""
    masque >>= (masque & -masque).bit_length() - 1 if masque else 0
    if masque & (masque + 1):
        raise Illisible(textes.FORMAT)
    return masque.bit_length()


def _canaux(mots, masques, dtype):
    """Champs de bits étendus à tout le type : le maximum reste le maximum."""
    maxi, sortie = np.iinfo(dtype).max, np.empty((*mots.shape, len(masques)), dtype)
    for c, masque in enumerate(masques):
        plein = (1 << _bits(masque)) - 1
        valeurs = (mots & masque) >> ((masque & -masque).bit_length() - 1)
        sortie[:, :, c] = (valeurs.astype(np.uint64) * maxi + plein // 2) // plein
    return sortie


def _rle(donnees, largeur, hauteur, quatre, annule):
    """Indices (h, w), rangées dans l'ordre du fichier. Ce que le fichier saute vaut 0."""
    a, x, y, p = np.zeros((hauteur, largeur), np.uint8), 0, 0, 0
    while True:
        if p + 2 > len(donnees):
            raise _tronque()
        nombre, valeur = donnees[p], donnees[p + 1]
        p += 2
        if nombre:    # une répétition
            indices = np.resize((valeur >> 4, valeur & 15), nombre) if quatre else valeur
        elif valeur == 0:
            verifier(annule)
            x, y = 0, y + 1
            continue
        elif valeur == 1:    # fin de l'image
            return a
        elif valeur == 2:
            if p + 2 > len(donnees):
                raise _tronque()
            x, y, p = x + donnees[p], y + donnees[p + 1], p + 2
            continue
        else:    # des valeurs telles quelles, complétées à un nombre pair d'octets
            nombre, octets = valeur, (valeur + 1) // 2 if quatre else valeur
            indices = np.frombuffer(donnees, np.uint8, min(octets, len(donnees) - p), p)
            if len(indices) < octets:
                raise _tronque()
            if quatre:
                indices = np.stack([indices >> 4, indices & 15], 1).ravel()[:nombre]
            p += octets + octets % 2
        if y >= hauteur or x + nombre > largeur:
            raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES))
        a[y, x:x + nombre] = indices
        x += nombre


def _profil(donnees, entete):
    """Profil que déclare l'en-tête, ou None."""
    espace = struct.unpack_from('<I', donnees, 70)[0] if entete >= 108 else 0
    if espace == INCORPORE and entete >= 124:
        debut, taille = struct.unpack_from('<II', donnees, 126)
        return bytes(donnees[14 + debut:14 + debut + taille]) or None
    return couleur.SRGB if espace == SRGB else None


def decoder(donnees, annule):
    """Comme formats.decoder ; la résolution est en points par mètre."""
    try:
        debut, entete = struct.unpack_from('<II', donnees, 10)
        if entete not in ENTETES:
            raise Illisible(textes.FORMAT)
        compression, resolution, couleurs = AUCUNE, (0, 0), 0
        if entete == 12:
            largeur, hauteur, _, bits = struct.unpack_from('<HHHH', donnees, 18)
        else:
            largeur, hauteur, _, bits, compression, _, *resolution, couleurs = struct.unpack_from(
                '<iiHHIIiiI', donnees, 18)
        masques = PAR_DEFAUT.get(bits)
        if compression in (MASQUES, MASQUES_ALPHA) and bits in PAR_DEFAUT:
            avec_alpha = entete >= 56 and entete != 64 or compression == MASQUES_ALPHA
            masques = (*struct.unpack_from('<III', donnees, 54),
                       struct.unpack_from('<I', donnees, 66)[0] if avec_alpha else 0)
        elif (compression, bits) not in ((AUCUNE, 1), (AUCUNE, 4), (AUCUNE, 8), (AUCUNE, 16), (AUCUNE, 24),
                                         (AUCUNE, 32), (RLE8, 8), (RLE4, 4)):
            raise Illisible(textes.FORMAT)
        if any(m >> bits for m in masques or ()):
            raise Illisible(textes.FORMAT)
        if 14 + entete > len(donnees):
            raise _tronque()
        profil = _profil(donnees, entete)
    except struct.error:
        raise _tronque() from None
    renverse, hauteur = hauteur > 0, abs(hauteur)    # d'ordinaire, la première rangée du fichier est celle du bas
    if largeur <= 0 or not hauteur:
        raise Illisible(textes.FORMAT)
    larges = masques and max(map(_bits, masques)) or 8    # bits du canal le plus large
    dtype = np.uint16 if larges > 8 else np.uint8
    # avec les indices ou les mots du fichier, gardés le temps de la conversion
    memoire.exiger(memoire.besoin(largeur, hauteur, 4, dtype().itemsize) + largeur * hauteur * 8, annule)

    pas = (largeur * bits + 31) // 32 * 4
    if compression in (RLE4, RLE8):
        rangees = _rle(memoryview(donnees)[debut:], largeur, hauteur, compression == RLE4, annule)
    elif debut + pas * hauteur > len(donnees):
        raise _tronque()
    else:
        rangees = np.frombuffer(donnees, np.uint8, pas * hauteur, debut).reshape(hauteur, pas)
        if bits < 8:
            rangees = np.unpackbits(rangees, axis=1)[:, :largeur * bits]
            if bits == 4:
                rangees = np.packbits(rangees.reshape(hauteur, largeur, 4), axis=2)[:, :, 0] >> 4
    profondeur = 0
    if bits <= 8:
        pas_palette, place = (3, 26) if entete == 12 else (4, 14 + entete)
        nombre = min(couleurs or 1 << bits, 1 << bits, max(debut - place, 0) // pas_palette)
        palette = np.zeros((256, 3), np.uint8)    # une entrée absente est noire
        lue = np.frombuffer(donnees, np.uint8, nombre * pas_palette, place).reshape(nombre, pas_palette)
        palette[:nombre] = lue[:, 2::-1]
        grise = (palette == palette[:, :1]).all()
        a = palette[:, :1 if grise else 3][rangees[:, :largeur]]
    elif bits == 24:
        a = rangees[:, :3 * largeur].reshape(hauteur, largeur, 3)[:, :, ::-1]
    else:
        if not all(masques[:3]):
            raise Illisible(textes.FORMAT)
        mots = rangees.reshape(-1).view(f'<u{bits // 8}').reshape(hauteur, -1)[:, :largeur]
        a = _canaux(mots, masques if masques[3] else masques[:3], dtype)
        if masques[3] and not a[:, :, 3].any():    # canal déclaré mais jamais rempli : l'image serait invisible
            a = a[:, :, :3]
        if len({_bits(m) for m in masques[:3]}) == 1 and larges not in (8, 16):
            profondeur = larges
    a = np.ascontiguousarray(a[::-1] if renverse else a)
    genre = ('BMP', 'RLE' if compression in (RLE4, RLE8) else textes.AUCUNE, tuple(resolution), profondeur)
    return a, 1, profil, 1, 2 if a.shape[2] == 4 else 0, False, genre
