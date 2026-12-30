"""Noyau C : chargement de la bibliothèque et appels."""
import ctypes
import math
import os
from pathlib import Path

import numpy as np

SOURCES = sorted(Path(__file__).parent.glob('*.c'))
EN_TETES = sorted(Path(__file__).parent.glob('*.h'))
BIBLIOTHEQUE = Path(__file__).with_name('_noyau.so')
ABI = 8


def coeurs():
    """Coeurs logiques permis à ce processus."""
    if hasattr(os, 'sched_getaffinity'):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def nombre_de_fils(n):
    """Tous jusqu'à 4 coeurs ; au-delà, les trois quarts."""
    return max(min(n, 4), n * 3 // 4)


FILS = nombre_de_fils(coeurs())
COMMANDE = 'python -m depoli.compiler'

_lib = None
_reserves = {}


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
        lib.depoli_rendu.argtypes = [p, i, i, i, n, n, p, n, p, n, n, p, d, d, p, p, u, p, p, p, p, p, p, i]
        lib.depoli_colorer.argtypes = [p, n, p, i]
        lib.depoli_contraste_local.argtypes = [p, n, n, n, ctypes.c_float, p, p, p, p, u, i]
        lib.depoli_doubler.argtypes = [p, n, p, n, n, n, n, p, p, u, i]
        lib.depoli_quantifier.argtypes = [p, p, ctypes.c_float, p, n, n, n, n, u, i]
        lib.depoli_analyse.argtypes = [p, i, i, n, n, p, p, i]
        lib.depoli_reduire.argtypes = [p, n, n, p, i]
        lib.depoli_marquer.argtypes = [p, n, n, p, n, n, p, d, d, p, i]
        lib.depoli_moitie.argtypes = [p, i, i, i, n, n, p, n, p, i]
        lib.depoli_copier.argtypes = [p, i, i, i, n, p, n, p, d, d, p, p, p, n, n, p, i]
        lib.depoli_repartir.argtypes = [p, n, i, p, p, n, i]
        lib.depoli_reduire_plans.argtypes = [p, i, n, n, p, i]
        lib.depoli_eclairer.argtypes = [p, i, n, n, n, n, n, n, p, p, p, p, p, p, i, ctypes.c_float, p, p, i]
        for f in (lib.depoli_rendu, lib.depoli_moitie, lib.depoli_analyse, lib.depoli_reduire, lib.depoli_marquer,
                  lib.depoli_copier, lib.depoli_repartir, lib.depoli_reduire_plans, lib.depoli_eclairer,
                  lib.depoli_colorer, lib.depoli_contraste_local, lib.depoli_quantifier,
                  lib.depoli_doubler):
            f.restype = None
        _lib = lib
    return _lib


def moitie(px, il, premul):
    """Niveau de pyramide suivant (voir les sources C pour le codage)."""
    px = np.ascontiguousarray(px)    # une image pivotée arrive comme une vue à pas négatifs
    h, w, nc = px.shape
    d = np.empty(((h + 1) // 2, (w + 1) // 2, nc), np.uint16)
    bibliotheque().depoli_moitie(px.ctypes.data, px.dtype == np.uint16, nc, premul, w, h,
                                 il.ctypes.data, il.shape[1], d.ctypes.data, FILS)
    return d


def analyse(px, fils):
    """(marques d'écrêtage (h, w), histogramme (3, 256)) des valeurs du fichier."""
    px = np.ascontiguousarray(px)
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


def copier(px, assoc, il, lum, gain, k, vers, retour, ol, fils=FILS, maxi=65535):
    """Tons de la copie : codes du fichier (h, w, c) vers codes du même espace, de 0 à `maxi`, en
    entiers de 16 bits (voir les sources C)."""
    px = np.ascontiguousarray(px)
    d = np.empty(px.shape, np.uint16)
    il, ol, vers, retour = (np.ascontiguousarray(t, np.float64) for t in (il, ol, vers, retour))
    lum = None if lum is None else np.ascontiguousarray(lum, np.float64)
    bibliotheque().depoli_copier(px.ctypes.data, px.dtype == np.uint16, px.shape[2], assoc, px.shape[0] * px.shape[1],
                                 il.ctypes.data, il.shape[1], None if lum is None else lum.ctypes.data, gain, k,
                                 vers.ctypes.data, retour.ctypes.data, ol.ctypes.data, ol.shape[1], maxi,
                                 d.ctypes.data, fils)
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
          coin=(0, 0), flottants=None):
    """Remplit dst (h, w) en 0xffRRGGBB. a : écran vers pixels de px ; etendue : (largeur, hauteur) de l'image.

    coin : (x0, y0) si px est la zone de l'image qui commence là ; a et etendue restent ceux de l'image. Le
    calcul est le même au bit près ; la zone doit contenir tous les pixels que la fenêtre touche.
    olc : None pour le chemin neutre (ol indexé par la lumière), sinon chemin réglé (tables indexées par sa racine).
    flottants : (olf, olfc) pour le chemin flottant ; dst est alors (h, w, 4) en float32.
    """
    H, W, nc = px.shape
    h, w = dst.shape[:2]
    a = np.ascontiguousarray(a, np.float64)
    m = np.ascontiguousarray(m, np.float32)
    tables = neg, olc, kl, *(flottants or (None, None))
    fond_lin = np.ascontiguousarray(fond_lin, np.float32)
    # W sert de pas entre les lignes : le pointeur est reculé pour que (x0, y0) tombe sur le début de px
    base = px.ctypes.data - (coin[1] * W + coin[0]) * nc * px.dtype.itemsize
    bibliotheque().depoli_rendu(base, px.dtype == np.uint16, nc, premul, W, H + coin[1], il.ctypes.data,
                                il.shape[1], dst.ctypes.data, w, h, a.ctypes.data, etendue[0], etendue[1],
                                m.ctypes.data, ol.ctypes.data, fond, fond_lin.ctypes.data,
                                *(None if t is None else t.ctypes.data for t in tables), fils)


def doubler(src, w, h, dx, dy, boite, cases, fond, fils=FILS):
    """Fenêtre (h, w) depuis son rendu à demi-définition `src` (voir les sources C)."""
    d = np.empty((h, w), np.uint32)
    boite, cases = np.array(boite, np.int64), np.array(cases, np.int64)
    bibliotheque().depoli_doubler(src.ctypes.data, src.shape[1], d.ctypes.data, w, h, dx, dy, boite.ctypes.data,
                                  cases.ctypes.data, fond, fils)
    return d


def colorer(codes, matrice, fils=FILS):
    """matrice (3, 4) appliquée en place aux codes (h, w, 4) des pixels de l'image."""
    bibliotheque().depoli_colorer(codes.ctypes.data, codes.shape[0] * codes.shape[1], matrice.ctypes.data, fils)


def reserve(role, forme, dtype):
    """Tableau de travail réutilisé d'un dessin à l'autre (fil de l'interface seulement) : son contenu ne vaut que
    jusqu'à la demande suivante du même rôle."""
    octets = math.prod(forme) * np.dtype(dtype).itemsize
    brut = _reserves.get(role)
    if brut is None or brut.nbytes < octets:
        brut = _reserves[role] = np.empty(octets, np.uint8)
    return brut[:octets].view(dtype).reshape(forme)


def contraste_local(codes, rayon, dose, matrice=None, fond=None, fils=FILS):
    """Contraste local sur les codes (h, w, 4), après `matrice` (3, 4) s'il y en a une. Rend la fenêtre sans la
    marge `rayon` : en 0xffRRGGBB si `fond` est donné, sinon la vue des codes, modifiés en place."""
    H, W = codes.shape[:2]
    y, dedans = reserve('luminance', (H, W), np.uint16), reserve('dedans', (H, W), np.uint8)
    d = None if fond is None else np.empty((H - 2 * rayon, W - 2 * rayon), np.uint32)
    bibliotheque().depoli_contraste_local(codes.ctypes.data, W, H, rayon, dose,
                                          None if matrice is None else matrice.ctypes.data, y.ctypes.data,
                                          dedans.ctypes.data, None if d is None else d.ctypes.data, fond or 0, fils)
    return codes[rayon:H - rayon, rayon:W - rayon] if d is None else d


def quantifier(codes, fond, autre=None, facteur=1.0, fils=FILS):
    """Codes (h, w, 4) en 0xffRRGGBB (h, w) ; avec `autre`, de même taille : la différence, amplifiée."""
    h, w = codes.shape[:2]
    d = np.empty((h, w), np.uint32)
    # chacun a son pas : une fenêtre passée par le contraste local est une vue sans sa marge
    vers, pas = (None, 0) if autre is None else (autre.ctypes.data, autre.strides[0] // 16)
    bibliotheque().depoli_quantifier(codes.ctypes.data, vers, facteur, d.ctypes.data, w, h, codes.strides[0] // 16,
                                     pas, fond, fils)
    return d
