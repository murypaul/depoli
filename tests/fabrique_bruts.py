"""Bruts fabriqués : la structure que lit Dépoli, avec des JPEG pour aperçus. Aucun pixel de capteur."""
import io
import struct

from PIL import Image

_FORMATS = {1: 'B', 3: 'H', 4: 'I'}


def jpeg(a, orientation=None, interop=None, qualite=95, **options):
    flux, exif = io.BytesIO(), Image.Exif()
    if orientation:
        exif[274] = orientation
    if interop:
        exif[34665] = {40965: {1: interop}}
    Image.fromarray(a).save(flux, 'JPEG', quality=qualite, exif=exif, **options)
    return flux.getvalue()


def decode(octets):
    import numpy as np

    return np.array(Image.open(io.BytesIO(octets)))


class Tiff:
    """Structure TIFF petit-boutiste : ajouter des blocs, puis des répertoires, des feuilles vers la racine."""

    def __init__(self, magie=b'II*\0', entete=b'', ordre='<'):
        self.o = ordre
        self.corps = bytearray(magie + bytes(4) + entete)

    def bloc(self, octets):
        position = len(self.corps)
        self.corps += octets + bytes(len(octets) % 2)
        return position

    def ifd(self, balises, suivant=0, base=0):
        """balises : {code: (type, valeurs)} ; type 2 ou 7 : des octets. Rend la position du répertoire."""
        position = len(self.corps)
        apres = position + 2 + 12 * len(balises) + 4
        tete, suite = b'', b''
        for code, (genre, v) in sorted(balises.items()):
            if genre == 5:
                donnees, nombre = b''.join(struct.pack(self.o + 'II', *x) for x in v), len(v)
            elif genre in (2, 7):
                donnees, nombre = v, len(v)
            else:
                donnees, nombre = struct.pack(f'{self.o}{len(v)}{_FORMATS[genre]}', *v), len(v)
            if len(donnees) <= 4:
                valeur = donnees.ljust(4, b'\0')
            else:
                valeur = struct.pack(self.o + 'I', apres + len(suite) - base)
                suite += donnees + bytes(len(donnees) % 2)
            tete += struct.pack(self.o + 'HHI', code, genre, nombre) + valeur
        self.corps += struct.pack(self.o + 'H', len(balises)) + tete + struct.pack(self.o + 'I', suivant) + suite
        return position

    def finir(self, premier):
        self.corps[4:8] = struct.pack(self.o + 'I', premier)
        return bytes(self.corps)


def _vignette(t):
    octets = jpeg(__import__('numpy').full((12, 16, 3), 40, 'u1'))
    return {513: (4, [t.bloc(octets)]), 514: (4, [len(octets)])}


def _mosaique(t, taille):
    largeur, hauteur = taille
    return t.ifd({254: (4, [0]), 256: (4, [largeur]), 257: (4, [hauteur]), 258: (3, [16]), 259: (3, [1]),
                  262: (3, [32803]),
                  273: (4, [t.bloc(bytes(16))]), 279: (4, [16])})


def _jpeg_en_bande(t, octets, taille, autres=None):
    return {256: (4, [taille[0]]), 257: (4, [taille[1]]), 259: (3, [7]), 262: (3, [6]),
            273: (4, [t.bloc(octets)]), 279: (4, [len(octets)]), **(autres or {})}


def dng(octets, taille, brut, orientation=1, espace=None, recadre=None):
    t = Tiff()
    mosaique = _mosaique(t, brut)
    if recadre:
        mosaique = t.ifd({256: (4, [brut[0]]), 257: (4, [brut[1]]), 262: (3, [32803]), 50720: (3, list(recadre))})
    extra = {254: (4, [1])} | ({50970: (4, [espace])} if espace else {})
    apercu = t.ifd(_jpeg_en_bande(t, octets, taille, extra))
    principal = {254: (4, [1]), 256: (4, [16]), 257: (4, [12]), 274: (3, [orientation]), 330: (4, [apercu, mosaique]),
                 50706: (1, [1, 4, 0, 0])}
    principal |= {273: (4, [t.bloc(bytes(16 * 12 * 3))]), 279: (4, [16 * 12 * 3]), 259: (3, [1]), 262: (3, [2])}
    return t.finir(t.ifd(principal))


def cr2(octets, taille, brut, orientation=1, espace=1, apercu_taille=None):
    t = Tiff(entete=b'CR\2\0' + bytes(4))
    note = len(t.corps)
    t.ifd({0xb4: (3, [espace])})
    fin_note = len(t.corps)
    exif = t.ifd({37500: (7, bytes(t.corps[note:fin_note])), 40962: (3, [brut[0]]), 40963: (3, [brut[1]])})
    # la note d'un CR2 garde des positions absolues : celle qu'on désigne est la première écrite
    mosaique = t.ifd({259: (3, [6]), 273: (4, [t.bloc(b'\xff\xd8\xff\xc3\x00\x0b\x0e\x10\x00\x10\x00\x02')]),
                      279: (4, [12])})
    vignette = t.ifd(_vignette(t), suivant=mosaique)
    principal = {274: (3, [orientation]), 34665: (4, [exif]), **_jpeg_en_bande(t, octets, taille)}
    principal[259] = (3, [6])
    return t.finir(t.ifd(principal, suivant=vignette))


def arw(octets, taille, brut, orientation=1):
    t = Tiff()
    mosaique = _mosaique(t, brut)
    petit = jpeg(__import__('numpy').full((48, 64, 3), 200, 'u1'))
    plein = t.ifd({513: (4, [t.bloc(octets)]), 514: (4, [len(octets)])})
    principal = {271: (2, b'SONY\0'), 274: (3, [orientation]), 330: (4, [mosaique]),
                 513: (4, [t.bloc(petit)]), 514: (4, [len(petit)])}
    return t.finir(t.ifd(principal, suivant=plein))


def orf(octets, taille, brut, orientation=1, om=False):
    t = Tiff(magie=b'IIRO')
    tete = b'OM SYSTEM\0\0\0II\4\0' if om else b'OLYMPUS\0II\3\0'
    # la note : en-tête, répertoire principal, CameraSettings, aperçu ; positions depuis le début de la note
    note = Tiff()
    note.corps = bytearray(tete)
    taille_principal = 2 + 12 + 4
    reglages = len(tete) + taille_principal
    debut = reglages + 2 + 24 + 4
    note.ifd({0x2020: (4, [reglages])})
    note.ifd({0x101: (4, [debut]), 0x102: (4, [len(octets)])})
    bloc = bytes(note.corps) + octets
    exif = t.ifd({37500: (7, bloc)})
    principal = {256: (4, [brut[0]]), 257: (4, [brut[1]]), 271: (2, b'OLYMPUS\0'), 274: (3, [orientation]),
                 34665: (4, [exif])}
    return t.finir(t.ifd(principal))


def rw2(octets, brut, orientation=None):
    """Le JPEG est la valeur d'une balise ; pas d'orientation dans le conteneur."""
    t = Tiff(magie=b'IIU\0')
    principal = {2: (3, [brut[0] + 12]), 3: (3, [brut[1] + 8]), 4: (3, [4]), 5: (3, [6]), 6: (3, [4 + brut[1]]),
                 7: (3, [6 + brut[0]]), 0x2e: (7, octets)}
    if orientation:
        principal[274] = (3, [orientation])
    return t.finir(t.ifd(principal))


def boite(genre, contenu):
    return struct.pack('>I4s', len(contenu) + 8, genre) + contenu


def _cmt(balises):
    t = Tiff()
    return t.finir(t.ifd(balises))


def cr3(octets, moyen, brut, orientation=1, espace=1):
    """moov : métadonnées et la piste du JPEG pleine taille ; uuid PRVW : un aperçu moyen ; mdat à la fin."""
    canon = bytes.fromhex('85c0b687820f11e08111f4ce462b6a48')
    meta = canon + boite(b'CMT1', _cmt({256: (3, [brut[0]]), 257: (3, [brut[1]]), 274: (3, [orientation]),
                                        271: (2, b'Canon\0')}))
    meta += boite(b'CMT2', _cmt({33434: (5, [(1, 250)])})) + boite(b'CMT3', _cmt({0xb4: (3, [espace])}))
    prvw = boite(b'PRVW', bytes(6) + struct.pack('>HHHI', 160, 120, 1, len(moyen)) + moyen)
    tete = boite(b'ftyp', b'crx \0\0\0\1crx isom')

    def moov(position):
        stbl = boite(b'stsz', struct.pack('>III', 0, len(octets), 1))
        stbl += boite(b'co64', struct.pack('>IIQ', 0, 1, position))
        trak = boite(b'trak', boite(b'mdia', boite(b'minf', boite(b'stbl', stbl))))
        return boite(b'moov', boite(b'uuid', meta) + trak)

    uuid = boite(b'uuid', bytes.fromhex('eaf42b5e1c984b88b9fbb7dc406e4d16') + bytes(8) + prvw)
    position = len(tete) + len(moov(0)) + len(uuid) + 8
    return tete + moov(position) + uuid + boite(b'mdat', octets)


def raf(octets, brut):
    tete = bytearray(160)
    tete[:16] = b'FUJIFILMCCD-RAW '
    fiches = struct.pack('>HHHH', 0x100, 4, brut[1] + 20, brut[0] + 30)
    fiches += struct.pack('>HHHH', 0x111, 4, brut[1], brut[0])
    entete = struct.pack('>I', 2) + fiches
    tete[84:92] = struct.pack('>II', 160, len(octets))
    tete[92:100] = struct.pack('>II', 160 + len(octets), len(entete))
    return bytes(tete) + octets + entete
