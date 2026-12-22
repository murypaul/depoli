"""Fichiers RTI : lecture de PTM, HSH (.rti, .hsh) et Relight (info.json), et pixels sous une lumière.

Formats et poids des lumières : d'après Relight (CNR-ISTI, GPL-3.0-or-later), src/legacy_rti.cpp et src/rti.cpp,
https://github.com/cnr-isti-vclab/relight.

Repère d'une lumière : (x, y) dans le plan de l'image, x vers la droite, y vers le haut, x² + y² <= 1 ;
(0, 0) : de face. Les plans sont gardés en 8 bits, ligne du haut d'abord :
  rgb   plan 3 t + c : terme t du canal c ;
  lrgb  plans 0 à 2 : couleur ; plan 3 + t : terme t de la luminance ;
  mycc  9 plans, canal Y, Cb ou Cr (rbf, base donnée par info.json).
Un plan vaut gain x octet + base ; les canaux sont des combinaisons linéaires des plans, en codes sRGB (0 à 1).
"""
import json
import math
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from depoli import couleur, lecture, noyau, segments, textes
from depoli.dossier import INFO, nom

EXTENSIONS = ('.ptm', '.rti', '.hsh')
NATUREL, RELIEF, REFLETS = 'naturel', 'relief', 'reflets'
RENDUS = (NATUREL, REFLETS, RELIEF)
_MODES = {NATUREL: 0, RELIEF: 1, REFLETS: 2}
FORCE = .5             # reflets : part du reflet dans le rendu
PLUS_PETIT_NIVEAU = 512
COTE_MAXI = 1 << 17
TERMES_HSH = (1, 4, 9)
LUMINANCE = np.array([.2126, .7152, .0722])
YCC_RVB = np.array([[1, .5, -.5], [1, 0, .5], [1, -.5, -.5]])    # Y, Cb, Cr de Relight vers R, V, B
# trois lumières à 45°, pour les normales
_AZIMUTS = [math.radians(a) for a in (90, 210, 330)]
LUMIERES_RELIEF = [(math.cos(a) * math.sqrt(.5), math.sin(a) * math.sqrt(.5)) for a in _AZIMUTS]
_INVERSE_RELIEF = np.linalg.inv([(x, y, math.sqrt(1 - x * x - y * y)) for x, y in LUMIERES_RELIEF])


def _illisible(cause):
    return lecture.Illisible(textes.DEFECTUEUX.format(cause))


def _variante(detail):
    return lecture.Illisible(textes.VARIANTE.format(detail))


def poids_hsh(x, y):
    """Neuf harmoniques hémisphériques (lightWeightsHsh de Relight)."""
    z = math.sqrt(max(0.0, 1 - x * x - y * y))
    phi = math.atan2(y, x) % (2 * math.pi)
    c = math.cos(min(math.acos(min(z, 1.0)), math.pi / 2 - .01))
    s = math.sqrt(max(0.0, c - c * c))
    pi = math.pi
    return [1 / math.sqrt(2 * pi),
            math.sqrt(6 / pi) * math.cos(phi) * s,
            math.sqrt(3 / (2 * pi)) * (2 * c - 1),
            math.sqrt(6 / pi) * s * math.sin(phi),
            math.sqrt(30 / pi) * math.cos(2 * phi) * (c * c - c),
            math.sqrt(30 / pi) * math.cos(phi) * (2 * c - 1) * s,
            math.sqrt(5 / (2 * pi)) * (1 - 6 * c + 6 * c * c),
            math.sqrt(30 / pi) * (2 * c - 1) * s * math.sin(phi),
            math.sqrt(30 / pi) * (c * c - c) * math.sin(2 * phi)]


class Rti:
    """Un RTI en mémoire. Se rend par `eclairer`."""

    apercu = None
    nef = approchee = False
    pages = orientation = 1
    bits = 8
    sans_profil = indisponible = True    # sRGB supposé ; ni histogramme ni zones écrêtées
    profil = couleur.SRGB
    matrice = couleur.SRGB.matrice
    marques = histogramme = resolution = None

    def __init__(self, chemin, plans, gain, base, modele, espace, format_, compression, signature, poids,
                 lumieres=None, sigma=None, coefficients=None, canal=None):
        self.chemin, self.modele, self.espace = str(chemin), modele, espace
        self.format, self.compression, self.signature, self.poids = format_, compression, signature, poids
        self.gain, self.base = np.asarray(gain, float), np.asarray(base, float)
        self.lumieres, self.sigma, self.coefficients, self.canal = lumieres, sigma, coefficients, canal
        self.niveaux = [plans]
        while max(self.niveaux[-1].shape[1:]) > PLUS_PETIT_NIVEAU:
            self.niveaux.append(noyau.reduire_plans(self.niveaux[-1]))
        self._exacts = OrderedDict()    # (lumière, rendu, force) : image entière rendue et ses réductions
        self._verrou = threading.Lock()

    @property
    def largeur(self):
        return self.niveaux[0].shape[2]

    @property
    def hauteur(self):
        return self.niveaux[0].shape[1]

    @property
    def plans(self):
        return len(self.niveaux[0])

    @property
    def termes(self):
        """Coefficients par canal (rgb), de la luminance (lrgb) ou plans (mycc)."""
        return {'rgb': self.plans // 3, 'lrgb': self.plans - 3, 'mycc': self.plans}[self.espace]

    @property
    def variante(self):
        return f"{self.modele.split('-')[0].upper()} {self.espace.upper()}"

    @property
    def octets(self):
        with self._verrou:
            caches = sum(a.nbytes for niveaux in self._exacts.values() for a in niveaux)
        return sum(a.nbytes for a in self.niveaux) + caches

    def coordonnees_fichier(self, x, y):
        return x, y    # repère de l'image, ligne du haut d'abord

    def _poids(self, x, y):
        if self.modele == 'ptm':    # ordre des fichiers .ptm
            return [x * x, y * y, x * y, x, y, 1.0]
        if self.modele == 'ptm-relight':
            return [1.0, x, y, x * x, x * y, y * y]
        return poids_hsh(x, y)[:self.termes]

    def gains(self, lumiere):
        """(c0[3], g[3, plans]) : chaque canal vaut c0 + somme de g x octet."""
        x, y = lumiere
        g, c0 = np.zeros((3, self.plans)), np.zeros(3)
        if self.modele == 'rbf':
            w = self._poids_rbf(x, y)    # (plans + 1, 3)
            c0 += w[0] / 255
            for p, c in enumerate(self.canal):
                g[c, p] = w[p + 1, c] * self.gain[p]
                c0[c] += w[p + 1, c] * self.base[p]
            return c0, g
        poids = self._poids(x, y)
        for c in range(3 if self.espace == 'rgb' else 1):
            for t, q in enumerate(poids):
                p = 3 * t + c if self.espace == 'rgb' else 3 + t
                g[c, p] = q * self.gain[p]
                c0[c] += q * self.base[p]
        return c0, g

    def _poids_rbf(self, x, y):
        """Base pondérée par les lumières de prise de vue (gaussienne de rayon sigma, comme Relight)."""
        z = math.sqrt(max(0.0, 1 - x * x - y * y))
        d2 = ((self.lumieres - (x, y, z)) ** 2).sum(1)
        w = np.exp(-(d2 - d2.min()) / self.sigma ** 2)    # décalé : même résultat, sans nul général
        w /= w.sum()
        w[w <= .001] = 0
        w /= w.sum()
        return np.tensordot(w, self.coefficients, (0, 1))

    def _normales(self):
        """(k0[3], k[3, plans]) : normale avant normalisation, par les luminances sous trois lumières."""
        y = LUMINANCE if self.espace == 'rgb' else np.array([1.0, 0, 0])
        rendus = [self.gains(lumiere) for lumiere in LUMIERES_RELIEF]
        return (_INVERSE_RELIEF @ np.array([y @ c0 for c0, _ in rendus]),
                _INVERSE_RELIEF @ np.array([y @ g for _, g in rendus]))

    def calculer(self, niveau, zone, lumiere, rendu=NATUREL, force=FORCE, fils=noyau.FILS):
        """Codes sRGB (h, w, 3) de la zone (x0, y0, w, h) d'un niveau, sous la lumière."""
        c0, g = self.gains(lumiere)
        k0 = k = demi = None
        if rendu != NATUREL:
            k0, k = self._normales()
            x, y = lumiere
            h = np.array([x, y, math.sqrt(max(0.0, 1 - x * x - y * y)) + 1])
            demi = h / np.linalg.norm(h)
        return noyau.eclairer(self.niveaux[niveau], zone, g, c0, YCC_RVB if self.espace == 'mycc' else None,
                              (0, 1, 2) if self.espace == 'lrgb' else None, k, k0, _MODES[rendu], force, demi, fils)

    def exact(self, cle, profondeur):
        """Image entière rendue sous `cle`, puis ses réductions en lumière linéaire, comme pour un fichier."""
        with self._verrou:
            niveaux = self._exacts.pop(cle, None)
        if niveaux is None:
            niveaux = [self.calculer(0, (0, 0, self.largeur, self.hauteur), *cle)]
        il, premul = couleur.table_fichier(couleur.SRGB.courbes, 8), False
        while len(niveaux) <= profondeur and max(niveaux[-1].shape[:2]) > 1:
            if len(niveaux) > 1:
                il, premul = couleur.TABLE_NIVEAUX, True
            niveaux.append(noyau.moitie(niveaux[-1], il, premul))
        with self._verrou:
            self._exacts[cle] = niveaux
            while len(self._exacts) > 2:    # deux côtés, deux lumières
                self._exacts.popitem(last=False)
        return niveaux

    def connu(self, cle, profondeur):
        with self._verrou:
            return len(self._exacts.get(cle, ())) > profondeur

    def eclairer(self, lumiere=(0.0, 0.0), rendu=NATUREL, force=FORCE, vite=False):
        return Eclairage(self, (float(lumiere[0]), float(lumiere[1])), rendu, force, vite)


class Eclairage:
    """Un RTI sous une lumière : ce que rendu.rendre et la copie lisent comme une image."""

    apercu = None
    nef = approchee = False
    sans_profil = calculee = True
    profil = couleur.SRGB
    matrice = couleur.SRGB.matrice
    marques = None
    pages = 1
    bits = 8

    def __init__(self, rti, lumiere, rendu, force, vite):
        self.rti, self.vite = rti, vite
        self.cle = lumiere, rendu, force if rendu == REFLETS else 0.0
        self.chemin, self.largeur, self.hauteur = rti.chemin, rti.largeur, rti.hauteur
        self.signature = rti.signature
        self.approche = False    # vrai quand la dernière source vient des coefficients réduits

    def source(self, a, largeur, hauteur, marquer=False):
        """Pixels calculés pour la fenêtre, à la manière de Charge.source."""
        rti, n = self.rti, lecture.niveau_utile(a)
        self.approche = False
        if n and (not self.vite or rti.connu(self.cle, n)):
            niveaux = rti.exact(self.cle, n)
            n = min(n, len(niveaux) - 1)
            il, premul = ((couleur.table_fichier(couleur.SRGB.courbes, 8), False) if n == 0
                          else (couleur.TABLE_NIVEAUX, True))
            return lecture.Source(niveaux[n], il, premul, 1 << n, 1 << n)
        # En mouvement seulement, un niveau plus grossier quand le calcul juste dépasserait 16 ms : moins de moitié
        # de réduction à beaucoup de plans, ou reflets à 27 plans sur une grande réduction.
        pas, reflets = math.hypot(a[0], a[3]), self.cle[1] == REFLETS
        grossier = self.vite and len(rti.niveaux) > 1 and (
            not n and pas > 1.0001 and (rti.plans > 9 or reflets)
            or n > 0 and reflets and rti.plans > 18 and pas / (1 << n) > 1.5)
        self.approche = n > 0 or grossier
        n = min(n + grossier, len(rti.niveaux) - 1)
        H, W = rti.niveaux[n].shape[1:]
        e = 1 << n
        bornes = []
        for k, cote in ((0, W), (3, H)):
            coins = [a[k] * x + a[k + 1] * y + a[k + 2] for x in (0, largeur) for y in (0, hauteur)]
            marge = abs(a[k]) + abs(a[k + 1]) + 2 * e
            debut = min(max(int((min(coins) - marge) // e), 0), cote - 1)
            fin = max(min(int((max(coins) + marge) // e) + 1, cote), debut + 1)
            bornes.append((debut, fin - debut))
        (x0, w), (y0, h) = bornes
        codes = rti.calculer(n, (x0, y0, w, h), *self.cle)
        return lecture.Source(codes, couleur.table_fichier(couleur.SRGB.courbes, 8), False, e, e, x0, y0,
                              niveau=(W, H))

    def valeur(self, i, j):
        return [int(v) for v in self.rti.calculer(0, (i, j, 1, 1), *self.cle, fils=1)[0, 0]]

    def coordonnees_fichier(self, x, y):
        return x, y

    def figer(self):
        """L'image entière sous cette lumière, pour la copie."""
        lecture.exiger(3 * self.largeur * self.hauteur)
        codes = self.rti.calculer(0, (0, 0, self.largeur, self.hauteur), *self.cle)
        return lecture.Charge(self.chemin, codes, signature=self.signature, matrice=self.matrice, format='RTI',
                              sans_profil=True)


# lecture
def _plans(n, largeur, hauteur, annule, deja=0):
    """Vérifie les dimensions et la mémoire, puis alloue les plans (n, h, w)."""
    if not (0 < largeur <= COTE_MAXI and 0 < hauteur <= COTE_MAXI):
        raise _illisible(textes.DIMENSIONS_ABSURDES)
    # plans, leurs réductions, et deux images rendues entières avec les leurs
    lecture.exiger(largeur * hauteur * (n * 4 // 3 + 10) + deja, annule)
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
    par_tranche = max(1, lecture.TRANCHE // (largeur * composantes))
    for y in range(0, hauteur, par_tranche):
        segments.verifier(annule)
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
        segments.verifier(annule)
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
    import io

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


def info_dans(dossier):
    """Chemin de l'info.json d'un dossier, casse indifférente, ou None."""
    try:
        noms = sorted(n for n in os.listdir(dossier) if n.lower() == INFO)
    except OSError:
        return None
    return os.path.join(dossier, noms[0]) if noms else None


def _nombres(liste, n=None):
    a = np.asarray(liste, float)
    if a.ndim != 1 or not np.isfinite(a).all() or (n is not None and len(a) != n):
        raise _illisible(textes.INFO_ABSURDE)
    return a


def _relight(chemin, annule):
    etat = os.stat(chemin)
    if etat.st_size > 32 << 20:
        raise lecture.Illisible(textes.PAS_RELIGHT)
    with open(chemin, 'rb') as f:
        try:
            info = json.loads(f.read().decode('utf-8-sig'))
            modele, espace = str(info['type']), str(info['colorspace'])
            largeur, hauteur = int(info['width']), int(info['height'])
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            raise lecture.Illisible(textes.PAS_RELIGHT) from None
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

    dossier = os.path.dirname(chemin) or '.'
    presents = {p.lower(): p for p in os.listdir(dossier)}
    fichiers = []
    for i in range((n + 2) // 3):
        attendu = f'plane_{i}.jpg'
        if attendu not in presents:
            raise _illisible(textes.PLAN_ABSENT.format(attendu))
        fichiers.append(os.path.join(dossier, presents[attendu]))
    poids = etat.st_size + sum(os.path.getsize(p) for p in fichiers)
    fils = min(len(fichiers), noyau.FILS)
    plans = _plans(n, largeur, hauteur, annule, deja=largeur * hauteur * 6 * fils)

    def lire(i):
        segments.verifier(annule)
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
    """Lit un RTI. Lève lecture.Illisible ou segments.Annule."""
    if os.path.basename(chemin).lower() == INFO:
        return _relight(chemin, annule)
    with open(chemin, 'rb') as f:
        etat = os.fstat(f.fileno())
        tete = f.read(4)
        f.seek(0)
        if tete == b'PTM_':
            return _ptm(f, chemin, etat, annule)
        if tete.startswith(b'#'):
            return _hsh(f, chemin, etat, annule)
    raise lecture.Illisible(textes.PAS_RTI.format(nom(chemin)))
