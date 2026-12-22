"""Lecture des fichiers RTI : PTM, HSH (.rti, .hsh) et Relight (info.json).

Formats : d'après Relight (CNR-ISTI, GPL-3.0-or-later), src/legacy_rti.cpp et src/rti.cpp,
https://github.com/cnr-isti-vclab/relight."""
import io
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from depoli import noyau, textes
from depoli.lecture import dossier, memoire, segments
from depoli.lecture.erreurs import Illisible, verifier
from depoli.lecture.rti import TERMES_HSH, Rti

COTE_MAXI = 1 << 17    # au-delà, les dimensions annoncées sont absurdes


def _illisible(cause):
    return Illisible(textes.DEFECTUEUX.format(cause))


def _variante(detail):
    return Illisible(textes.VARIANTE.format(detail))


def _plans(n, largeur, hauteur, annule, deja=0):
    """Vérifie les dimensions et la mémoire, puis alloue les plans (n, h, w)."""
    if not (0 < largeur <= COTE_MAXI and 0 < hauteur <= COTE_MAXI):
        raise _illisible(textes.DIMENSIONS_ABSURDES)
    # plans, leurs réductions, et deux images rendues entières avec les leurs
    memoire.exiger(largeur * hauteur * (n * 4 // 3 + 10) + deja, annule)
    return np.empty((n, hauteur, largeur), np.uint8)


def _mots(f, n, genre):
    """n nombres lus ligne par ligne."""
    mots = []
    while len(mots) < n:
        ligne = f.readline(4096)
        if not ligne.endswith(b'\n'):
            raise _illisible(textes.EN_TETE)
        try:
            mots += [genre(m) for m in ligne.split()]
        except ValueError:
            raise _illisible(textes.EN_TETE) from None
    if len(mots) != n or not all(math.isfinite(m) for m in mots):
        raise _illisible(textes.EN_TETE)
    return mots


def _reste(f, taille):
    return taille - f.tell()


def _entrelaces(f, plans, composantes, vers, de_bas_en_haut, annule):
    """Lit, par tranches de lignes, des pixels de `composantes` octets et les range dans les plans."""
    _, hauteur, largeur = plans.shape
    par_tranche = max(1, segments.TRANCHE // (largeur * composantes))
    for y in range(0, hauteur, par_tranche):
        verifier(annule)
        n = min(par_tranche, hauteur - y)
        tampon = np.empty((n, largeur, composantes), np.uint8)
        if f.readinto(memoryview(tampon).cast('B')) != tampon.nbytes:
            raise _illisible(textes.TRONQUE)
        if de_bas_en_haut:
            tampon = np.ascontiguousarray(tampon[::-1])
        noyau.repartir(tampon, n * largeur, vers, plans, (hauteur - y - n if de_bas_en_haut else y) * largeur)


def _ptm(f, chemin, etat, annule):
    if f.readline(64).strip() not in (b'PTM_1.1', b'PTM_1.2'):
        raise _variante(textes.VERSION_PTM)
    f.seek(0)
    version, genre = f.readline(64).strip(), f.readline(64).strip().decode('latin-1')
    formats = {'PTM_FORMAT_RGB': ('rgb', False), 'PTM_FORMAT_LRGB': ('lrgb', False),
               'PTM_FORMAT_JPEG_RGB': ('rgb', True), 'PTM_FORMAT_JPEG_LRGB': ('lrgb', True)}
    if genre not in formats:
        raise _variante(genre[:40] or textes.EN_TETE)
    espace, jpeg = formats[genre]
    largeur, hauteur = _mots(f, 2, int)
    echelle = _mots(f, 6, float)
    biais = _mots(f, 6, int)
    n = 9 if espace == 'lrgb' else 18
    if espace == 'lrgb':
        gain, base = [0] * 3 + [s / 255 for s in echelle], [0] * 3 + [-b * s / 255 for b, s in
                                                                     zip(biais, echelle, strict=True)]
    else:
        gain = [s / 255 for s in echelle for _ in range(3)]
        base = [-b * s / 255 for b, s in zip(biais, echelle, strict=True) for _ in range(3)]
    if jpeg:
        plans = _ptm_jpeg(f, n, largeur, hauteur, etat.st_size, annule)
        if espace == 'lrgb':    # fichier : six coefficients puis la couleur
            plans = np.ascontiguousarray(plans[[6, 7, 8, 0, 1, 2, 3, 4, 5]])
    else:
        if _reste(f, etat.st_size) < largeur * hauteur * n and 0 < largeur <= COTE_MAXI and 0 < hauteur:
            raise _illisible(textes.TRONQUE)
        plans = _plans(n, largeur, hauteur, annule)
        if espace == 'rgb':    # trois blocs : rouge, vert, bleu
            for c in range(3):
                _entrelaces(f, plans, 6, [3 * t + c for t in range(6)], True, annule)
        elif version == b'PTM_1.2':
            _entrelaces(f, plans, 6, range(3, 9), True, annule)
            _entrelaces(f, plans, 3, range(3), True, annule)
        else:
            _entrelaces(f, plans, 9, [*range(3, 9), 0, 1, 2], True, annule)
    return Rti(chemin, plans, gain, base, 'ptm', espace, 'PTM', 'JPEG' if jpeg else textes.AUCUNE,
               (etat.st_mtime_ns, etat.st_size), etat.st_size)


def _ptm_jpeg(f, n, largeur, hauteur, taille, annule):
    """Plans compressés en JPEG, dans l'ordre du fichier (LRTi::decodeJPEG de Relight)."""
    _mots(f, 1, int)    # qualité
    transformations = [_mots(f, n, int) for _ in range(3)]    # transformation, mouvement x, mouvement y
    ordre, references, tailles, depassements = (_mots(f, n, int) for _ in range(4))
    if any(any(t) for t in transformations):
        raise _variante(textes.PTM_TRANSFORME)
    if (sorted(ordre) != list(range(n)) or any(not -1 <= r < n for r in references)
            or any(t <= 0 for t in tailles) or any(d < 0 or d % 5 for d in depassements)):
        raise _illisible(textes.EN_TETE)
    positions = [f.tell()]
    for t, d in zip(tailles, depassements, strict=True):
        positions.append(positions[-1] + t + d)
    if positions[-1] > taille:
        raise _illisible(textes.TRONQUE)
    plans = _plans(n, largeur, hauteur, annule)
    faits = set()
    for k in sorted(range(n), key=ordre.__getitem__):
        verifier(annule)
        f.seek(positions[k])
        octets = f.read(tailles[k])
        plan = _jpeg(octets, 'L', largeur, hauteur)
        r = references[k]
        if r >= 0:
            if r not in faits:
                raise _illisible(textes.EN_TETE)
            plan = plan - np.uint8(128) + plans[r][::-1]    # octets : modulo 256, comme Relight
        plan = np.array(plan)
        ecarts = np.frombuffer(f.read(depassements[k]), np.uint8).reshape(-1, 5)
        places = ecarts[:, :4].astype(np.int64) @ (1 << 24, 1 << 16, 1 << 8, 1)
        if len(places) and places.max() >= plan.size:
            raise _illisible(textes.EN_TETE)
        plan.reshape(-1)[places] = ecarts[:, 4]
        plans[k] = plan[::-1]    # lignes de bas en haut, comme sans compression
        faits.add(k)
    return plans


def _jpeg(source, mode, largeur, hauteur):
    with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as im:
        if im.size != (largeur, hauteur) or im.mode != mode:
            raise _illisible(textes.PLAN_AUTRE)
        return np.array(im)


def _hsh(f, chemin, etat, annule):
    ligne = f.readline(4096)
    while ligne.startswith(b'#'):
        ligne = f.readline(4096)
    if ligne.strip() != b'3':
        raise _variante(textes.RTI_AUTRE)
    largeur, hauteur, composantes = _mots(f, 3, int)
    termes, _, _ = _mots(f, 3, int)
    if composantes != 3:
        raise _variante(textes.RTI_CANAUX.format(composantes))
    if termes not in TERMES_HSH:
        raise _variante(textes.RTI_TERMES.format(termes))
    valeurs = f.read(8 * termes)
    if len(valeurs) != 8 * termes or _reste(f, etat.st_size) < largeur * hauteur * 3 * termes:
        raise _illisible(textes.TRONQUE)
    echelle, biais = np.frombuffer(valeurs, '<f4').astype(float).reshape(2, termes)
    if not np.isfinite((echelle, biais)).all():
        raise _illisible(textes.EN_TETE)
    plans = _plans(3 * termes, largeur, hauteur, annule)
    # par pixel : les termes du rouge, puis du vert, puis du bleu
    _entrelaces(f, plans, 3 * termes, [3 * t + c for c in range(3) for t in range(termes)], False, annule)
    return Rti(chemin, plans, np.repeat(echelle / 255, 3), np.repeat(biais, 3), 'hsh', 'rgb', 'HSH',
               textes.AUCUNE, (etat.st_mtime_ns, etat.st_size), etat.st_size)


def _nombres(liste, n=None):
    a = np.asarray(liste, float)
    if a.ndim != 1 or not np.isfinite(a).all() or (n is not None and len(a) != n):
        raise _illisible(textes.INFO_ABSURDE)
    return a


def _relight(chemin, annule):
    etat = os.stat(chemin)
    if etat.st_size > 32 << 20:
        raise Illisible(textes.PAS_RELIGHT)
    with open(chemin, 'rb') as f:
        try:
            info = json.loads(f.read().decode('utf-8-sig'))
            modele, espace = str(info['type']), str(info['colorspace'])
            largeur, hauteur = int(info['width']), int(info['height'])
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            raise Illisible(textes.PAS_RELIGHT) from None
    detail = f'{modele} {espace}'[:40]
    if (modele, espace) not in (('ptm', 'rgb'), ('ptm', 'lrgb'), ('hsh', 'rgb'), ('hsh', 'lrgb'), ('rbf', 'mycc')):
        raise _variante(detail)
    rbf = {}
    try:
        if espace == 'mycc':
            par_canal = [int(v) for v in info['yccplanes']]
            n = sum(par_canal)
            if len(par_canal) != 3 or min(par_canal) < 0 or not 0 < n <= 64 or max(par_canal[1:]) > par_canal[0]:
                raise _illisible(textes.INFO_ABSURDE)
        else:
            n = int(info['nplanes'])
        matiere = info['materials'][0]
        echelle, biais = _nombres(matiere['scale'], n), _nombres(matiere['bias'], n)
        if modele == 'rbf':
            lumieres = _nombres(info['lights'])
            if not len(lumieres) or len(lumieres) % 3 or len(lumieres) > 3 * 4096:
                raise _illisible(textes.INFO_ABSURDE)
            lumieres = lumieres.reshape(-1, 3)
            etendue, sigma = _nombres(matiere['range'], n), float(info['sigma'])
            if not (etendue != 0).all() or not 0 < sigma < 1e3:
                raise _illisible(textes.INFO_ABSURDE)
            coefficients = _nombres(info['basis'], (n + 1) * len(lumieres) * 3).reshape(n + 1, len(lumieres), 3)
            coefficients[1:] = (coefficients[1:] - 127) / etendue[:, None, None]
            # Y, Cb, Cr entrelacés tant que les trois ont des plans, puis le reste de Y
            nc = min(par_canal[1:])
            rbf = dict(lumieres=lumieres, sigma=sigma, coefficients=coefficients,
                       canal=[p % 3 if p < 3 * nc else 0 for p in range(n)])
    except (KeyError, TypeError, ValueError, IndexError, OverflowError):
        raise _illisible(textes.INFO_ABSURDE) from None
    termes = {'ptm': (6,), 'hsh': TERMES_HSH}.get(modele)
    if termes and not (espace == 'rgb' and n % 3 == 0 and n // 3 in termes or espace == 'lrgb' and n - 3 in termes):
        raise _variante(textes.PLANS.format(detail, n))

    racine = os.path.dirname(chemin) or '.'
    presents = {p.lower(): p for p in os.listdir(racine)}
    fichiers = []
    for i in range((n + 2) // 3):
        attendu = f'plane_{i}.jpg'
        if attendu not in presents:
            raise _illisible(textes.PLAN_ABSENT.format(attendu))
        fichiers.append(os.path.join(racine, presents[attendu]))
    poids = etat.st_size + sum(os.path.getsize(p) for p in fichiers)
    fils = min(len(fichiers), noyau.FILS)
    plans = _plans(n, largeur, hauteur, annule, deja=largeur * hauteur * 6 * fils)

    def lire(i):
        verifier(annule)
        a = _jpeg(fichiers[i], 'RGB', largeur, hauteur)
        for c in range(min(3, n - 3 * i)):
            plans[3 * i + c] = a[:, :, c]

    with ThreadPoolExecutor(fils) as ouvriers:
        list(ouvriers.map(lire, range(len(fichiers))))
    gain, base = echelle / 255, -biais * echelle
    modele_ = 'ptm-relight' if modele == 'ptm' else modele
    return Rti(chemin, plans, gain, base, modele_, espace, 'Relight', 'JPEG', (etat.st_mtime_ns, etat.st_size),
               poids, **rbf)


def charger(chemin, annule=None):
    """Lit un RTI. Lève Illisible ou Annule."""
    if os.path.basename(chemin).lower() == dossier.INFO:
        return _relight(chemin, annule)
    with open(chemin, 'rb') as f:
        etat = os.fstat(f.fileno())
        tete = f.read(4)
        f.seek(0)
        if tete == b'PTM_':
            return _ptm(f, chemin, etat, annule)
        if tete.startswith(b'#'):
            return _hsh(f, chemin, etat, annule)
    raise Illisible(textes.PAS_RTI.format(dossier.nom(chemin)))
