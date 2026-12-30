"""Octets des conteneurs d'une copie : bloc EXIF, segments JPEG, morceaux PNG, boîtes JP2.

Fonctions pures : ni lecture ni écriture de fichier."""
import re
import struct
import zlib

from depoli import textes
from depoli.lecture import balises

# EXIF : un bloc TIFF petit-boutiste
_POINTEURS = (balises.EXIF, balises.GPS)


class Echec(Exception):
    """Cause courte, affichable."""


def _repertoire(entrees, debut):
    """Répertoire TIFF {balise: (type, nombre, octets)} posé à la position `debut`, sans suivant."""
    dehors = debut + 2 + 12 * len(entrees) + 4
    table, donnees = [], bytearray()
    for balise, (genre, nombre, valeur) in sorted(entrees.items()):
        if len(valeur) > 4:
            champ = struct.pack('<I', dehors + len(donnees))
            donnees += valeur + b'\0' * (len(valeur) % 2)
        else:
            champ = valeur.ljust(4, b'\0')
        table.append(struct.pack('<HHI4s', balise, genre, nombre, champ))
    return struct.pack('<H', len(entrees)) + b''.join(table) + bytes(4) + donnees


def bloc_exif(principal, exif, gps):
    """Bloc EXIF complet ; principal, exif, gps : {balise: (type, nombre, octets petit-boutistes)}."""
    principal = dict(principal)
    sous = [(b, d) for b, d in zip(_POINTEURS, (exif, gps), strict=True) if d]
    for balise, _ in sous:
        principal[balise] = (4, 1, bytes(4))
    position = 8 + len(_repertoire(principal, 8))
    suite = bytearray()
    for balise, repertoire in sous:
        principal[balise] = (4, 1, struct.pack('<I', position + len(suite)))
        suite += _repertoire(repertoire, position + len(suite))
    return b'II*\0\x08\0\0\0' + _repertoire(principal, 8) + suite


# JPEG
EXIF_JPEG = b'Exif\0\0'
XMP_JPEG = b'http://ns.adobe.com/xap/1.0/\0'
SEGMENT = 65533              # contenu d'un segment, au plus
ICC_MORCEAU = SEGMENT - 14
IPTC_MAXI = SEGMENT - 30


def segments_jpeg(d):
    """[(marqueur, position, longueur totale)] des segments avant les données compressées."""
    if d[:2] != b'\xff\xd8':
        raise Echec(textes.METADONNEES)
    i, sortie = 2, []
    while i + 4 <= len(d) and d[i] == 0xff:
        marqueur = d[i + 1]
        if marqueur == 0xff:
            i += 1
            continue
        if marqueur in (0xda, 0xd9):
            break
        if marqueur == 0x01 or 0xd0 <= marqueur <= 0xd7:
            i += 2
            continue
        longueur = 2 + int.from_bytes(d[i + 2:i + 4], 'big')
        sortie.append((marqueur, i, longueur))
        i += longueur
    return sortie


def _segment(marqueur, contenu):
    return struct.pack('>BBH', 0xff, marqueur, len(contenu) + 2) + contenu


def jpeg_habille(d, exif=None, xmp=None, icc=None, iptc=None, densite=None):
    """JPEG neuf avec ses métadonnées après l'en-tête JFIF. densite : (x, y, unité JFIF)."""
    ajouts = []
    if exif:
        ajouts.append(_segment(0xe1, EXIF_JPEG + exif))
    if xmp:
        ajouts.append(_segment(0xe1, XMP_JPEG + xmp))
    if icc:
        total = -(-len(icc) // ICC_MORCEAU)
        for k in range(total):
            morceau = icc[k * ICC_MORCEAU:(k + 1) * ICC_MORCEAU]
            ajouts.append(_segment(0xe2, b'ICC_PROFILE\0' + bytes((k + 1, total)) + morceau))
    if iptc:
        bloc = b'8BIM\x04\x04\0\0' + struct.pack('>I', len(iptc)) + iptc + b'\0' * (len(iptc) % 2)
        ajouts.append(_segment(0xed, b'Photoshop 3.0\0' + bloc))
    d = bytearray(d)
    apres = 2
    for marqueur, i, longueur in segments_jpeg(d):
        if marqueur != 0xe0:
            break
        apres = i + longueur
        if densite and d[i + 4:i + 9] == b'JFIF\0':
            d[i + 11:i + 16] = struct.pack('>BHH', densite[2], *densite[:2])
    return bytes(d[:apres]) + b''.join(ajouts) + bytes(d[apres:])


def poser_xmp(xmp, orientation):
    """XMP dont tiff:Orientation dit `orientation` ; même longueur."""
    chiffre = str(orientation).encode()
    for motif in (rb'(tiff:Orientation\s*=\s*["\'])[0-9](?=["\'])', rb'(<tiff:Orientation>\s*)[0-9](?=\s*<)'):
        xmp = re.sub(motif, lambda m: m[1] + chiffre, xmp)
    return xmp


def _balise_orientation(tiff, ordre, position, orientation, seulement=None):
    """Écrit `orientation` dans la balise 274 du répertoire à `position` ; seulement : si elle valait cela.
    Rend (valeur trouvée ou None, position du suivant)."""
    total = struct.unpack_from(ordre + 'H', tiff, position)[0]
    trouvee = None
    for k in range(total):
        i = position + 2 + 12 * k
        balise, genre, nombre = struct.unpack_from(ordre + 'HHI', tiff, i)
        if balise == 274:
            trouvee = struct.unpack_from(ordre + ('I' if genre == 4 else 'H'), tiff, i + 8)[0]
            if seulement not in (None, trouvee):
                continue
            if genre not in (3, 4) or nombre != 1:
                struct.pack_into(ordre + 'HI', tiff, i + 2, 3, 1)
                genre = 3
            tiff[i + 8:i + 12] = bytes(4)
            struct.pack_into(ordre + ('H' if genre == 3 else 'I'), tiff, i + 8, orientation)
    return trouvee, position + 2 + 12 * total


def _exif_tourne(tiff, ancienne, orientation):
    """Bloc EXIF dont l'orientation dit `orientation`. Sans balise, le répertoire principal est recopié en fin de
    bloc avec elle : aucune autre position ne change."""
    tiff = bytearray(tiff)
    ordre = {b'II': '<', b'MM': '>'}.get(bytes(tiff[:2]))
    if ordre is None:
        raise Echec(textes.METADONNEES)
    position = struct.unpack_from(ordre + 'I', tiff, 4)[0]
    trouvee, fin = _balise_orientation(tiff, ordre, position, orientation)
    suivant = struct.unpack_from(ordre + 'I', tiff, fin)[0]
    # la miniature ne suit que si elle était rangée comme l'image : debout à part, elle le reste
    if suivant and suivant + 2 <= len(tiff):
        try:
            _balise_orientation(tiff, ordre, suivant, orientation, ancienne if trouvee is None else trouvee)
        except struct.error:
            pass
    if trouvee is not None:
        return bytes(tiff)
    entrees = [bytes(tiff[position + 2 + 12 * k:position + 14 + 12 * k]) for k in range((fin - position - 2) // 12)]
    entrees.append(struct.pack(ordre + 'HHIH2x', 274, 3, 1, orientation))
    entrees.sort(key=lambda e: struct.unpack_from(ordre + 'H', e)[0])
    tiff += b'\0' * (len(tiff) % 2)
    struct.pack_into(ordre + 'I', tiff, 4, len(tiff))
    tiff += struct.pack(ordre + 'H', len(entrees)) + b''.join(entrees) + struct.pack(ordre + 'I', suivant)
    return bytes(tiff)


def _mpf(d, depuis, ajout):
    """Index des images d'un MPO après insertion de `ajout` octets à la position `depuis`."""
    for marqueur, i, _ in segments_jpeg(d):
        if marqueur != 0xe2 or d[i + 4:i + 8] != b'MPF\0':
            continue
        base = i + 8
        ordre = '<' if d[base:base + 2] == b'II' else '>'
        position = base + struct.unpack_from(ordre + 'I', d, base + 4)[0]
        for k in range(struct.unpack_from(ordre + 'H', d, position)[0]):
            balise, _, octets, valeur = struct.unpack_from(ordre + 'HHII', d, position + 2 + 12 * k)
            if balise != 0xb002:
                continue
            for n in range(octets // 16):
                entree = base + valeur + 16 * n
                taille, place = struct.unpack_from(ordre + 'II', d, entree + 4)
                if n == 0:    # la première image contient l'ajout
                    struct.pack_into(ordre + 'I', d, entree + 4, taille + ajout)
                elif place and i < depuis:    # l'index reste en place, les images suivantes reculent
                    struct.pack_into(ordre + 'I', d, entree + 8, place + ajout)


def jpeg_tourne(d, ancienne, orientation):
    """Le même JPEG, orientation changée : données compressées et métadonnées inchangées.

    Le XMP étendu n'est pas touché : le XMP principal en porte le condensat MD5."""
    d = bytearray(d)
    try:
        exif = None
        segments = segments_jpeg(d)
        for marqueur, i, longueur in segments:
            if marqueur != 0xe1:
                continue
            contenu = bytes(d[i + 4:i + longueur])
            if contenu.startswith(EXIF_JPEG):
                exif = exif or (i, longueur)
            elif contenu.startswith(XMP_JPEG):
                d[i + 4:i + longueur] = poser_xmp(contenu, orientation)
        if exif:
            i, longueur = exif
            neuf = EXIF_JPEG + _exif_tourne(d[i + 10:i + longueur], ancienne, orientation)
        else:
            i, longueur = 2, 0
            for marqueur, place, taille in segments:
                if marqueur != 0xe0:
                    break
                i = place + taille
            neuf = EXIF_JPEG + bloc_exif({274: (3, 1, struct.pack('<H', orientation))}, {}, {})
        if len(neuf) > SEGMENT:
            raise Echec(textes.EXIF_PLEIN)
        segment = _segment(0xe1, neuf)
        ajout = len(segment) - longueur
        if ajout:
            _mpf(d, i, ajout)
        d[i:i + longueur] = segment
    except (struct.error, IndexError):
        raise Echec(textes.METADONNEES) from None
    return bytes(d)


# PNG
def _morceau(genre, contenu):
    return struct.pack('>I', len(contenu)) + genre + contenu + struct.pack('>I', zlib.crc32(genre + contenu))


def png_habille(d, exif=None, xmp=None, icc=None, phys=None):
    """phys : (x, y, unité PNG). Les morceaux suivent IHDR."""
    ajouts = []
    if icc:
        ajouts.append(_morceau(b'iCCP', b'ICC\0\0' + zlib.compress(icc)))
    if phys:
        ajouts.append(_morceau(b'pHYs', struct.pack('>IIB', *phys)))
    if exif:
        ajouts.append(_morceau(b'eXIf', exif))
    if xmp:
        ajouts.append(_morceau(b'iTXt', b'XML:com.adobe.xmp\0\0\0\0\0' + xmp))
    fin = 8 + 25    # signature et IHDR
    return b''.join([d[:fin], *ajouts, memoryview(d)[fin:]])


# WebP
def webp_habille(d, largeur, hauteur, alpha, exif=None, xmp=None, icc=None):
    """d : WebP sans perte nu. alpha : l'annonce, que libwebp retire d'une image tout opaque, rendue en trois
    canaux, est rétablie. Profil et métadonnées demandent le conteneur étendu (VP8X)."""
    if d[12:16] != b'VP8L':
        raise Echec(textes.VERIFICATION)
    flux = bytearray(d[12:])
    if alpha:
        flux[12] |= 0x10    # bit 28 après la signature : alpha utilisé
    morceaux = [flux]
    if exif or xmp or icc:
        drapeaux = 0x20 * bool(icc) | 0x10 * alpha | 0x08 * bool(exif) | 0x04 * bool(xmp)
        etendu = bytes((drapeaux, 0, 0, 0)) + (largeur - 1).to_bytes(3, 'little') + (hauteur - 1).to_bytes(3, 'little')
        morceaux = [_riff(b'VP8X', etendu), _riff(b'ICCP', icc), flux, _riff(b'EXIF', exif), _riff(b'XMP ', xmp)]
    corps = b''.join(morceaux)
    return b'RIFF' + struct.pack('<I', len(corps) + 4) + b'WEBP' + corps


def _riff(genre, contenu):
    return genre + struct.pack('<I', len(contenu)) + contenu + b'\0' * (len(contenu) % 2) if contenu else b''


# JP2
def _boite(genre, contenu):
    return struct.pack('>I4s', len(contenu) + 8, genre) + contenu


def _boites(d, debut, fin):
    while debut + 8 <= fin:
        taille, genre = struct.unpack_from('>I4s', d, debut)
        tete = 8
        if taille == 1:
            taille, tete = struct.unpack_from('>Q', d, debut + 8)[0], 16
        elif taille == 0:
            taille = fin - debut
        if taille < tete:
            raise Echec(textes.VERIFICATION)
        yield genre, debut, debut + tete, debut + taille
        debut += taille


def _capture(parametre):
    """(numérateur, dénominateur 1, exposant) d'une résolution en points par mètre."""
    exposant = 0
    while parametre / 10 ** exposant > 65535:
        exposant += 1
    return max(1, round(parametre / 10 ** exposant)), exposant


def jp2_habille(d, exif=None, xmp=None, icc=None, iptc=None, metre=None, premul=False):
    """metre : (x, y) en points par mètre ; premul : l'alpha est associé."""
    sortie = []
    for genre, debut, contenu, fin in _boites(d, 0, len(d)):
        if genre == b'jp2h':
            entetes = []
            for g, a, b, c in _boites(d, contenu, fin):
                if g == b'colr' and icc:
                    entetes.append(_boite(b'colr', b'\x02\0\0' + icc))
                elif g == b'cdef' and premul:    # type 1, alpha : devient 2, alpha associé
                    octets = bytearray(d[b:c])
                    for k in range(struct.unpack_from('>H', octets)[0]):
                        if octets[4 + 6 * k:6 + 6 * k] == b'\0\x01':
                            octets[4 + 6 * k:6 + 6 * k] = b'\0\x02'
                    entetes.append(_boite(b'cdef', bytes(octets)))
                else:
                    entetes.append(d[a:c])
            if metre:
                (x, ex), (y, ey) = map(_capture, metre)
                entetes.append(_boite(b'res ', _boite(b'resc', struct.pack('>HHHHbb', y, 1, x, 1, ey, ex))))
            sortie.append(_boite(b'jp2h', b''.join(entetes)))
            for uuid, octets in ((balises.UUID_EXIF, exif), (balises.UUID_XMP, xmp), (balises.UUID_IPTC, iptc)):
                if octets:
                    sortie.append(_boite(b'uuid', uuid + octets))
        else:
            sortie.append(memoryview(d)[debut:fin])
    return b''.join(sortie)
