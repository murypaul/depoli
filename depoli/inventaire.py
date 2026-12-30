"""Ce qu'un fichier porte et qu'un fichier neuf écrit par Dépoli n'aura pas (E24.11). Lecture seule.

Seulement ce que le fichier contient : les balises, segments, morceaux et boîtes que l'écriture de copie.py ne
reprend pas. L'IPTC et les blocs trop grands, qui dépendent du format d'arrivée, sont dits par formats_copie.pertes."""
import io
import mmap
import struct

from depoli import conteneurs, textes
from depoli.lecture import balises, elagage

GEOTIFF = (33550, 33922, 34264, 34735, 34736, 34737)
GDAL = (42112, 42113)
# répertoire principal d'un TIFF : rangement des pixels, et ce que la copie écrit elle-même
ECRITES = {254, 255, 256, 257, 258, 259, 262, 266, 273, 274, 277, 278, 279, 280, 281, 282, 283, 284, 290, 291,
           296, 317, 320, 322, 323, 324, 325, 330, 338, 339, 340, 341, 347, 512, 513, 514, 515, 517, 518, 519, 520,
           521, 529, 530, 531, 532, 32997, 32998, 33723, 700, balises.EXIF, balises.GPS, 34675, *balises.REPRISES}
DIMENSIONS_EXIF = (40962, 40963)    # recalculables


def _repertoire(f, ordre, position, gros):
    """({balise: (type, nombre, champ)}, position du répertoire suivant), sans lire les valeurs."""
    f_nombre, f_entree, f_suivant = ('Q', 'HHQ8s', 'Q') if gros else ('H', 'HHI4s', 'I')
    f.seek(position)
    total = struct.unpack(ordre + f_nombre, f.read(struct.calcsize(ordre + f_nombre)))[0]
    if total > 4096:
        raise balises.Illisibles
    pas = struct.calcsize(ordre + f_entree)
    table = f.read(total * pas)
    entrees = {}
    for k in range(total):
        balise, genre, nombre, champ = struct.unpack_from(ordre + f_entree, table, k * pas)
        entrees[balise] = (genre, nombre, champ)
    taille = struct.calcsize(ordre + f_suivant)
    suite = f.read(taille)
    return entrees, struct.unpack(ordre + f_suivant, suite)[0] if len(suite) == taille else 0


def _pointe(ordre, entree):
    genre, _, champ = entree
    return int.from_bytes(champ[:balises.TAILLES.get(genre, 4)], 'little' if ordre == '<' else 'big')


def _exif_interne(f, ordre, position, gros):
    entrees, _ = _repertoire(f, ordre, position, gros)
    noms = []
    if 37500 in entrees:
        noms.append(textes.NOTE_FABRICANT)
    if 40965 in entrees:
        noms.append(textes.INTEROP)
    if any(e[0] > 12 for b, e in entrees.items() if b not in (37500, 40965, *DIMENSIONS_EXIF)):
        noms.append(textes.EXIF_AUTRES)
    return noms


def _principal(f, ordre, entrees, gros, bloc):
    """Noms perdus d'un répertoire principal ; bloc : EXIF d'un JPEG, PNG…, dont les autres balises sont nommées
    ensemble."""
    noms = []
    if balises.EXIF in entrees:
        noms += _exif_interne(f, ordre, _pointe(ordre, entrees[balises.EXIF]), gros)
    for balise, (genre, nombre, champ) in sorted(entrees.items()):
        if balise in ECRITES:
            if balise == 270:
                noms += _description(f, ordre, genre, nombre, champ, gros)
            continue
        if bloc:
            noms.append(textes.EXIF_AUTRES)
        elif balise in GEOTIFF:
            noms.append('GeoTIFF')
        elif balise in GDAL:
            noms.append('GDAL')
        elif balise in (34377, 37724):
            noms.append(textes.PHOTOSHOP)
        elif balise >= 32768:
            noms.append(textes.PRIVEES)
        else:
            noms.append(textes.TIFF_AUTRES)
    return noms


def _description(f, ordre, genre, nombre, champ, gros):
    """Une description d'ImageJ ou d'OME n'est pas reprise : elle porte parfois l'échelle."""
    octets = champ[:nombre]
    if nombre > len(champ):
        f.seek(struct.unpack(ordre + ('Q' if gros else 'I'), champ)[0])
        octets = f.read(min(nombre, 2000))
    if octets.startswith(b'ImageJ='):
        return [textes.DESCRIPTION.format('ImageJ')]
    return [textes.DESCRIPTION.format('OME')] if b'<OME' in octets else []


def _tiff(f, bloc=False):
    ordre, position, gros = balises.entete(f)
    entrees, suite = _repertoire(f, ordre, position, gros)
    noms = _principal(f, ordre, entrees, gros, bloc)
    if 34377 in entrees and not bloc:    # IPTC seul dans le bloc Photoshop : repris
        genre, nombre, champ = entrees[34377]
        f.seek(struct.unpack(ordre + ('Q' if gros else 'I'), champ)[0])
        if not _autres_ressources(f.read(min(nombre * balises.TAILLES.get(genre, 1), balises.ENTREE_MAXI))):
            noms.remove(textes.PHOTOSHOP)
    if bloc and suite:    # second répertoire d'un EXIF : la miniature
        noms.append(textes.VIGNETTE)
    return noms


def _autres_ressources(octets):
    """Vrai si un bloc Photoshop porte autre chose que l'IPTC."""
    i = 0
    while octets[i:i + 4] == b'8BIM' and i + 7 <= len(octets):
        numero = int.from_bytes(octets[i + 4:i + 6], 'big')
        i += 6 + (octets[i + 6] + 2 & ~1)
        taille = int.from_bytes(octets[i:i + 4], 'big')
        if numero != 0x0404:
            return True
        i += 4 + (taille + 1 & ~1)
    return i < len(octets.rstrip(b'\0'))


def _exif(octets):
    if octets.startswith(b'Exif\0\0'):
        octets = octets[6:]
    return _tiff(io.BytesIO(octets), bloc=True) if octets else []


def _jpeg(d):
    noms, segments = [], conteneurs.segments_jpeg(d)
    for marqueur, position, longueur in segments:
        contenu = d[position + 4:position + longueur]
        if marqueur == 0xe1 and contenu[:6] == b'Exif\0\0':
            noms += _exif(bytes(contenu))
        elif marqueur == 0xe1 and contenu[:29] == conteneurs.XMP_JPEG:
            pass
        elif marqueur == 0xe1 and contenu[:35] == b'http://ns.adobe.com/xmp/extension/\0':
            noms.append(textes.XMP_ETENDU)
        elif marqueur == 0xe0 and contenu[:5] == b'JFIF\0':
            if len(contenu) > 14:
                noms.append(textes.VIGNETTE)
        elif marqueur == 0xe0 and contenu[:5] == b'JFXX\0':
            noms.append(textes.VIGNETTE)
        elif marqueur == 0xe2 and contenu[:4] == b'MPF\0':
            noms.append(textes.ANNEXES_MPF)
        elif marqueur == 0xe2 and contenu[:12] == b'ICC_PROFILE\0':
            pass
        elif marqueur == 0xed and contenu[:14] == b'Photoshop 3.0\0':
            if _autres_ressources(bytes(contenu[14:])):
                noms.append(textes.PHOTOSHOP)
        elif marqueur == 0xee and contenu[:5] == b'Adobe':
            pass
        elif 0xe0 <= marqueur <= 0xef:
            noms.append(textes.SEGMENTS.format(f'APP{marqueur - 0xe0}'))
        elif marqueur == 0xfe:
            noms.append(textes.COMMENTAIRE)
    debut = segments[-1][1] + segments[-1][2] if segments else 2
    fin = d.find(b'\xff\xd9', debut)
    if fin >= 0 and any(d[fin + 2:]):
        noms.append(textes.APRES_IMAGE)
    return noms


def _png(d):
    noms, autres, textes_, presents, position = [], [], [], set(), 8
    while position + 8 <= len(d):
        taille, genre = struct.unpack('>I4s', d[position:position + 8])
        contenu = position + 8
        presents.add(genre)
        if genre == b'eXIf':
            noms += _exif(bytes(d[contenu:contenu + taille]))
        elif genre in (b'tEXt', b'zTXt', b'iTXt'):
            cle = bytes(d[contenu:contenu + min(taille, 80)]).split(b'\0')[0]
            if cle not in (b'XML:com.adobe.xmp', b'Description', b'Author', b'Copyright', b'Software'):
                textes_.append(cle.decode('latin-1'))
        elif genre not in (b'IHDR', b'PLTE', b'IDAT', b'IEND', b'pHYs', b'iCCP', b'cICP', b'sRGB', b'gAMA', b'cHRM'):
            autres.append(genre.decode('latin-1'))
        if genre == b'IEND':
            break
        position += taille + 12
    if presents & {b'gAMA', b'cHRM'} and not presents & {b'iCCP', b'sRGB'}:
        noms.append(textes.GAMMA)
    if textes_:
        noms.append(textes.TEXTES_PNG.format(', '.join(dict.fromkeys(textes_))))
    if autres:
        noms.append(textes.BLOCS.format(', '.join(dict.fromkeys(autres))))
    if position + 12 < len(d) and any(d[position + 12:]):
        noms.append(textes.APRES_IMAGE)
    return noms


def _boites(d):
    """JPEG XL et JP2 en conteneur."""
    noms, autres, position = [], [], 0
    while position + 8 <= len(d):
        taille, genre = struct.unpack('>I4s', d[position:position + 8])
        tete = 8
        if taille == 1:
            taille, tete = struct.unpack('>Q', d[position + 8:position + 16])[0], 16
        elif taille == 0:
            taille = len(d) - position
        if taille < tete:
            break
        debut = position + tete
        if genre == b'Exif':
            noms += _exif(bytes(d[debut + 4 + int.from_bytes(d[debut:debut + 4], 'big'):position + taille]))
        elif genre == b'uuid':
            uuid = bytes(d[debut:debut + 16])
            if uuid == balises.UUID_EXIF:
                noms += _exif(bytes(d[debut + 16:position + taille]))
            elif uuid == bytes.fromhex('b14bf8bd083d4b43a5ae8cd7d5a6ce03'):
                noms.append('GeoTIFF')
            elif uuid not in (balises.UUID_XMP, balises.UUID_IPTC):
                autres.append('uuid')
        elif genre == b'jbrd':
            noms.append(textes.RECONSTRUCTION)
        elif genre == b'jhgm':
            noms.append(textes.GAIN)
        elif genre not in (b'JXL ', b'jP  ', b'ftyp', b'jxll', b'jxlc', b'jxlp', b'jxli', b'xml ', b'jp2h', b'jp2c',
                           b'res '):
            autres.append(genre.decode('latin-1').strip())
        position += taille
    if autres:
        noms.append(textes.BLOCS.format(', '.join(dict.fromkeys(autres))))
    return noms


def _webp(d):
    noms, position = [], 12
    autres = []
    while position + 8 <= len(d):
        genre, taille = struct.unpack('<4sI', d[position:position + 8])
        if genre == b'EXIF':
            noms += _exif(bytes(d[position + 8:position + 8 + taille]))
        elif genre not in (b'VP8 ', b'VP8L', b'VP8X', b'ALPH', b'ICCP', b'XMP '):
            autres.append(genre.decode('latin-1').strip())
        position += 8 + taille + taille % 2
    if autres:
        noms.append(textes.BLOCS.format(', '.join(dict.fromkeys(autres))))
    return noms


def inventorier(chemin):
    """Noms de ce que le fichier porte et qu'aucune écriture ne reprendra. Ne lève pas : un fichier illisible le
    dit."""
    try:
        with open(chemin, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as d:
            tete = d[:12]
            if tete[:2] in (b'II', b'MM'):
                noms = _tiff(f)
            elif tete[:8] == b'\x89PNG\r\n\x1a\n':
                noms = _png(d)
            elif tete[:3] == b'\xff\xd8\xff':
                noms = _jpeg(d)
            elif tete[4:8] in (b'JXL ', b'jP  '):
                noms = _boites(d)
            elif tete[:4] == b'RIFF' and tete[8:12] == b'WEBP':
                noms = _webp(d)
            else:
                noms = []
    except Exception:
        noms = [textes.ILLISIBLE_ANNEXE]
    return list(dict.fromkeys(noms))


def cadrage(source):
    """Ce qu'un rognage retire des métadonnées : faux pour une partie de l'image."""
    for balise, filtrer in ((700, elagage.xmp), (33723, elagage.iptc)):
        entree = source.principal.get(balise)
        if entree and filtrer(entree[2]) != entree[2]:
            return [textes.CADRAGE]
    zone = any(b in source.exif for b in balises.EXIF_ROGNEES)
    return [textes.CADRAGE] if zone else []
