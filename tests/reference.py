"""Référence de calcul en virgule flottante, écrite sans le code testé : primaires, courbes analytiques."""
import numpy as np

D50 = np.array([0.9642, 1.0, 0.8249])
D65 = (0.3127, 0.3290)


def _srgb(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _srgb_inv(y):
    return np.where(y <= 0.0031308, y * 12.92, 1.055 * np.maximum(y, 0) ** (1 / 2.4) - 0.055)


def _puissance(g):
    return (lambda x: x ** g), (lambda y: y ** (1 / g))


SRGB_PARA = ('para', (3, (2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045)))
ESPACES = {
    'srgb': {'primaires': ((.64, .33), (.30, .60), (.15, .06)), 'courbe': (_srgb, _srgb_inv), 'balise': SRGB_PARA},
    'adobe': {'primaires': ((.64, .33), (.21, .71), (.15, .06)), 'courbe': _puissance(563 / 256),
              'balise': ('curv', 563 / 256)},
    'rec2020': {'primaires': ((.708, .292), (.170, .797), (.131, .046)), 'courbe': _puissance(1.0),
                'balise': ('curv', None)},
    'ecran': {'primaires': ((.68, .31), (.26, .69), (.15, .05)), 'courbe': _puissance(2.2),
              'balise': ('para', (0, (2.2,)))},
}


def _xyz(x, y):
    return np.array([x / y, 1.0, (1 - x - y) / y])


def matrice(espace):
    """RVB linéaire vers XYZ D50 (adaptation de Bradford)."""
    P = np.column_stack([_xyz(*p) for p in ESPACES[espace]['primaires']])
    blanc = _xyz(*D65)
    M = P * np.linalg.solve(P, blanc)
    B = np.array([[.8951, .2664, -.1614], [-.7502, 1.7135, .0367], [.0389, -.0685, 1.0296]])
    return np.linalg.inv(B) @ np.diag((B @ D50) / (B @ blanc)) @ B @ M


def lineaire(codes, espace, maxi):
    return ESPACES[espace]['courbe'][0](codes / maxi)


def vers_ecran(lin, source, ecran):
    """Lumière linéaire (..., 3) de `source` vers codes flottants 0 à 255 de `ecran`."""
    v = lin @ (np.linalg.inv(matrice(ecran)) @ matrice(source)).T
    return ESPACES[ecran]['courbe'][1](np.clip(v, 0, 1)) * 255


def rendu(codes, source, ecran, maxi):
    return np.rint(vers_ecran(lineaire(codes.astype(np.float64), source, maxi), source, ecran))


# La chaîne complète des tons, dans l'ordre d'application. Luminance : primaires et blanc D65.
LUMINANCE = {'srgb': (.2126, .7152, .0722), 'adobe': (.2974, .6273, .0753), 'rec2020': (.2627, .6780, .0593)}


def _poids(taille, zoom):
    """Matrice de moyenne de surface : chaque pixel d'écran couvre 1/zoom pixel de l'image."""
    n = round(taille * zoom)
    bords = np.arange(n + 1) / zoom
    i = np.arange(taille)
    p = np.clip(np.minimum(bords[1:, None], i + 1) - np.maximum(bords[:-1, None], i), 0, None)
    return p / p.sum(1, keepdims=True)


def reduire(lin, zoom):
    if zoom >= 1:
        return lin
    return np.einsum('yj,jic,xi->yxc', _poids(lin.shape[0], zoom), lin, _poids(lin.shape[1], zoom), optimize=True)


def chaine(codes, source, ecran, maxi, zoom=1, exposition=0.0, contraste=0, negatif=False, gris=False):
    """Codes d'écran 0 à 255 d'une image (h, w, 3)."""
    lin = reduire(lineaire(codes.astype(np.float64), source, maxi), zoom)
    if negatif:
        lin = _srgb(1 - _srgb_inv(lin))
    if gris:
        lin = np.repeat((lin @ np.array(LUMINANCE[source]))[..., None], 3, axis=-1)
    code = vers_ecran(lin * 2.0 ** exposition, source, ecran) / 255
    k = 1 + contraste / (40 if contraste >= 0 else 110)
    return np.rint(np.clip(.5 + k * (code - .5), 0, 1) * 255)


# Les tons d'une copie, dans l'espace du fichier ; contraste sur les codes sRGB.
def _signe(f, x):
    return np.sign(x) * f(np.abs(x))


def copie(codes, espace, maxi, sortie=65535, exposition=0.0, contraste=0, negatif=False, gris=False):
    """Codes (h, w, 3) du fichier vers codes attendus dans la copie, de 0 à `sortie`."""
    lin = lineaire(codes.astype(np.float64), espace, maxi)
    if negatif:
        lin = _srgb(1 - _srgb_inv(lin))
    if gris:
        lin = np.repeat((lin @ np.array(LUMINANCE[espace]))[..., None], 3, axis=-1)
    lin = np.clip(lin * 2.0 ** exposition, 0, 1)
    if contraste:
        vers = np.linalg.inv(matrice('srgb')) @ matrice(espace)
        code = _signe(_srgb_inv, lin @ vers.T)
        k = 1 + contraste / (40 if contraste >= 0 else 110)
        nouveau = np.clip(.5 + k * (code - .5), np.minimum(code, 0), np.maximum(code, 1))
        lin = np.clip(_signe(_srgb, nouveau) @ np.linalg.inv(vers).T, 0, 1)
    return np.rint(ESPACES[espace]['courbe'][1](lin) * sortie)
