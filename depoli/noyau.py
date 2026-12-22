"""Chargement du noyau C et calcul d'une fenêtre."""
import ctypes
import os
from pathlib import Path

import numpy as np

SOURCE = Path(__file__).with_name('noyau.c')
BIBLIOTHEQUE = Path(__file__).with_name('_noyau.so')
ABI = 1
FILS = min(8, os.cpu_count() or 1)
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
        lib.depoli_rendu.argtypes = [p, i, i, i, n, n, p, n, p, n, n, p, d, d, p, p, u, p, i]
        lib.depoli_moitie.argtypes = [p, i, i, i, n, n, p, n, p, i]
        lib.depoli_rendu.restype = lib.depoli_moitie.restype = None
        _lib = lib
    return _lib


def moitie(px, il, premul):
    """Niveau de pyramide suivant (voir noyau.c pour le codage)."""
    h, w, nc = px.shape
    d = np.empty(((h + 1) // 2, (w + 1) // 2, nc), np.uint16)
    bibliotheque().depoli_moitie(px.ctypes.data, px.dtype == np.uint16, nc, premul, w, h,
                                 il.ctypes.data, il.shape[1], d.ctypes.data, FILS)
    return d


def rendu(px, il, premul, a, etendue, dst, m, ol, fond, fond_lin, fils=FILS):
    """Remplit dst (h, w) en 0xffRRGGBB. a : écran vers pixels de px ; etendue : (largeur, hauteur) de l'image."""
    H, W, nc = px.shape
    h, w = dst.shape
    a = np.ascontiguousarray(a, np.float64)
    m = np.ascontiguousarray(m, np.float32)
    fond_lin = np.ascontiguousarray(fond_lin, np.float32)
    bibliotheque().depoli_rendu(px.ctypes.data, px.dtype == np.uint16, nc, premul, W, H, il.ctypes.data,
                                il.shape[1], dst.ctypes.data, w, h, a.ctypes.data, etendue[0], etendue[1],
                                m.ctypes.data, ol.ctypes.data, fond, fond_lin.ctypes.data, fils)
