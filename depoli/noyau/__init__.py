"""Noyau C : chargement de la bibliothèque et appels."""
import ctypes
import os
from pathlib import Path

import numpy as np

SOURCES = sorted(Path(__file__).parent.glob('*.c'))
EN_TETES = sorted(Path(__file__).parent.glob('*.h'))
BIBLIOTHEQUE = Path(__file__).with_name('_noyau.so')
ABI = 4
FILS = max(1, (os.cpu_count() or 1) * 3 // 4)
COMMANDE = 'python -m depoli.compiler'

_lib = None


class NoyauAbsent(RuntimeError):
    pass


def bibliotheque():
    global _lib
    if _lib is None:
        try:
            lib = ctypes.CDLL(str(BIBLIOTHEQUE))
            if lib.depoli_abi() != ABI:
                raise OSError('version')
        except (OSError, AttributeError) as e:
            raise NoyauAbsent(f'Noyau C absent ou périmé. Compiler : {COMMANDE}') from e
        p, n, i, d, u = ctypes.c_void_p, ctypes.c_long, ctypes.c_int, ctypes.c_double, ctypes.c_uint32
        lib.depoli_rendu.argtypes = [p, i, i, i, n, n, p, n, p, n, n, p, d, d, p, p, u, p, p, p, p, i]
        lib.depoli_analyse.argtypes = [p, i, i, n, n, p, p, i]
        lib.depoli_reduire.argtypes = [p, n, n, p, i]
        lib.depoli_marquer.argtypes = [p, n, n, p, n, n, p, d, d, p, i]
        lib.depoli_moitie.argtypes = [p, i, i, i, n, n, p, n, p, i]
        lib.depoli_copier.argtypes = [p, i, i, i, n, p, n, p, d, d, p, p, p, n, p, i]
        lib.depoli_repartir.argtypes = [p, n, i, p, p, n, i]
        lib.depoli_reduire_plans.argtypes = [p, i, n, n, p, i]
        lib.depoli_eclairer.argtypes = [p, i, n, n, n, n, n, n, p, p, p, p, p, p, i, ctypes.c_float, p, p, i]
        for f in (lib.depoli_rendu, lib.depoli_moitie, lib.depoli_analyse, lib.depoli_reduire, lib.depoli_marquer,
                  lib.depoli_copier, lib.depoli_repartir, lib.depoli_reduire_plans, lib.depoli_eclairer):
            f.restype = None
        _lib = lib
    return _lib


def moitie(px, il, premul):
    """Niveau de pyramide suivant (voir les sources C pour le codage)."""
    h, w, nc = px.shape
    d = np.empty(((h + 1) // 2, (w + 1) // 2, nc), np.uint16)
    bibliotheque().depoli_moitie(px.ctypes.data, px.dtype == np.uint16, nc, premul, w, h,
                                 il.ctypes.data, il.shape[1], d.ctypes.data, FILS)
    return d


def analyse(px, fils):
    """(marques d'écrêtage (h, w), histogramme (3, 256)) des valeurs du fichier."""
    h, w, nc = px.shape
    marques, hist = np.empty((h, w), np.uint8), np.empty((3, 256), np.int64)
    bibliotheque().depoli_analyse(px.ctypes.data, px.dtype == np.uint16, nc, w, h, marques.ctypes.data,
                                  hist.ctypes.data, fils)
    return marques, hist[:1 if nc <= 2 else 3]


def reduire(marques, fils):
    """Niveau suivant des marques : maximum 2x2."""
    h, w = marques.shape
    d = np.empty(((h + 1) // 2, (w + 1) // 2), np.uint8)
    bibliotheque().depoli_reduire(marques.ctypes.data, w, h, d.ctypes.data, fils)
    return d


def marquer(marques, a, etendue, dst, couleurs, fils=FILS):
    """Peint les marques sur une fenêtre rendue ; couleurs : (ombres, hautes lumières)."""
    H, W = marques.shape
    h, w = dst.shape
    a = np.ascontiguousarray(a, np.float64)
    c = np.array(couleurs, np.uint32)
    bibliotheque().depoli_marquer(marques.ctypes.data, W, H, dst.ctypes.data, w, h, a.ctypes.data,
                                  etendue[0], etendue[1], c.ctypes.data, fils)


def copier(px, assoc, il, lum, gain, k, vers, retour, ol, fils=FILS):
    """Tons de la copie : codes du fichier (h, w, c) vers codes du même espace (voir les sources C)."""
    px = np.ascontiguousarray(px)
    d = np.empty_like(px)
    il, ol, vers, retour = (np.ascontiguousarray(t, np.float64) for t in (il, ol, vers, retour))
    lum = None if lum is None else np.ascontiguousarray(lum, np.float64)
    bibliotheque().depoli_copier(px.ctypes.data, px.dtype == np.uint16, px.shape[2], assoc, px.shape[0] * px.shape[1],
                                 il.ctypes.data, il.shape[1], None if lum is None else lum.ctypes.data, gain, k,
                                 vers.ctypes.data, retour.ctypes.data, ol.ctypes.data, ol.shape[1], d.ctypes.data,
                                 fils)
    return d


def repartir(src, pixels, vers, dst, debut, fils=FILS):
    """n composantes entrelacées de `pixels` pixels vers les plans dst (N, h, w), à partir du pixel `debut`."""
    vers = np.ascontiguousarray(vers, np.int32)
    bibliotheque().depoli_repartir(src.ctypes.data, pixels, len(vers), vers.ctypes.data, dst.ctypes.data + debut,
                                   dst.shape[1] * dst.shape[2], fils)


def reduire_plans(plans, fils=FILS):
    """Niveau suivant d'une pile de plans (n, h, w) : moyenne 2x2."""
    n, h, w = plans.shape
    d = np.empty((n, (h + 1) // 2, (w + 1) // 2), np.uint8)
    bibliotheque().depoli_reduire_plans(plans.ctypes.data, n, w, h, d.ctypes.data, fils)
    return d


def eclairer(plans, zone, g, c0, m=None, base=None, k=None, k0=None, mode=0, force=0.0, demi=None, fils=FILS):
    """Codes (h, w, 3) de la zone (x0, y0, w, h) des plans (n, H, W) sous une lumière (voir les sources C)."""
    n, H, W = plans.shape
    x0, y0, w, h = zone
    d = np.empty((h, w, 3), np.uint8)
    t = [None if a is None else np.ascontiguousarray(a, np.int32 if i == 3 else np.float32)
         for i, a in enumerate((g, c0, m, base, k, k0, demi))]
    g, c0, m, base, k, k0, demi = (None if a is None else a.ctypes.data for a in t)
    bibliotheque().depoli_eclairer(plans.ctypes.data, n, W, H, x0, y0, w, h, g, c0, m, base, k, k0, mode, force,
                                   demi, d.ctypes.data, fils)
    return d


def rendu(px, il, premul, a, etendue, dst, m, ol, fond, fond_lin, neg=None, olc=None, kl=None, fils=FILS,
          coin=(0, 0)):
    """Remplit dst (h, w) en 0xffRRGGBB. a : écran vers pixels de px ; etendue : (largeur, hauteur) de l'image.

    coin : (x0, y0) si px est la zone de l'image qui commence là ; a et etendue restent ceux de l'image. Le
    calcul est le même au bit près ; la zone doit contenir tous les pixels que la fenêtre touche.
    olc : None pour le chemin neutre (ol indexé par la lumière), sinon chemin réglé (tables indexées par sa racine).
    """
    H, W, nc = px.shape
    h, w = dst.shape
    a = np.ascontiguousarray(a, np.float64)
    m = np.ascontiguousarray(m, np.float32)
    fond_lin = np.ascontiguousarray(fond_lin, np.float32)
    # W sert de pas entre les lignes : le pointeur est reculé pour que (x0, y0) tombe sur le début de px
    base = px.ctypes.data - (coin[1] * W + coin[0]) * nc * px.dtype.itemsize
    bibliotheque().depoli_rendu(base, px.dtype == np.uint16, nc, premul, W, H + coin[1], il.ctypes.data,
                                il.shape[1], dst.ctypes.data, w, h, a.ctypes.data, etendue[0], etendue[1],
                                m.ctypes.data, ol.ctypes.data, fond, fond_lin.ctypes.data,
                                *(None if t is None else t.ctypes.data for t in (neg, olc, kl)), fils)
