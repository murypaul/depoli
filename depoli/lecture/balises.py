"""Structures TIFF, et métadonnées d'un TIFF, JPEG, PNG ou HEIF à reprendre dans une copie. Lecture seule.

Les entrées sont rendues telles quelles, {balise: (type TIFF, nombre, octets petit-boutistes)}."""
import io
import os
import re
import struct
import zlib
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from depoli import textes
from depoli.lecture import courants, elagage, formats

# répertoire principal : description, appareil, logiciel, date, auteur, droits, XMP, IPTC, champs de Windows
REPRISES = (269, 270, 271, 272, 285, 305, 306, 315, 316, 700, 18246, 18249, 33432, 33723,
            40091, 40092, 40093, 40094, 40095)
EXIF, GPS = 34665, 34853
# boîtes « uuid » d'un JP2
UUID_EXIF = b'JpgTiffExif->JP2'
UUID_XMP = bytes.fromhex('be7acfcb97a942e89c71999491e3afac')
UUID_IPTC = bytes.fromhex('33c7a4d2b81d4723a0baf1a3e097ad38')
# EXIF : note du fabricant (positions absolues), interopérabilité, dimensions (changent avec la rotation)
EXIF_LAISSEES = (37500, 40965, 40962, 40963)
# en plus, pour une partie de l'image : zone et place du sujet, remplissage (restes possibles d'une miniature)
EXIF_ROGNEES = (37396, 41492, 59932)
TAILLES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
_UNITES = {3: 2, 4: 4, 5: 4, 8: 2, 9: 4, 10: 4, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
ENTREE_MAXI = 64 << 20


class Illisibles(Exception):
    """Métadonnées présentes mais illisibles : la copie les perdrait."""


@dataclass
class Balises:
    principal: dict = field(default_factory=dict)    # tout le répertoire principal
    exif: dict = field(default_factory=dict)
    gps: dict = field(default_factory=dict)
    icc: bytes = None

    def nombre(self, balise, defaut=None):
        """Premier entier d'une entrée courte ou longue."""
        e = self.principal.get(balise)
        if e is None or e[0] not in (3, 4, 16):
            return defaut
        return int.from_bytes(e[2][:TAILLES[e[0]]], 'little')

    def reprises(self, rogne=False):
        """Entrées du répertoire principal à écrire dans la copie ; rogne : la copie ne garde qu'une partie."""
        sortie = {b: e for b, e in self.principal.items() if b in REPRISES}
        description = sortie.get(270)
        # description qui décrit les plans du fichier d'origine (tifffile, ImageJ, OME) : fausse dans la copie
        if description and (description[2].startswith((b'{"shape"', b'ImageJ=')) or b'<OME' in description[2][:2000]):
            del sortie[270]
        if 33723 not in sortie and 34377 in self.principal:
            iptc = _iptc_photoshop(self.principal[34377][2])
            if iptc:
                sortie[33723] = (7, len(iptc), iptc)
        if 700 in sortie:
            xmp = droit(sortie[700][2])
            sortie[700] = (1, len(xmp), xmp)
        if rogne:
            for balise, genre, filtrer in ((700, 1, elagage.xmp), (33723, 7, elagage.iptc)):
                if balise in sortie:
                    octets = filtrer(sortie[balise][2])
                    if not octets:
                        del sortie[balise]
                    elif octets != sortie[balise][2]:
                        sortie[balise] = (genre, len(octets), octets)
        return sortie


def droit(xmp):
    """XMP dont l'orientation dit « debout », comme les pixels de la copie."""
    xmp = re.sub(rb'(tiff:Orientation\s*=\s*["\'])[2-8]', rb'\g<1>1', xmp)
    return re.sub(rb'(<tiff:Orientation>\s*)[2-8]', rb'\g<1>1', xmp)


def _iptc_photoshop(octets):
    """Ressource 0x0404 (IPTC) d'un bloc Photoshop, ou None."""
    i = 0
    while octets[i:i + 4] == b'8BIM' and i + 7 <= len(octets):
        numero = int.from_bytes(octets[i + 4:i + 6], 'big')
        i += 6 + (octets[i + 6] + 2 & ~1)    # nom Pascal, complété à une longueur paire
        taille = int.from_bytes(octets[i:i + 4], 'big')
        if numero == 0x0404:
            return octets[i + 4:i + 4 + taille]
        i += 4 + (taille + 1 & ~1)
    return None


def _boutisme(octets, genre):
    n = _UNITES.get(genre)
    return np.frombuffer(octets, f'>u{n}').astype(f'<u{n}').tobytes() if n else octets


def repertoire(f, ordre, position, gros):
    """{balise: (type, nombre, octets)} du répertoire TIFF à `position` du fichier ouvert `f`."""
    def lire(p, n):
        f.seek(p)
        octets = f.read(n)
        if len(octets) != n:
            raise Illisibles
        return octets

    f_nombre, f_entree, f_valeur = ('Q', 'HHQ8s', 'Q') if gros else ('H', 'HHI4s', 'I')
    largeur = struct.calcsize(ordre + f_nombre)
    total = struct.unpack(ordre + f_nombre, lire(position, largeur))[0]
    pas = struct.calcsize(ordre + f_entree)
    if total > 4096:
        raise Illisibles
    table = lire(position + largeur, total * pas)
    sortie = {}
    for k in range(total):
        balise, genre, nombre, valeur = struct.unpack_from(ordre + f_entree, table, k * pas)
        taille = TAILLES.get(genre, 0) * nombre
        if not taille or taille > ENTREE_MAXI or balise in (273, 279, 324, 325):    # positions des pixels
            continue
        if taille > len(valeur):
            try:
                valeur = lire(struct.unpack(ordre + f_valeur, valeur)[0], taille)
            except (Illisibles, OSError, OverflowError):
                continue    # une entrée abîmée ne fait pas perdre les autres
        valeur = valeur[:taille]
        sortie[balise] = (genre, nombre, _boutisme(valeur, genre) if ordre == '>' else valeur)
    return sortie


def entete(f):
    """(ordre, position du premier répertoire, BigTIFF) d'une structure TIFF."""
    f.seek(0)
    tete = f.read(16)
    ordre = {b'II': '<', b'MM': '>'}.get(tete[:2])
    if ordre is None or len(tete) < 8:
        raise Illisibles
    gros = struct.unpack_from(ordre + 'H', tete, 2)[0] == 43
    return ordre, struct.unpack_from(ordre + ('Q' if gros else 'I'), tete, 8 if gros else 4)[0], gros


def _tiff(f):
    ordre, position, gros = entete(f)
    sortie = Balises(principal=repertoire(f, ordre, position, gros))
    for balise, nom in ((EXIF, 'exif'), (GPS, 'gps')):
        e = sortie.principal.get(balise)
        if e:
            try:
                sous = repertoire(f, ordre, int.from_bytes(e[2][:TAILLES[e[0]]], 'little'), gros)
            except (Illisibles, struct.error):
                raise Illisibles from None
            setattr(sortie, nom, sous)
    if 34675 in sortie.principal:
        sortie.icc = sortie.principal[34675][2]
    return sortie


def _bloc_exif(octets):
    """EXIF d'un JPEG ou d'un PNG : une petite structure TIFF."""
    if not octets:
        return Balises()
    if octets.startswith(b'Exif\0\0'):
        octets = octets[6:]
    try:
        return _tiff(io.BytesIO(octets))
    except struct.error:
        raise Illisibles from None


def _ajouter(sortie, balise, octets, genre=1):
    if octets:
        sortie.principal[balise] = (genre, len(octets), octets)


def _jpeg(chemin):
    with Image.open(chemin) as im:
        sortie = _bloc_exif(im.info.get('exif'))
        _ajouter(sortie, 700, im.info.get('xmp'))
        _ajouter(sortie, 33723, (im.info.get('photoshop') or {}).get(0x0404), 7)
        sortie.icc = im.info.get('icc_profile')
    return sortie


def _heif(chemin):
    """Image principale, sans la décoder."""
    fichier_ = formats.pillow_heif().open_heif(chemin, convert_hdr_to_8bit=False)
    info = fichier_[fichier_.primary_index].info
    sortie = _bloc_exif(info.get('exif'))
    _ajouter(sortie, 700, info.get('xmp'))
    sortie.icc = info.get('icc_profile')
    return sortie


def _png(f):
    """Blocs du PNG, sans décoder l'image."""
    f.seek(8)
    exif, icc, textes_png = None, None, {}
    while len(tete := f.read(8)) == 8:
        taille, genre = struct.unpack('>I4s', tete)
        if genre not in (b'eXIf', b'iCCP', b'tEXt', b'zTXt', b'iTXt') or taille > ENTREE_MAXI:
            f.seek(taille + 4, 1)
            continue
        octets = f.read(taille)
        f.seek(4, 1)
        try:
            if genre == b'eXIf':
                exif = octets
                continue
            cle, reste = octets.split(b'\0', 1)
            if genre == b'iCCP':
                icc = zlib.decompress(reste[1:])
                continue
            if genre == b'tEXt':
                texte = reste.decode('latin-1').encode()
            elif genre == b'zTXt':
                texte = zlib.decompress(reste[1:]).decode('latin-1').encode()
            else:    # iTXt : déjà en UTF-8
                compresse, reste = reste[0], reste[2:]
                texte = reste.split(b'\0', 2)[2]
                texte = zlib.decompress(texte) if compresse else texte
        except (ValueError, IndexError, zlib.error):
            raise Illisibles from None
        textes_png[cle] = texte
    sortie = _bloc_exif(exif)
    sortie.icc = icc
    _ajouter(sortie, 700, textes_png.get(b'XML:com.adobe.xmp'))
    for cle, balise in ((b'Description', 270), (b'Author', 315), (b'Copyright', 33432), (b'Software', 305)):
        if balise not in sortie.principal and textes_png.get(cle):
            _ajouter(sortie, balise, textes_png[cle] + b'\0', 2)
    return sortie


def _pillow(chemin, format_):
    """WebP, AVIF, GIF, sans les décoder."""
    with Image.open(chemin, formats=[format_]) as im:
        sortie = _bloc_exif(im.info.get('exif'))
        _ajouter(sortie, 700, im.info.get('xmp'))
        sortie.icc = im.info.get('icc_profile')
    return sortie


def _boites(f):
    """JPEG XL et JP2 en conteneur : EXIF, XMP et IPTC de leurs boîtes."""
    exif, xmp, iptc = None, None, None
    fin = f.seek(0, os.SEEK_END)
    position = 0
    while position + 8 <= fin:
        f.seek(position)
        taille, genre = struct.unpack('>I4s', f.read(8))
        tete = 8
        if taille == 1:
            taille, tete = struct.unpack('>Q', f.read(8))[0], 16
        elif taille == 0:
            taille = fin - position
        if taille < tete:
            break
        if genre in (b'Exif', b'xml ', b'brob') and taille - tete <= ENTREE_MAXI:
            octets = f.read(taille - tete)
            if genre == b'brob' and octets[:4] in (b'Exif', b'xml '):
                raise Illisibles    # compressées : la copie les perdrait
            if genre == b'Exif' and len(octets) > 4:
                exif = octets[4 + int.from_bytes(octets[:4], 'big'):]
            elif genre == b'xml ':
                xmp = octets
        elif genre == b'uuid' and 16 <= taille - tete <= ENTREE_MAXI:    # JP2
            uuid, octets = f.read(16), f.read(taille - tete - 16)
            if uuid == UUID_EXIF:
                exif = octets
            elif uuid == UUID_XMP:
                xmp = octets
            elif uuid == UUID_IPTC:
                iptc = octets
        position += taille
    sortie = _bloc_exif(exif)
    _ajouter(sortie, 700, xmp)
    _ajouter(sortie, 33723, iptc, 7)
    return sortie


def lire(chemin):
    """Balises de `chemin`. Lève Illisibles, ou OSError."""
    with open(chemin, 'rb') as f:
        tete = f.read(32)
        try:
            if tete[4:12] == b'ftypcrx ' or tete[:8] == b'FUJIFILM':
                from depoli.lecture import bruts

                return bruts.metadonnees(chemin)
            if tete[:4] == b'8BPS':
                from depoli.lecture import retouche

                return retouche.metadonnees(f)
            if tete[:2] in (b'II', b'MM'):
                return _tiff(f)
            if tete[:8] == b'\x89PNG\r\n\x1a\n':
                return _png(f)
            if tete[:3] == b'\xff\xd8\xff':
                return _jpeg(chemin)
            famille = courants.reconnaitre(tete)
            if famille in ('webp', 'avif', 'gif'):
                return _pillow(chemin, famille.upper())
            if famille and tete[4:8] in (b'JXL ', b'jP  '):
                return _boites(f)
            if tete[4:8] == b'ftyp':
                return _heif(chemin)
        except (struct.error, SyntaxError, ValueError, RuntimeError, EOFError) as e:
            raise Illisibles(textes.FORMAT) from e
    return Balises()
