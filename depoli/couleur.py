"""Profils ICC à matrice : lecture des balises, tables du noyau. Tout est en colorimétrie relative (XYZ D50)."""
import io
import struct
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, eq=False)
class Courbe:
    """Code (0 à 1) vers lumière linéaire. genre : 'gamma', 'para' ou 'table'."""
    genre: str
    valeurs: object

    def __call__(self, x):
        x = np.asarray(x, np.float64)
        v = self.valeurs
        if self.genre == 'table':
            return np.interp(x, np.linspace(0, 1, len(v)), v)
        if self.genre == 'gamma':
            return x ** v
        fonction, p = v
        g = p[0]
        a, b, c, d, e, f = (*p[1:], *(0,) * (7 - len(p)))
        if fonction == 0:
            y = x ** g
        elif fonction in (1, 2):
            base = np.maximum(a * x + b, 0)
            y = np.where(a * x + b >= 0, base ** g, 0) + (c if fonction == 2 else 0)
        else:
            base = np.maximum(a * x + b, 0)
            y = np.where(x >= d, base ** g + (e if fonction == 4 else 0), c * x + (f if fonction == 4 else 0))
        return np.clip(y, 0, 1)


@dataclass(frozen=True, eq=False)
class Profil:
    nom: str
    espace: str             # 'RGB ' ou 'GRAY'
    matrice: np.ndarray     # RVB linéaire vers XYZ D50 (None si non calculable)
    courbes: tuple          # trois Courbe (None si non calculable)
    octets: bytes = b''

    @property
    def exact(self):
        return self.matrice is not None


D50 = np.array([0.9642, 1.0, 0.8249])
_PARAMETRES = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}

_SRGB_COURBE = Courbe('para', (3, (2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045)))
SRGB = Profil('sRGB', 'RGB ', np.array([[0.436066, 0.385147, 0.143066],
                                        [0.222488, 0.716873, 0.060608],
                                        [0.013916, 0.097076, 0.714096]]), (_SRGB_COURBE,) * 3)


_ADOBE_COURBE = Courbe('gamma', 563 / 256)
ADOBE_RGB = Profil('Adobe RGB (1998)', 'RGB ', np.array([[0.609741, 0.205276, 0.149185],
                                                         [0.311111, 0.625671, 0.063217],
                                                         [0.019470, 0.060867, 0.744568]]), (_ADOBE_COURBE,) * 3)


class ProfilIllisible(ValueError):
    pass


def _s15(octets, decalage, n=1):
    return [v / 65536 for v in struct.unpack_from(f'>{n}i', octets, decalage)]


def _courbe(bloc):
    if bloc[:4] == b'curv':
        n = struct.unpack_from('>I', bloc, 8)[0]
        if n == 0:
            return Courbe('gamma', 1.0)
        if n == 1:
            return Courbe('gamma', struct.unpack_from('>H', bloc, 12)[0] / 256)
        return Courbe('table', np.frombuffer(bloc, '>u2', n, 12) / 65535)
    if bloc[:4] == b'para':
        fonction = struct.unpack_from('>H', bloc, 8)[0]
        return Courbe('para', (fonction, tuple(_s15(bloc, 12, _PARAMETRES[fonction]))))
    raise ProfilIllisible('courbe inconnue')


def _nom(bloc):
    if bloc[:4] == b'desc':
        n = struct.unpack_from('>I', bloc, 8)[0]
        return bloc[12:12 + n].split(b'\0')[0].decode('latin-1')
    if bloc[:4] == b'mluc':
        n, decalage = struct.unpack_from('>II', bloc, 20)
        return bloc[decalage:decalage + n].decode('utf-16-be').rstrip('\0')
    return ''


def lire_profil(octets):
    """Profil décrit par ses balises. Un profil à tables rend matrice et courbes à None."""
    try:
        if len(octets) < 132 or octets[36:40] != b'acsp':
            raise ProfilIllisible('en-tête')
        espace = octets[16:20].decode('ascii')
        balises = {}
        for k in range(struct.unpack_from('>I', octets, 128)[0]):
            signature, debut, taille = struct.unpack_from('>4sII', octets, 132 + 12 * k)
            balises[signature] = octets[debut:debut + taille]
        nom = _nom(balises.get(b'desc', b'')) or 'Profil sans nom'
        matrice = courbes = None
        tables = any(s in balises for s in (b'A2B0', b'A2B1', b'D2B0'))
        if not tables and octets[20:24] == b'XYZ ':
            if espace == 'RGB ' and all(s in balises for s in (b'rXYZ', b'gXYZ', b'bXYZ', b'rTRC', b'gTRC', b'bTRC')):
                matrice = np.array([_s15(balises[s], 8, 3) for s in (b'rXYZ', b'gXYZ', b'bXYZ')]).T
                courbes = tuple(_courbe(balises[s]) for s in (b'rTRC', b'gTRC', b'bTRC'))
            elif espace == 'GRAY' and b'kTRC' in balises:
                matrice = np.outer(D50, [1 / 3] * 3)
                courbes = (_courbe(balises[b'kTRC']),) * 3
        return Profil(nom.strip(), espace, matrice, courbes, bytes(octets))
    except ProfilIllisible:
        raise
    except (struct.error, KeyError, ValueError, UnicodeError) as e:
        raise ProfilIllisible(str(e)) from e


def _s15_octets(valeurs):
    return b''.join(struct.pack('>i', round(v * 65536)) for v in valeurs)


def _icc(nom, matrice, courbe=None):
    """Profil ICC à matrice et courbe sRGB : pour écrire dans une copie un profil que le fichier ne porte
    qu'en nclx."""
    texte = nom.encode('utf-16-be')
    if courbe is None:
        fonction, parametres = _SRGB_COURBE.valeurs
        courbe = b'para' + bytes(4) + struct.pack('>HH', fonction, 0) + _s15_octets(parametres)
    balises = {b'desc': b'mluc' + bytes(4) + struct.pack('>II2s2sII', 1, 12, b'fr', b'FR', len(texte), 28) + texte,
               b'wtpt': b'XYZ ' + bytes(4) + _s15_octets(D50)}
    if matrice is None:
        balises[b'kTRC'] = courbe
    else:
        for i, lettre in enumerate(b'rgb'):
            balises[bytes([lettre]) + b'XYZ'] = b'XYZ ' + bytes(4) + _s15_octets(matrice[:, i])
            balises[bytes([lettre]) + b'TRC'] = courbe
    debut = 132 + 12 * len(balises)
    index, corps = b'', b''
    for signature, bloc in balises.items():
        index += signature + struct.pack('>II', debut + len(corps), len(bloc))
        corps += bloc + bytes(-len(bloc) % 4)
    tete = bytearray(128)
    tete[0:4], tete[8:12] = struct.pack('>I', debut + len(corps)), struct.pack('>I', 0x04300000)
    espace = b'GRAY' if matrice is None else b'RGB '
    tete[12:24], tete[36:40], tete[68:80] = b'mntr' + espace + b'XYZ ', b'acsp', _s15_octets(D50)
    return bytes(tete) + struct.pack('>I', len(balises)) + index + corps


_P3 = np.array([[0.515121, 0.291977, 0.157104], [0.241196, 0.692245, 0.066559], [-0.001053, 0.041885, 0.784073]])
# (primaires, transfert) d'un profil nclx (ITU-T H.273) que l'on sait calculer
_NCLX = {(1, 13): Profil('sRGB', 'RGB ', SRGB.matrice, SRGB.courbes, _icc('sRGB', SRGB.matrice)),
         (12, 13): Profil('Display P3', 'RGB ', _P3, SRGB.courbes, _icc('Display P3', _P3))}
NON_GERE = b'\0'    # profil décrit mais non calculable : lire_profil le refuse, l'image est « approchée »


def profil_nclx(nclx):
    """Profil décrit par ses numéros : un Profil connu, NON_GERE, ou None quand rien n'est déclaré."""
    cle = nclx['color_primaries'], nclx['transfer_characteristics']
    return None if cle == (2, 2) else _NCLX.get(cle, NON_GERE)


def profil_lineaire(xy):
    """Profil linéaire de primaires et d'un blanc (xr, yr, xg, yg, xb, yb, xw, yw) ; None : gris linéaire."""
    courbe = b'curv' + bytes(4) + struct.pack('>IH2x', 1, 256)    # gamma 1
    lineaire = (Courbe('gamma', 1.0),) * 3
    if xy is None:
        octets = _icc('Gris linéaire', None, courbe)
        return Profil('Gris linéaire', 'GRAY', np.outer(D50, [1 / 3] * 3), lineaire, octets)
    primaires = np.array([[x / y, 1, (1 - x - y) / y] for x, y in zip(xy[0:6:2], xy[1:6:2], strict=True)]).T
    blanc = np.array([xy[6] / xy[7], 1, (1 - xy[6] - xy[7]) / xy[7]])
    matrice = _adaptation(blanc, D50) @ primaires * np.linalg.solve(primaires, blanc)
    rec709 = np.allclose(xy, (.64, .33, .30, .60, .15, .06, .3127, .3290), atol=1e-4)
    nom = 'Rec. 709 linéaire' if rec709 else 'Primaires du fichier, linéaire'
    return Profil(nom, 'RGB ', matrice, lineaire, _icc(nom, matrice, courbe))


def table_fichier(courbes, bits, inverse=False):
    """(3, 2^bits) : code du fichier vers lumière linéaire."""
    x = np.linspace(0, 1, 1 << bits)
    if inverse:
        x = 1 - x
    return np.ascontiguousarray([c(x) for c in courbes], np.float32)


def _table_niveaux():
    x = np.linspace(0, 1, 65536)
    return np.ascontiguousarray([x * x] * 3, np.float32)


TABLE_NIVEAUX = _table_niveaux()    # inverse du codage des niveaux de pyramide


def matrice_ecran(fichier, ecran):
    return np.linalg.solve(ecran.matrice, fichier).astype(np.float32)


def table_ecran(ecran):
    """(3, 65536) : lumière linéaire vers code de l'écran sur 8 bits."""
    x = np.linspace(0, 1, 65536)
    tables = [np.rint(np.interp(x, np.maximum.accumulate(c(x)), x) * 255) for c in ecran.courbes]
    return np.ascontiguousarray(tables, np.uint8)


def transformation_lcms(source, destination, mode):
    """Transformation lcms sans précalcul, pour les profils à tables."""
    from PIL import ImageCms

    def ouvrir(p):
        return ImageCms.createProfile('sRGB') if p is SRGB else ImageCms.ImageCmsProfile(io.BytesIO(p.octets))

    t = ImageCms.buildTransform(ouvrir(source), ouvrir(destination), mode, 'RGB',
                                ImageCms.Intent.RELATIVE_COLORIMETRIC, ImageCms.Flags.NOOPTIMIZE)
    # Pillow réécrit le profil de sortie dans chaque image : lcms ne sait pas toujours le resérialiser
    t.output_profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
    return t


def luminance(matrice):
    """Ligne Y de la matrice du profil, ramenée du blanc D50 des profils ICC au D65 (sRGB : 0,2126 0,7152 0,0722)."""
    y = (_D50_VERS_D65 @ matrice)[1]
    return y / y.sum()


def _adaptation(source, destination):
    bradford = np.array([[.8951, .2664, -.1614], [-.7502, 1.7135, .0367], [.0389, -.0685, 1.0296]])
    return np.linalg.solve(bradford, np.diag(bradford @ destination / (bradford @ source)) @ bradford)


_D50_VERS_D65 = _adaptation(D50, np.array([0.95047, 1.0, 1.08883]))


def srgb_code(x):
    """Lumière linéaire vers code sRGB (0 à 1)."""
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 0) ** (1 / 2.4) - 0.055)


def _negatif():
    """Négatif en codes sRGB, de lumière à lumière ; indice : racine de la lumière."""
    x = np.linspace(0, 1, 65536) ** 2
    code = 1 - srgb_code(x)
    return np.ascontiguousarray(_SRGB_COURBE(np.clip(code, 0, 1)), np.float32)


TABLE_NEGATIF = _negatif()


def code_ecran(ecran):
    """(3, 65536) flottants : code d'écran (0 à 1) de la lumière indice² ; chemin réglé."""
    x = np.linspace(0, 1, 65536)
    return np.array([np.interp(x * x, np.maximum.accumulate(c(x)), x) for c in ecran.courbes])


def facteur_contraste(contraste):
    return 1 + contraste / (40 if contraste >= 0 else 110)
