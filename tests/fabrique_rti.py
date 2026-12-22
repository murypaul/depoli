"""RTI de synthèse et leur référence : écrits d'après les formats, sans le code testé.

Les tableaux sont en repère d'image : ligne 0 en haut ; une lumière (x, y) a y vers le haut.
"""
import io
import json
import math

import numpy as np
from PIL import Image

PTM = 'ptm'
TERMES_PTM = lambda x, y: [x * x, y * y, x * y, x, y, 1.0]           # noqa: E731  fichiers .ptm
TERMES_RELIGHT = lambda x, y: [1.0, x, y, x * x, x * y, y * y]       # noqa: E731


def termes_hsh(x, y):
    """Harmoniques hémisphériques : polynômes de Legendre décalés en cos θ, angle φ."""
    z = math.sqrt(max(0, 1 - x * x - y * y))
    phi = math.atan2(y, x)
    c = math.cos(min(math.acos(z), math.pi / 2 - .01))
    r = math.sqrt(c * (1 - c))
    k = lambda v: math.sqrt(v / math.pi)    # noqa: E731
    return [k(.5), k(6) * r * math.cos(phi), k(1.5) * (2 * c - 1), k(6) * r * math.sin(phi),
            -k(30) * r * r * math.cos(2 * phi), k(30) * (2 * c - 1) * r * math.cos(phi),
            k(2.5) * (6 * c * c - 6 * c + 1), k(30) * (2 * c - 1) * r * math.sin(phi),
            -k(30) * r * r * math.sin(2 * phi)]


def aleatoire(n, h, w, graine=1):
    """Octets variés mais lisses d'un pixel à l'autre."""
    rng = np.random.default_rng(graine)
    y, x = np.mgrid[0:h, 0:w]
    return np.array([np.clip(rng.uniform(60, 190) + rng.uniform(-40, 40) * np.sin(x / rng.uniform(5, 30))
                             + rng.uniform(-40, 40) * np.cos(y / rng.uniform(5, 30))
                             + rng.integers(-6, 7, (h, w)), 0, 255) for _ in range(n)]).astype(np.uint8)


def _codes(v):
    return np.clip(np.rint(v), 0, 255).astype(int)


# .ptm : coefficients (6, h, w) et couleur (h, w, 3), ou coefficients (3, 6, h, w)
ECHELLE_PTM, BIAIS_PTM = [1.5, 1.4, 1.2, 1.1, 1.3, 1.6], [150, 140, 130, 120, 135, 30]


def _bas_en_haut(a):
    return a[..., ::-1, :]


def ecrire_ptm(chemin, coefficients, couleur=None, echelle=ECHELLE_PTM, biais=BIAIS_PTM, version='1.2'):
    lrgb = couleur is not None
    h, w = coefficients.shape[-2:]
    tete = (f'PTM_{version}\nPTM_FORMAT_{"LRGB" if lrgb else "RGB"}\n{w}\n{h}\n'
            f'{" ".join(map(str, echelle))} \n{" ".join(map(str, biais))} \n').encode()
    if not lrgb:
        corps = b''.join(np.moveaxis(_bas_en_haut(coefficients[c]), 0, -1).tobytes() for c in range(3))
    else:
        six, rvb = np.moveaxis(_bas_en_haut(coefficients), 0, -1), couleur[::-1]
        corps = (six.tobytes() + rvb.tobytes() if version == '1.2'
                 else np.concatenate([six, rvb], -1).tobytes())
    chemin.write_bytes(tete + corps)


def ecrire_ptm_jpeg(chemin, coefficients, couleur, references=None):
    """PTM JPEG : plans en niveaux de gris, le plan 1 prédit par le 0, avec des écarts corrigés à part.

    Rend les plans tels qu'un lecteur doit les retrouver : (coefficients, couleur)."""
    h, w = coefficients.shape[-2:]
    plans = [*_bas_en_haut(coefficients), *np.moveaxis(couleur[::-1], -1, 0)]
    references = references or [-1, 0] + [-1] * 7
    flux, tailles, depassements, lus = [], [], [], []
    for k, plan in enumerate(plans):
        r = references[k]
        envoi = plan if r < 0 else (plan.astype(int) - lus[r] + 128).astype(np.uint8)
        tampon = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(envoi)).save(tampon, 'JPEG', quality=98)
        octets = tampon.getvalue()
        recu = np.array(Image.open(io.BytesIO(octets)))
        reconstruit = recu if r < 0 else (recu.astype(int) - 128 + lus[r]).astype(np.uint8)
        reconstruit = reconstruit.copy()
        ecart = bytearray()
        if k == 2:    # deux pixels donnés exactement
            for place in (0, w + 3):
                reconstruit.flat[place] = 7
                ecart += place.to_bytes(4, 'big') + bytes([7])
        lus.append(reconstruit)
        flux.append(octets + bytes(ecart))
        tailles.append(len(octets))
        depassements.append(len(ecart))
    zero = ' '.join('0' * 9)
    lignes = ['PTM_1.2', 'PTM_FORMAT_JPEG_LRGB', str(w), str(h), ' '.join(map(str, ECHELLE_PTM)),
              ' '.join(map(str, BIAIS_PTM)), '98', zero, zero, zero, ' '.join(map(str, range(9))),
              ' '.join(map(str, references)), ' '.join(map(str, tailles)), ' '.join(map(str, depassements))]
    chemin.write_bytes(('\n'.join(lignes) + '\n').encode() + b''.join(flux))
    tout = np.array([p[::-1] for p in lus])
    return tout[:6], np.moveaxis(tout[6:], 0, -1)


def reference_ptm(coefficients, couleur, lumiere, echelle=ECHELLE_PTM, biais=BIAIS_PTM):
    w = np.array(TERMES_PTM(*lumiere))
    e, b = np.array(echelle)[:, None, None], np.array(biais)[:, None, None]
    if couleur is None:
        return _codes(np.stack([((coefficients[c] - b) * e * w[:, None, None]).sum(0) for c in range(3)], -1))
    L = ((coefficients - b) * e * w[:, None, None]).sum(0)
    return _codes(L[..., None] * couleur / 255)


# .rti : coefficients (3, n, h, w)
def echelles_hsh(n):
    echelle, biais = np.linspace(.5, .3, n, dtype='f4'), np.linspace(-.25, -.15, n, dtype='f4')
    echelle[0], biais[0] = 1.8, .3    # terme constant : la référence n'est pas toute noire
    return echelle, biais


def ecrire_hsh(chemin, coefficients, echelle=None, biais=None):
    _, n, h, w = coefficients.shape
    if echelle is None:
        echelle, biais = echelles_hsh(n)
    pixels = coefficients.transpose(2, 3, 0, 1)    # par pixel : n rouges, n verts, n bleus ; haut en bas
    chemin.write_bytes(f'#HSH1.2\n#synthese\n3\n{w} {h} 3\n{n} 2 1\n'.encode() + np.asarray(echelle, '<f4').tobytes()
                       + np.asarray(biais, '<f4').tobytes() + pixels.tobytes())


def reference_hsh(coefficients, lumiere, echelle=None, biais=None):
    n = coefficients.shape[1]
    if echelle is None:
        echelle, biais = echelles_hsh(n)
    w = np.array(termes_hsh(*lumiere)[:n])
    v = coefficients / 255 * np.asarray(echelle, float)[None, :, None, None] + np.asarray(biais, float)[None, :, None,
                                                                                                      None]
    return _codes(255 * np.moveaxis((v * w[None, :, None, None]).sum(1), 0, -1))


# Relight : plans (n, h, w) en JPEG
def relight(dossier, plans, modele, espace, majuscules=False, **plus):
    """Écrit le dossier ; rend les plans tels que décodés (la référence part d'eux) et info.json."""
    dossier.mkdir()
    n, h, w = plans.shape
    lus = np.empty_like(plans)
    for i in range((n + 2) // 3):
        a = np.zeros((h, w, 3), np.uint8)
        a[..., :len(plans[3 * i:3 * i + 3])] = np.moveaxis(plans[3 * i:3 * i + 3], 0, -1)
        nom = dossier / (f'PLANE_{i}.jpg' if majuscules else f'plane_{i}.jpg')
        Image.fromarray(a).save(nom, 'JPEG', quality=100, subsampling=0)
        lus[3 * i:3 * i + 3] = np.moveaxis(np.array(Image.open(nom)), -1, 0)[:len(plans[3 * i:3 * i + 3])]
    echelle, biais = [1.0 + (p % 4) * .2 for p in range(n)], [.05 + (p % 5) * .1 for p in range(n)]
    if espace == 'lrgb':
        echelle[:3], biais[:3] = [1] * 3, [0] * 3
    if modele == 'hsh':    # termes constants forts : la référence n'est pas toute noire
        echelle, biais = [e * .3 for e in echelle], [.4] * n
        if espace == 'lrgb':
            echelle[:3], biais[:3] = [1] * 3, [0] * 3
        for p in ([3] if espace == 'lrgb' else [0, 1, 2]):
            echelle[p], biais[p] = 2.5, -.1
    info = dict(width=w, height=h, format='jpg', type=modele, colorspace=espace, nplanes=n, quality=100,
                materials=[dict(scale=echelle, bias=biais)], **plus)
    if modele == 'rbf':
        lumieres = info['lights']
        nl = len(lumieres) // 3
        rng = np.random.default_rng(5)
        base = rng.integers(100, 155, (n + 1, nl, 3))
        base[0] = rng.integers(60, 140, (nl, 3))
        info['basis'] = base.reshape(-1).tolist()
        info['materials'][0]['range'] = [90 + 5 * p for p in range(n)]
    (dossier / ('INFO.json' if majuscules else 'info.json')).write_text(json.dumps(info))
    return lus, info


def _deq(plans, info):
    m = info['materials'][0]
    return plans / 255 - np.array(m['bias'])[:, None, None], np.array(m['scale'])[:, None, None]


def reference_relight(plans, info, lumiere):
    modele, espace = info['type'], info['colorspace']
    d, s = _deq(plans.astype(float), info)
    v = d * s
    x, y = lumiere
    if modele == 'rbf':
        directions = np.array(info['lights']).reshape(-1, 3)
        z = math.sqrt(1 - x * x - y * y)
        p = np.exp(-((directions - (x, y, z)) ** 2).sum(1) / info['sigma'] ** 2)
        p /= p.sum()
        p[p <= .001] = 0
        p /= p.sum()
        n = len(plans)
        base = np.array(info['basis'], float).reshape(n + 1, len(directions), 3)
        base[1:] = (base[1:] - 127) / np.array(info['materials'][0]['range'])[:, None, None]
        lw = (base * p[None, :, None]).sum(1)
        c = [np.full(plans.shape[1:], lw[0, k]) for k in range(3)]
        ny1 = info['yccplanes'][1]
        for q in range(ny1):
            for k in range(3):
                c[k] = c[k] + 255 * v[q * 3 + k] * lw[q * 3 + k + 1, k]
        for q in range(ny1 * 3, n):
            c[0] = c[0] + 255 * v[q] * lw[q + 1, 0]
        luma, cb, cr = c
        g = luma + cr * 0 + cr / 2
        tmp = luma - cr / 2
        g = cr + tmp
        b = tmp - cb / 2
        return _codes(np.stack([b + cb, g, b], -1))
    w = np.array(TERMES_RELIGHT(x, y) if modele == 'ptm' else termes_hsh(x, y))
    if espace == 'lrgb':
        L = (v[3:] * w[:len(v) - 3, None, None]).sum(0)
        return _codes(np.moveaxis(L * plans[:3], 0, -1))
    n = len(plans) // 3
    return _codes(255 * np.stack([(v[c::3] * w[:n, None, None]).sum(0) for c in range(3)], -1))


# bosse : surface lambertienne, pour l'orientation des lumières et le relief
def bosse(cote=96):
    """(normales (h, w, 3) dans le repère image y vers le haut, albédo)."""
    y, x = np.mgrid[0:cote, 0:cote]
    u, v = (x - (cote - 1) / 2) / (cote / 3), ((cote - 1) / 2 - y) / (cote / 3)
    g = 1.2 * np.exp(-(u * u + v * v))
    n = np.stack([g * u, g * v, np.ones_like(u)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True), .8


DIRECTIONS = [(r * math.cos(a), r * math.sin(a)) for r in (0, .35, .65) for a in
              [k * math.pi / 6 for k in range(12)][:: 1 if r else 12]]


def ajuster_bosse(termes):
    """Coefficients (n, h, w) des moindres carrés de la bosse éclairée, valeurs 0 à 1."""
    normales, albedo = bosse()
    A = np.array([termes(x, y) for x, y in DIRECTIONS])
    vues = np.array([albedo * np.clip(normales @ (x, y, math.sqrt(1 - x * x - y * y)), 0, 1) for x, y in DIRECTIONS])
    c = np.linalg.lstsq(A, vues.reshape(len(DIRECTIONS), -1), rcond=None)[0]
    return c.reshape(-1, *normales.shape[:2])


def quantifier(c):
    """(octets, mini, étendue) : c = octet / 255 x étendue + mini, par plan."""
    mini = c.min(axis=(1, 2))
    etendue = np.maximum(c.max(axis=(1, 2)) - mini, 1e-3)
    return np.rint((c - mini[:, None, None]) / etendue[:, None, None] * 255).astype(np.uint8), mini, etendue


def bosse_en(chemin_dossier, genre):
    """Un fichier RTI de la bosse au format `genre` ; rend le chemin à ouvrir."""
    if genre == 'ptm':
        octets, mini, etendue = quantifier(ajuster_bosse(TERMES_PTM))
        echelle = etendue / 255 * 255    # coefficient (octet - biais) x échelle, en niveaux
        biais = np.rint(-mini / etendue * 255).astype(int)
        chemin = chemin_dossier / 'bosse.ptm'
        ecrire_ptm(chemin, octets, np.full((96, 96, 3), 255, np.uint8), echelle.tolist(), biais.tolist())
        return chemin
    if genre == 'hsh':
        c = ajuster_bosse(termes_hsh)
        mini = c.min(axis=(1, 2))
        etendue = np.maximum(c.max(axis=(1, 2)) - mini, 1e-3)
        octets = np.rint((c - mini[:, None, None]) / etendue[:, None, None] * 255).astype(np.uint8)
        chemin = chemin_dossier / 'bosse.rti'
        ecrire_hsh(chemin, np.stack([octets] * 3), etendue, mini)
        return chemin
    octets, mini, etendue = quantifier(ajuster_bosse(TERMES_RELIGHT))
    dossier = chemin_dossier / 'bosse'
    dossier.mkdir()
    plans = np.concatenate([np.full((3, 96, 96), 255, np.uint8), octets])
    for i in range(3):
        Image.fromarray(np.moveaxis(plans[3 * i:3 * i + 3], 0, -1)).save(dossier / f'plane_{i}.jpg', quality=100,
                                                                       subsampling=0)
    info = dict(width=96, height=96, format='jpg', type='ptm', colorspace='lrgb', nplanes=9,
                materials=[dict(scale=[1, 1, 1, *etendue], bias=[0, 0, 0, *(-mini / etendue)])])
    (dossier / 'info.json').write_text(json.dumps(info))
    return dossier / 'info.json'


H, W = 40, 56    # taille des RTI fabriqués
RBF = dict(sigma=.3, lights=[v for x, y in DIRECTIONS[:9] for v in (x, y, math.sqrt(1 - x * x - y * y))],
           yccplanes=[3, 3, 3])


def fabriquer(tmp_path, variante):
    """(chemin à ouvrir, référence(lumière) en codes (h, w, 3))."""
    if variante in ('ptm-lrgb', 'ptm-lrgb-1.1', 'ptm-rgb'):
        chemin = tmp_path / f'{variante}.ptm'
        if variante == 'ptm-rgb':
            c = aleatoire(18, H, W).reshape(3, 6, H, W)
            ecrire_ptm(chemin, c)
            return chemin, lambda lum: reference_ptm(c, None, lum)
        c = aleatoire(6, H, W)
        rvb = np.moveaxis(aleatoire(3, H, W, 2), 0, -1)
        ecrire_ptm(chemin, c, rvb, version='1.1' if variante.endswith('1.1') else '1.2')
        return chemin, lambda lum: reference_ptm(c, rvb, lum)
    if variante == 'ptm-jpeg':
        chemin = tmp_path / 'comprime.ptm'
        c, rvb = ecrire_ptm_jpeg(chemin, aleatoire(6, H, W), np.moveaxis(aleatoire(3, H, W, 2), 0, -1))
        return chemin, lambda lum: reference_ptm(c, rvb, lum)
    if variante.startswith('hsh-ordre'):
        n = int(variante[-1]) ** 2
        c = aleatoire(3 * n, H, W).reshape(3, n, H, W)
        chemin = tmp_path / f'{variante}.{"hsh" if n == 4 else "rti"}'
        ecrire_hsh(chemin, c)
        return chemin, lambda lum: reference_hsh(c, lum)
    modele, espace = variante.split('-')[1:]
    n = {'ptm-rgb': 18, 'ptm-lrgb': 9, 'hsh-rgb': 27, 'hsh-lrgb': 12, 'rbf-mycc': 9}[f'{modele}-{espace}']
    lus, info = relight(tmp_path / variante, aleatoire(n, H, W), modele, espace,
                          majuscules=modele == 'hsh', **(RBF if modele == 'rbf' else {}))
    return tmp_path / variante / ('INFO.json' if modele == 'hsh' else 'info.json'), \
        lambda lum: reference_relight(lus, info, lum)
