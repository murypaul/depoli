"""Mesure d'une zone carrée : moyenne et écart type des valeurs du fichier, L*a*b* (D50) de leur moyenne."""
from dataclasses import dataclass

import numpy as np

from depoli import couleur

COTES = (1, 3, 5, 11, 31, 101)    # côtés proposés, en pixels du fichier
PROFIL, ALPHA, ORIGINE = 'profil', 'alpha', 'origine'    # causes d'un L*a*b* non calculé


@dataclass(frozen=True)
class Mesures:
    moyennes: tuple        # par canal de couleur, dans la profondeur du fichier
    ecarts: tuple
    alpha: bool            # le fichier a un canal alpha, non compté
    lab: tuple = None      # (L*, a*, b*), ou None : voir `cause`
    cause: str = ''
    exclus: int = 0        # valeurs NaN ou infinies, non comptées


def zone(i, j, cote, largeur, hauteur):
    """Carré de côté `cote` centré sur le pixel (i, j), tronqué aux bords : (x0, y0, x1, y1)."""
    r = cote // 2
    return max(i - r, 0), max(j - r, 0), min(i + r + 1, largeur), min(j + r + 1, hauteur)


def lab(xyz):
    """XYZ (blanc D50 : Y = 1) vers CIE L*a*b*."""
    t = np.asarray(xyz, np.float64) / couleur.D50
    f = np.where(t > (6 / 29) ** 3, np.cbrt(t), t * (29 / 6) ** 2 / 3 + 4 / 29)
    return float(116 * f[1] - 16), float(500 * (f[0] - f[1])), float(200 * (f[1] - f[2]))


def mesurer(image, valeurs):
    """valeurs : la zone, (h, w, canaux), telle qu'en mémoire. La moyenne pour L*a*b* est faite en lumière
    linéaire, par la table d'entrée et la matrice du profil du fichier. Image traduite pour l'écran : les valeurs
    du fichier, sans L*a*b*."""
    if image.origine:
        return _du_fichier(image, valeurs)
    canaux = valeurs.shape[2]
    couleurs, alpha = 1 if canaux <= 2 else 3, canaux in (2, 4)
    codes = valeurs[..., :couleurs].reshape(-1, couleurs)
    lues = codes >> (image.bits_tableau - image.bits)
    moyennes, ecarts = lues.mean(0, np.float64), lues.std(0, dtype=np.float64)
    resultat = dict(moyennes=tuple(map(float, moyennes)), ecarts=tuple(map(float, ecarts)), alpha=alpha)
    if image.approchee:
        return Mesures(**resultat, cause=PROFIL)
    if alpha and image.premul and (valeurs[..., -1] != np.iinfo(valeurs.dtype).max).any():
        return Mesures(**resultat, cause=ALPHA)    # couleurs multipliées par l'alpha
    lineaire = np.array([image.il[c][codes[:, c]].mean(dtype=np.float64) for c in range(couleurs)])
    return Mesures(**resultat, lab=lab(image.matrice @ np.resize(lineaire, 3)))


def _du_fichier(image, valeurs):
    canaux = valeurs.shape[2]
    noms = image.origine.noms
    couleurs = len(noms) if noms else 1 if canaux <= 2 else 3
    alpha = canaux > couleurs
    lues = np.asarray(valeurs[..., :couleurs], np.float64).reshape(-1, couleurs)
    finies = np.isfinite(lues)
    moyennes, ecarts = [], []
    for c in range(couleurs):
        v = lues[finies[:, c], c]
        moyennes.append(float(v.mean()) if v.size else float('nan'))
        ecarts.append(float(v.std()) if v.size else float('nan'))
    return Mesures(tuple(moyennes), tuple(ecarts), alpha, cause=ORIGINE, exclus=int((~finies).sum()))
