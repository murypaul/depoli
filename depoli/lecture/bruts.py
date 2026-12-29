"""Bruts d'appareil : l'aperçu JPEG que l'appareil a mis dans le fichier. Aucun développement.

DNG, NEF, ARW, CR2, ORF et RW2 sont bâtis sur TIFF, CR3 sur des boîtes ISOBMFF, RAF a son propre en-tête."""
import mmap
import os
import struct
from dataclasses import dataclass, field

from depoli import couleur, textes
from depoli.lecture import courants, formats
from depoli.lecture.charge import construire
from depoli.lecture.dossier import EXTENSIONS_BRUTES as EXTENSIONS
from depoli.lecture.erreurs import Illisible, verifier
from depoli.orientation import couchee, valide

RAF = b'FUJIFILMCCD-RAW '
_ORF, _RW2 = (b'IIRO', b'IIRS', b'MMOR'), b'IIU\0'
_CANON = bytes.fromhex('85c0b687820f11e08111f4ce462b6a48')    # boîte uuid des métadonnées d'un CR3
_TAILLES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
# aperçu utilisable : ce plus grand côté au moins, ou presque toute la largeur du brut ; en deçà, une vignette
COTE_MINI = 1024
_ESPACES = {1: couleur.SRGB, 2: couleur.ADOBE_RGB}


def reconnaitre(tete, chemin):
    """Vrai si le fichier se lit comme un brut : sa signature, ou l'extension d'un brut sur une structure TIFF.

    Les autres TIFF d'appareils (DNG sous un autre nom) sont reconnus par formats.refuser_brut."""
    if tete[:16] == RAF or tete[:4] in (*_ORF, _RW2) or tete[4:12] == b'ftypcrx ':
        return True
    tiff = tete[:4] in (b'II*\0', b'MM\0*')
    return tiff and (tete[8:12] == formats.CR2 or chemin.lower().endswith(EXTENSIONS))


@dataclass
class _Contenu:
    """Ce que le conteneur dit : aperçus (position, longueur), taille du brut, orientation, couleur."""
    format: str
    apercus: list = field(default_factory=list)    # (position, longueur, espace DNG ou None)
    brut: tuple = None
    orientation: int = None
    espace: object = None       # profil du réglage de l'appareil (notes du fabricant)
    exif: object = None         # profil que dit l'EXIF du conteneur


# structures TIFF
class _Tiff:
    def __init__(self, d, base=0):
        self.d, self.base = d, base
        tete = bytes(d[base:base + 8])
        self.ordre = {b'II': '<', b'MM': '>'}.get(tete[:2])
        if self.ordre is None or len(tete) < 8:
            raise Illisible(textes.DEFECTUEUX.format(textes.DONNEES))
        self.premier = struct.unpack_from(self.ordre + 'I', tete, 4)[0]

    def ifd(self, position, base=None):
        """({balise: (type, nombre, place de la valeur)}, position du répertoire suivant) ; vide si hors fichier."""
        base = self.base if base is None else base
        d, o = self.d, self.ordre
        p = base + position
        if position <= 0 or p + 2 > len(d):
            return {}, 0
        n = struct.unpack_from(o + 'H', d, p)[0]
        if n > 2048 or p + 2 + 12 * n > len(d):
            return {}, 0
        entrees = {}
        for k in range(n):
            e = p + 2 + 12 * k
            balise, genre, nombre = struct.unpack_from(o + 'HHI', d, e)
            taille = _TAILLES.get(genre, 0) * nombre
            place = e + 8 if taille <= 4 else base + struct.unpack_from(o + 'I', d, e + 8)[0]
            if taille and place + taille <= len(d):
                entrees[balise] = (genre, nombre, place)
        fin = p + 2 + 12 * n
        suivant = struct.unpack_from(o + 'I', d, fin)[0] if fin + 4 <= len(d) else 0
        return entrees, suivant

    def nombres(self, entrees, balise, maximum=16):
        genre, nombre, place = entrees.get(balise, (0, 0, 0))
        f = {1: 'B', 3: 'H', 4: 'I', 7: 'B', 13: 'I'}.get(genre)
        if f is None:
            return ()
        return struct.unpack_from(f'{self.ordre}{min(nombre, maximum)}{f}', self.d, place)

    def nombre(self, entrees, balise, defaut=None):
        v = self.nombres(entrees, balise, 1)
        return v[0] if v else defaut

    def octets(self, entrees, balise):
        genre, nombre, place = entrees.get(balise, (0, 0, 0))
        return bytes(self.d[place:place + _TAILLES.get(genre, 0) * nombre])


def _interop(octets_index):
    return couleur.ADOBE_RGB if octets_index.startswith(b'R03') else None


def _exif(t, entrees, contenu):
    """Balises de l'EXIF : taille de l'image, espace de couleur, notes du fabricant."""
    largeur, hauteur = t.nombre(entrees, 40962), t.nombre(entrees, 40963)
    interop = t.ifd(t.nombre(entrees, 40965, 0))[0]
    contenu.exif = _interop(t.octets(interop, 1)) or (couleur.SRGB if t.nombre(entrees, 40961) == 1 else None)
    note = entrees.get(37500)
    if note:
        _note(t, note, contenu)
    return (largeur, hauteur) if largeur and hauteur else None


def _note(t, entree, contenu):
    _, nombre, place = entree
    tete = bytes(t.d[place:place + 16])
    if tete.startswith(b'Nikon\0'):
        note = _Tiff(t.d, place + 10)    # les notes Nikon sont une petite structure TIFF
        contenu.espace = _ESPACES.get(note.nombre(note.ifd(note.premier)[0], 0x1e))
    elif tete.startswith((b'OLYMPUS\0', b'OM SYSTEM\0')):
        # positions comptées depuis le début de la note ; l'aperçu est dans le sous-répertoire CameraSettings
        note = _Tiff.__new__(_Tiff)
        note.d, note.base = t.d, place
        debut = 16 if tete.startswith(b'OM') else 12
        note.ordre = '<' if tete[debut - 4:debut - 2] == b'II' else '>'
        principal = note.ifd(debut)[0]
        genre, n, p = principal.get(0x2020, (0, 0, 0))
        if genre:
            position = note.nombre(principal, 0x2020) if genre in (4, 13) else p - place
            reglages = note.ifd(position or 0)[0]
            debut_, longueur = note.nombre(reglages, 0x101), note.nombre(reglages, 0x102)
            if debut_ and longueur:
                contenu.apercus.append((place + debut_, longueur, None))
    elif contenu.format == 'CR2':
        contenu.espace = _ESPACES.get(t.nombre(t.ifd(place - t.base)[0], 0xb4))


def _tiff(d, format_):
    t = _Tiff(d)
    principal, suivant = t.ifd(t.premier)
    if not principal:
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    if format_ is None:
        marque = t.octets(principal, 271).upper()
        format_ = ('DNG' if 50706 in principal else 'NEF' if marque.startswith(b'NIKON')
                   else 'ARW' if marque.startswith(b'SONY') else 'Brut')
    contenu = _Contenu(format_, orientation=t.nombre(principal, 274))
    a_voir, vus = [principal], {t.premier}
    mosaique, taille_exif = [], None

    def ajouter(position):
        if position and position not in vus and len(vus) < 64:
            vus.add(position)
            entrees, apres = t.ifd(position)
            a_voir.append(entrees)
            ajouter(apres)

    ajouter(suivant)
    for entrees in a_voir:    # la liste s'allonge en chemin
        for position in t.nombres(entrees, 330):
            ajouter(position)
        if 34665 in entrees:
            exif = t.ifd(t.nombre(entrees, 34665, 0))[0]
            taille_exif = _exif(t, exif, contenu) or taille_exif
        photo, genre = t.nombre(entrees, 262), t.nombre(entrees, 254, 0)
        if photo in formats._BRUTS:
            recadre = t.nombres(entrees, 50720, 2) if entrees.get(50720, (0,))[0] in (3, 4) else ()
            taille = recadre if len(recadre) == 2 else (t.nombre(entrees, 256), t.nombre(entrees, 257))
            if all(taille):
                mosaique.append(tuple(taille))
            continue
        espace = t.nombre(entrees, 50970)
        debut, longueur = t.nombre(entrees, 513), t.nombre(entrees, 514)
        if debut and longueur:
            contenu.apercus.append((debut, longueur, espace))
        bandes, tailles = t.nombres(entrees, 273, 2), t.nombres(entrees, 279, 2)
        if len(bandes) == 1 == len(tailles) and t.nombre(entrees, 259) in (6, 7) and genre in (0, 1, 0x10001):
            contenu.apercus.append((bandes[0], tailles[0], espace))
        for balise in (0x2e, 0x127):    # Panasonic : le JPEG est la valeur de la balise
            g, n, place = entrees.get(balise, (0, 0, 0))
            if g == 7 and n > 4:
                contenu.apercus.append((place, n, None))
    if format_ == 'RW2':    # bords utiles du capteur
        haut, gauche, bas, droite = (t.nombre(principal, b, 0) for b in (4, 5, 6, 7))
        contenu.brut = (droite - gauche, bas - haut) if droite > gauche and bas > haut else None
    elif mosaique:
        contenu.brut = max(mosaique, key=lambda s: s[0] * s[1])
    elif format_ == 'ORF':    # le premier répertoire est le brut
        taille = t.nombre(principal, 256), t.nombre(principal, 257)
        contenu.brut = taille if all(taille) else taille_exif
    else:
        contenu.brut = taille_exif
    return contenu


# CR3
def _boite(d, chemin, debut=0, fin=None):
    """(début, fin) du contenu des boîtes du chemin « moov trak… », toutes les occurrences du dernier niveau."""
    fin = len(d) if fin is None else fin
    for genre, a, b in courants._boites(d, debut, fin):
        if genre == chemin[0]:
            if len(chemin) == 1:
                yield a, b
            else:
                yield from _boite(d, chemin[1:], a, b)


def _canon(d):
    """{type: (début, fin)} des boîtes Canon sous moov."""
    for a, b in _boite(d, [b'moov', b'uuid']):
        if bytes(d[a:a + 16]) == _CANON:
            return {genre: (x, y) for genre, x, y in courants._boites(d, a + 16, b)}
    return {}


def _cr3(d):
    canon = _canon(d)
    if not canon:
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    contenu = _Contenu('CR3')
    for genre in (b'CMT1', b'CMT2', b'CMT3'):
        if genre not in canon:
            continue
        t = _Tiff(d, canon[genre][0])
        entrees = t.ifd(t.premier)[0]
        if genre == b'CMT1':
            contenu.orientation = t.nombre(entrees, 274)
            taille = t.nombre(entrees, 256), t.nombre(entrees, 257)
            contenu.brut = taille if all(taille) else None
        elif genre == b'CMT2':
            _exif(t, entrees, contenu)
        else:
            contenu.espace = _ESPACES.get(t.nombre(entrees, 0xb4))
    for a, b in _boite(d, [b'moov', b'trak', b'mdia', b'minf', b'stbl']):
        tables = {genre: (x, y) for genre, x, y in courants._boites(d, a, b)}
        places = tables.get(b'co64') or tables.get(b'stco')
        tailles = tables.get(b'stsz')
        if not places or not tailles:
            continue
        large = 8 if b'co64' in tables else 4
        position = int.from_bytes(d[places[0] + 8:places[0] + 8 + large], 'big')
        x = tailles[0]
        longueur = int.from_bytes(d[x + 4:x + 8], 'big') or int.from_bytes(d[x + 12:x + 16], 'big')
        if position and longueur:
            contenu.apercus.append((position, longueur, None))
    for _, a, b in (x for x in courants._boites(d, 0, len(d)) if x[0] == b'uuid'):
        k = d.find(b'PRVW', a, min(b, a + 256))
        if k > 0:
            jpeg = d.find(b'\xff\xd8\xff', k, k + 64)
            fin = k - 4 + int.from_bytes(d[k - 4:k], 'big')
            if jpeg > 0:
                contenu.apercus.append((jpeg, fin - jpeg, None))
    return contenu


def _raf(d):
    if len(d) < 108:
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    position, longueur, entete, taille = struct.unpack_from('>IIII', d, 84)
    contenu = _Contenu('RAF', [(position, longueur, None)])
    if entete and entete + 4 <= len(d):
        tailles, p = {}, entete + 4
        for _ in range(min(struct.unpack_from('>I', d, entete)[0], 256)):
            if p + 4 > min(entete + taille, len(d)):
                break
            balise, n = struct.unpack_from('>HH', d, p)
            if balise in (0x100, 0x111) and n >= 4:
                hauteur, largeur = struct.unpack_from('>HH', d, p + 4)
                tailles[balise] = (largeur, hauteur)
            p += 4 + n
        contenu.brut = tailles.get(0x111) or tailles.get(0x100)
    return contenu


def _contenu(d, chemin):
    tete = bytes(d[:16])
    if tete == RAF:
        return _raf(d)
    if tete[4:12] == b'ftypcrx ':
        return _cr3(d)
    format_ = ('ORF' if tete[:4] in _ORF else 'RW2' if tete[:4] == _RW2
               else 'CR2' if tete[8:12] == formats.CR2 else None)
    extension = os.path.splitext(chemin)[1].lower()
    if format_ is None and extension in ('.nef', '.arw', '.dng'):
        format_ = extension[1:].upper()
    return _tiff(d, format_)


def _taille_jpeg(d, position, fin):
    """(largeur, hauteur) d'un JPEG ordinaire de 8 bits ; None pour autre chose (brut sans perte compris)."""
    if bytes(d[position:position + 3]) != b'\xff\xd8\xff':
        return None
    p = position + 2
    while p + 9 <= fin:
        if d[p] != 0xff:
            return None
        marque = d[p + 1]
        if marque == 0xff:
            p += 1
            continue
        if marque in (0xc0, 0xc1, 0xc2):
            hauteur, largeur = struct.unpack_from('>HH', d, p + 5)
            return (largeur, hauteur) if d[p + 4] == 8 and d[p + 9] in (1, 3) else None
        if 0xc3 <= marque <= 0xcf and marque not in (0xc4, 0xcc) or marque == 0xda:
            return None
        p += 2 + struct.unpack_from('>H', d, p + 2)[0]
    return None


def _choisir(d, contenu):
    """(position, longueur, largeur, hauteur, espace DNG) du plus grand aperçu."""
    trouves, tronque = [], 0
    for position, longueur, espace in contenu.apercus:
        taille = _taille_jpeg(d, position, min(position + longueur, len(d)))
        if taille:
            if position + longueur > len(d):
                tronque = max(tronque, taille[0] * taille[1])
            else:
                trouves.append((taille[0] * taille[1], position, longueur, *taille, espace))
        elif position + longueur > len(d) and position >= len(d):
            tronque = max(tronque, 1)
    meilleur = max(trouves, default=None, key=lambda t: t[0])
    # le plus grand aperçu manque : ne pas en montrer un plus petit à sa place
    if tronque and (meilleur is None or tronque > meilleur[0]):
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE))
    if meilleur:
        _, position, longueur, largeur, hauteur, espace = meilleur
        brut = contenu.brut
        if max(largeur, hauteur) >= COTE_MINI or brut and largeur >= .9 * brut[0]:
            return position, longueur, largeur, hauteur, espace
    raise Illisible(textes.SANS_APERCU.format(contenu.format))


def _projeter(f):
    try:
        return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    except ValueError as e:    # fichier vide
        raise Illisible(textes.DEFECTUEUX.format(textes.TRONQUE)) from e


def _exif_jpeg(flux):
    """(orientation, profil) que dit l'EXIF de l'aperçu."""
    from PIL import Image

    flux.seek(0)
    with Image.open(flux) as im:
        exif = im.getexif()
        orientation = exif.get(274)
        try:
            detail = exif.get_ifd(34665)
            interop = exif.get_ifd(40965)
        except (KeyError, ValueError, TypeError, SyntaxError, struct.error):
            detail, interop = {}, {}
    profil = _interop(str(interop.get(1, '')).encode()) or (couleur.SRGB if detail.get(40961) == 1 else None)
    return orientation, profil


def lire(chemin, annule):
    """Aperçu JPEG le plus grand ; l'orientation est celle du brut, à défaut celle du JPEG."""
    etat = os.stat(chemin)
    with open(chemin, 'rb') as f, _projeter(f) as d:
        contenu = _contenu(d, chemin)
        position, longueur, largeur, hauteur, espace_dng = _choisir(d, contenu)
        memoire_jpeg = d[position:position + longueur]
    verifier(annule)
    flux = formats.Flux(memoire_jpeg)
    flux.annule = annule
    a, _, profil, _, _, _, (_, compression, _), *origine = formats.jpeg(flux, annule)    # orientation du JPEG à part
    if origine:    # un aperçu CMJN n'est pas un aperçu d'appareil
        raise Illisible(textes.SANS_APERCU.format(contenu.format))
    orientation_jpeg, profil_jpeg = _exif_jpeg(flux)
    orientation = valide(contenu.orientation or orientation_jpeg or 1)
    if not profil:
        # ProPhoto (4) n'est pas calculé : l'image est dite approchée
        dng = {2: couleur.SRGB, 3: couleur.ADOBE_RGB, 4: couleur.NON_GERE}.get(espace_dng)
        profil = dng or contenu.espace or profil_jpeg or contenu.exif
    image = construire(chemin, a, orientation, profil, 1, 0, False, (contenu.format, compression, None),
                       (etat.st_mtime_ns, etat.st_size), annule)
    image.apercu_appareil = contenu.format
    brut = contenu.brut
    if brut and brut != (largeur, hauteur):
        image.brut = brut[::-1] if couchee(orientation) else brut
    return image


def metadonnees(chemin):
    """balises.Balises d'un CR3 ou d'un RAF, pour « Prise de vue »."""
    from depoli.lecture import balises

    with open(chemin, 'rb') as f, _projeter(f) as d:
        if bytes(d[:16]) == RAF:
            position, longueur = struct.unpack_from('>II', d, 84)
            jpeg = d[position:position + longueur]
            k = jpeg.find(b'Exif\0\0')
            return balises._bloc_exif(jpeg[k:]) if k > 0 else balises.Balises()
        canon = _canon(d)
        principal = balises._bloc_exif(d[slice(*canon[b'CMT1'])]) if b'CMT1' in canon else balises.Balises()
        if b'CMT2' in canon:
            principal.exif = balises._bloc_exif(d[slice(*canon[b'CMT2'])]).principal
        return principal
