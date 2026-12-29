"""Valeurs que le noyau ne lit pas (flottants, entiers signés ou de 32 bits) : une copie étalée sur 16 bits pour
l'écran, les valeurs restant à part.

De 0 à 1 si tout y tient, sinon du minimum au maximum ; NaN et infinis ne comptent pas."""
from typing import NamedTuple

import numpy as np

from depoli.lecture.erreurs import verifier

LIGNES = 256


class Etalement(NamedTuple):
    ecran: np.ndarray    # (h, w, canaux) sur 16 bits
    bas: float
    haut: float
    nan: int             # pixels de couleur non numériques
    infinis: int


def _alpha(a):
    """Alpha sur 0 à 1 : flottant tel quel, entier rapporté à son maximum."""
    if a.dtype.kind == 'f':
        return np.nan_to_num(a.astype(np.float64), nan=0.0, posinf=1.0, neginf=0.0)
    return a / np.iinfo(a.dtype).max


def etaler(valeurs, alpha, annule=None):
    """valeurs : (h, w, canaux), le dernier canal étant l'alpha si `alpha`."""
    h, w, c = valeurs.shape
    couleurs = c - bool(alpha)
    bas, haut, nan, infinis = np.inf, -np.inf, 0, 0
    for y in range(0, h, LIGNES):
        verifier(annule)
        bande = valeurs[y:y + LIGNES, :, :couleurs]
        if bande.dtype.kind == 'f':
            n, i = int(np.isnan(bande).sum()), int(np.isinf(bande).sum())
            nan, infinis = nan + n, infinis + i
            if n or i:
                bande = bande[np.isfinite(bande)]
        if bande.size:
            bas, haut = min(bas, float(bande.min())), max(haut, float(bande.max()))
    if bas > haut or bas >= 0 and haut <= 1:
        bas, haut = 0.0, 1.0
    etendue = haut - bas or 1.0
    ecran = np.empty(valeurs.shape, np.uint16)
    for y in range(0, h, LIGNES):
        verifier(annule)
        bande = valeurs[y:y + LIGNES]
        v = (bande[:, :, :couleurs].astype(np.float64) - bas) / etendue
        v = np.nan_to_num(v, nan=0.0, posinf=1.0, neginf=0.0)
        ecran[y:y + LIGNES, :, :couleurs] = np.rint(np.clip(v, 0, 1) * 65535)
        if alpha:
            ecran[y:y + LIGNES, :, -1] = np.rint(np.clip(_alpha(bande[:, :, -1]), 0, 1) * 65535)
    return Etalement(ecran, bas, haut, nan, infinis)
