"""RTI en mémoire, et ses pixels sous une lumière. Lecture des fichiers : rti_fichiers.py.

Formats et poids des lumières : d'après Relight (CNR-ISTI, GPL-3.0-or-later), src/legacy_rti.cpp et src/rti.cpp,
https://github.com/cnr-isti-vclab/relight.

Repère d'une lumière : (x, y) dans le plan de l'image, x vers la droite, y vers le haut, x² + y² <= 1 ;
(0, 0) : de face. Les plans sont gardés en 8 bits, ligne du haut d'abord :
  rgb   plan 3 t + c : terme t du canal c ;
  lrgb  plans 0 à 2 : couleur ; plan 3 + t : terme t de la luminance ;
  mycc  9 plans, canal Y, Cb ou Cr (rbf, base donnée par info.json).
Un plan vaut gain x octet + base ; les canaux sont des combinaisons linéaires des plans, en codes sRGB (0 à 1).
"""
import math
import threading
from collections import OrderedDict

import numpy as np

from depoli import couleur, noyau, textes
from depoli.lecture import memoire
from depoli.lecture.charge import PLUS_PETIT_NIVEAU, Charge, Source, allege, niveau_utile

NATUREL, RELIEF, REFLETS = 'naturel', 'relief', 'reflets'
RENDUS = (NATUREL, REFLETS, RELIEF)
_MODES = {NATUREL: 0, RELIEF: 1, REFLETS: 2}
FORCE = .5             # reflets : part du reflet dans le rendu
TERMES_HSH = (1, 4, 9)
LUMINANCE = np.array([.2126, .7152, .0722])
YCC_RVB = np.array([[1, .5, -.5], [1, 0, .5], [1, -.5, -.5]])    # Y, Cb, Cr de Relight vers R, V, B
# trois lumières à 45°, pour les normales
_AZIMUTS = [math.radians(a) for a in (90, 210, 330)]
LUMIERES_RELIEF = [(math.cos(a) * math.sqrt(.5), math.sin(a) * math.sqrt(.5)) for a in _AZIMUTS]
_INVERSE_RELIEF = np.linalg.inv([(x, y, math.sqrt(1 - x * x - y * y)) for x, y in LUMIERES_RELIEF])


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
    approchee = False
    apercu_appareil = mention = ''
    brut, vectoriel = None, False
    pages = orientation = 1
    bits = 8
    sans_profil = indisponible = True    # sRGB supposé ; ni histogramme ni zones écrêtées
    profil = couleur.SRGB
    matrice = couleur.SRGB.matrice
    marques = histogramme = resolution = origine = None

    def dire_profondeur(self):
        return textes.BITS.format(self.bits)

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

    def eclairer(self, lumiere=(0.0, 0.0), rendu=NATUREL, force=FORCE):
        return Eclairage(self, (float(lumiere[0]), float(lumiere[1])), rendu, force)


class Eclairage:
    """Un RTI sous une lumière : ce que rendu.rendre et la copie lisent comme une image."""

    apercu = None
    approchee = False
    apercu_appareil = mention = ''
    brut, vectoriel = None, False
    sans_profil = calculee = True
    profil = couleur.SRGB
    matrice = couleur.SRGB.matrice
    marques = origine = None
    pages = 1
    bits = bits_tableau = 8

    def __init__(self, rti, lumiere, rendu, force):
        self.rti = rti
        self.cle = lumiere, rendu, force if rendu == REFLETS else 0.0
        self.chemin, self.largeur, self.hauteur = rti.chemin, rti.largeur, rti.hauteur
        self.signature = rti.signature
        self.approche = False    # vrai quand la dernière source est une approximation

    def source(self, a, largeur, hauteur, marquer=False, vite=False, lourd=False):
        """Pixels calculés pour la fenêtre, à la manière de Charge.source."""
        rti, leger = self.rti, allege(a, vite, lourd)
        n = niveau_utile(a) + leger
        self.approche = False
        if n and (not vite or rti.connu(self.cle, n)):
            niveaux = rti.exact(self.cle, n)
            n = min(n, len(niveaux) - 1)
            self.approche = bool(leger)
            il, premul = ((couleur.table_fichier(couleur.SRGB.courbes, 8), False) if n == 0
                          else (couleur.TABLE_NIVEAUX, True))
            return Source(niveaux[n], il, premul, 1 << n, 1 << n)
        # En mouvement seulement, un niveau plus grossier quand le calcul juste approcherait 16 ms : entre 50 et 100 %,
        # ou reflets à 27 plans sur une grande réduction.
        pas, reflets = math.hypot(a[0], a[3]), self.cle[1] == REFLETS
        grossier = vite and not leger and len(rti.niveaux) > 1 and (
            not n and pas > 1.0001
            or n > 0 and reflets and rti.plans > 18 and pas / (1 << n) > 1.5)
        self.approche = n > 0 or bool(grossier)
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
        return Source(codes, couleur.table_fichier(couleur.SRGB.courbes, 8), False, e, e, x0, y0,
                              niveau=(W, H))

    def valeur(self, i, j):
        return [int(v) for v in self.rti.calculer(0, (i, j, 1, 1), *self.cle, fils=1)[0, 0]]

    def coordonnees_fichier(self, x, y):
        return x, y

    def figer(self):
        """L'image entière sous cette lumière, pour la copie."""
        memoire.exiger(3 * self.largeur * self.hauteur)
        codes = self.rti.calculer(0, (0, 0, self.largeur, self.hauteur), *self.cle)
        return Charge(self.chemin, codes, signature=self.signature, matrice=self.matrice, format='RTI',
                              sans_profil=True)
