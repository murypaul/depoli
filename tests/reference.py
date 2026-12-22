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
