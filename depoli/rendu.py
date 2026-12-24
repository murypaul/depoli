"""Calcul d'une fenêtre d'écran : niveau de pyramide, profil de l'écran, noyau, outils d'analyse. Sert à tout
affichage."""
import math
from dataclasses import dataclass, replace

import numpy as np
from PIL import Image

from depoli import couleur, noyau
from depoli.filtres import AUCUN

OMBRES, LUMIERES = 0xff4080ff, 0xffff4033    # couleurs des zones écrêtées


@dataclass(frozen=True)
class Reglages:
    """Aides qui changent les tons, à l'écran seulement."""
    exposition: float = 0.0    # IL
    contraste: int = 0         # -100 à 100
    negatif: bool = False
    gris: bool = False


NEUTRE = Reglages()


class Ecran:
    """Ce qui dépend du profil de l'écran."""

    def __init__(self, octets=None):
        self.sans_profil = self.approchee = False
        self.nom, self.source = '', ''
        self._code = None
        self._contraste = {}
        self._flottantes = {}
        self.profil = couleur.SRGB
        self._lcms = None
        if not octets:
            self.sans_profil = True
        else:
            try:
                self._adopter(couleur.lire_profil(octets))
            except Exception:    # profil illisible ou refusé par lcms : sRGB, et l'écran le dit
                self.approchee = True
        self.table = couleur.table_ecran(self.profil)

    def _adopter(self, profil):
        if profil.espace != 'RGB ':
            raise couleur.ProfilIllisible('espace')
        self.nom = profil.nom
        if profil.exact:
            self.profil = profil
        else:    # calcul en sRGB, puis lcms
            self._lcms = couleur.transformation_lcms(couleur.SRGB, profil, 'RGB')
            self.approchee = True

    def tables(self, contraste, alpha):
        """(ol, olc, kl) du chemin réglé ; kl ne sert qu'aux pixels translucides."""
        if self._code is None:
            self._code = couleur.code_ecran(self.profil)
            self._ol = np.ascontiguousarray(np.rint(self._code * 255), np.uint8)
        if not contraste:
            return self._ol, self._ol, None
        cle = contraste, alpha
        if cle not in self._contraste:
            # deux images comparées peuvent différer par leur alpha : les deux tables restent
            code = np.clip(.5 + couleur.facteur_contraste(contraste) * (self._code - .5), 0, 1)
            olc = np.ascontiguousarray(np.rint(code * 255), np.uint8)
            kl = np.ascontiguousarray([c(v) for c, v in zip(self.profil.courbes, code, strict=True)],
                                      np.float32) if alpha else None
            self._contraste = {c: t for c, t in self._contraste.items() if c[0] == contraste}
            self._contraste[cle] = olc, kl
        return (self._ol, *self._contraste[cle])

    def flottantes(self, contraste):
        """(olf, olfc) : courbe d'écran, puis courbe et contraste, en codes flottants."""
        if self._code is None:
            self.tables(0, False)
        if contraste not in self._flottantes:
            code = np.clip(.5 + couleur.facteur_contraste(contraste) * (self._code - .5), 0, 1)
            self._flottantes = {0: np.ascontiguousarray(self._code, np.float32),
                                contraste: np.ascontiguousarray(code, np.float32)}
        return self._flottantes[0], self._flottantes[contraste]

    def lineaire(self, code):
        return [float(c(code / 255)) for c in self.profil.courbes]

    def corriger(self, tampon):
        if self._lcms is None:
            return
        from PIL import ImageCms

        h, w = tampon.shape
        rvb = np.ascontiguousarray(tampon.view(np.uint8).reshape(h, w, 4)[:, :, 2::-1])
        sortie = np.array(ImageCms.applyTransform(Image.fromarray(rvb, 'RGB'), self._lcms), np.uint32)
        tampon[:] = 0xff000000 | sortie[:, :, 0] << 16 | sortie[:, :, 1] << 8 | sortie[:, :, 2]


def _codes(image, ecran, a, largeur, hauteur, fond, reglages, filtres, marquer=False, flottant=False, role=0,
           quantifie=False, vite=False, cran=0):
    """Fenêtre calculée par le noyau : (tampon, source, ax, etendue). flottant : la fenêtre passe par les codes
    flottants et les outils ; rendue en codes (h, w, 4), ou en 0xffRRGGBB si `quantifie`."""
    grise = reglages.gris or filtres.canal is not None
    r = filtres.rayon if flottant else 0
    if r:    # le voisinage des bords de la fenêtre est calculé avec elle
        a = [a[0], a[1], a[2] - (a[0] + a[1]) * r, a[3], a[4], a[5] - (a[3] + a[4]) * r]
    vite = vite and not (flottant and filtres.a_mesurer and not grise)
    # cran 0 : seuls les calculs lourds lisent un niveau plus grossier ; cran 1 : tous ; cran 2 : la demi-définition
    # suffit, sans autre niveau demandé
    s = image.source(a, largeur + 2 * r, hauteur + 2 * r, marquer, vite, lourd=cran == 1 or flottant and not cran)
    if filtres.couleurs is not None and s.px.shape[2] <= 2:
        filtres.couleurs.sans_couleur()
    matrice, ol, neg, olc, kl = couleur.matrice_ecran(image.matrice, ecran.profil), ecran.table, None, None, None
    if filtres.canal is not None:    # le canal du fichier en gris : blanc relatif, les trois sorties sont égales
        matrice = np.zeros_like(matrice)
        matrice[:, filtres.canal] = 1
    if flottant or reglages != NEUTRE:
        # exposition et gris sont linéaires : ils se composent dans la matrice, après le négatif
        matrice = matrice * np.float32(2.0 ** reglages.exposition)
        if reglages.gris:
            matrice = np.outer(matrice.sum(axis=1), couleur.luminance(image.matrice))
        ol, olc, kl = ecran.tables(reglages.contraste, s.px.shape[2] in (2, 4))
        neg = couleur.TABLE_NEGATIF if reglages.negatif else None
    flottants = ecran.flottantes(reglages.contraste) if flottant else None
    taille = (hauteur + 2 * r, largeur + 2 * r)
    tampon = (noyau.reserve(f'codes{role}', (*taille, 4), np.float32) if flottant
              else np.empty(taille, np.uint32))
    ax = [a[0] / s.ex, a[1] / s.ex, a[2] / s.ex, a[3] / s.ey, a[4] / s.ey, a[5] / s.ey]
    w, h = s.niveau or (s.px.shape[1], s.px.shape[0])
    etendue = min(image.largeur / s.ex, w), min(image.hauteur / s.ey, h)
    noyau.rendu(s.px, s.il, s.premul, ax, etendue, tampon, matrice, ol,
                0xff000000 | fond * 0x010101, ecran.lineaire(fond), neg, olc, kl, coin=(s.x0, s.y0),
                flottants=flottants)
    if flottant:
        provisoire = getattr(image, 'etat', (False,))[0]
        tampon = filtres.appliquer(tampon, grise or s.px.shape[2] <= 2, provisoire,
                                   0xff000000 | fond * 0x010101 if quantifie else None)
    return tampon, s, ax, etendue


def _par_quarts(a):
    """Vrai si l'application écran vers image `a` suit les axes : quarts de tour, sans rotation fine."""
    return a[1] == 0 == a[3] or a[0] == 0 == a[4]


def a_demi(image, vite, cran, filtres, a=None):
    """Vrai si ce rendu se fait à demi-définition. Jamais tant que les statistiques sont à mesurer, ni pour un
    fichier lu par zones sans niveaux en mémoire : il faudrait en lire d'autres. Ni sous une rotation fine `a`."""
    return (bool(vite) and cran > 1 and not filtres.a_mesurer and getattr(image, 'reductible', True)
            and (a is None or _par_quarts(a)))


class _Demi:
    """La fenêtre à demi-définition, alignée sur le coin de l'image : rien ne se décale quand on y revient."""

    def __init__(self, image, a, largeur, hauteur):
        self.taille = largeur, hauteur
        # bords de l'image dans la fenêtre ; a est diagonale ou antidiagonale (quarts de tour)
        droit = a[0] != 0
        w, h = (image.largeur, image.hauteur) if droit else (image.hauteur, image.largeur)
        u = sorted((v - a[2 if droit else 5]) / a[0 if droit else 3] for v in (0, w))    # colonnes
        v = sorted((t - a[5 if droit else 2]) / a[4 if droit else 1] for t in (0, h))    # rangées
        self.dx, self.dy = dx, dy = round(u[0]) & 1, round(v[0]) & 1
        self.a = [2 * a[0], 2 * a[1], a[2] - a[0] * dx - a[1] * dy, 2 * a[3], 2 * a[4], a[5] - a[3] * dx - a[4] * dy]
        self.largeur, self.hauteur = (largeur + dx + 1) // 2, (hauteur + dy + 1) // 2
        self.boite = [math.ceil(u[0] - .5), math.ceil(v[0] - .5), math.ceil(u[1] - .5), math.ceil(v[1] - .5)]
        # cases dont le centre, en 2 i + 1 - décalage, tombe dans l'image
        debuts = [max(math.floor((c[0] + d - 1 + 1e-6) / 2) + 1, 0) for c, d in ((u, dx), (v, dy))]
        fins = [min(math.ceil((c[1] + d - 1 - 1e-6) / 2), n)
                for c, d, n in ((u, dx, self.largeur), (v, dy, self.hauteur))]
        self.cases = [*debuts, *fins]

    @property
    def vide(self):
        return self.cases[2] <= self.cases[0] or self.cases[3] <= self.cases[1]

    def agrandir(self, petit, fond):
        return noyau.doubler(petit, *self.taille, self.dx, self.dy, self.boite, self.cases, fond)


def rendre(image, ecran, a, largeur, hauteur, fond, reglages=NEUTRE, marques=None, filtres=AUCUN, vite=False, cran=0):
    """Tableau (hauteur, largeur) en 0xffRRGGBB. a : écran vers pixels de l'image ; fond : code de gris.

    marques : peindre les zones écrêtées, si l'image les a. vite : l'image bouge, voir Charge.source. cran : ce que
    la machine demande d'alléger en plus pendant un mouvement (voir interface/finesse.py).
    """
    demi = _Demi(image, a, largeur, hauteur) if a_demi(image, vite, cran, filtres, a) else None
    if demi and not demi.vide:
        petit = _rendre(image, ecran, demi.a, demi.largeur, demi.hauteur, fond, reglages, marques,
                        replace(filtres, echelle=2), vite, 2)
        gris = np.array([[0xff000000 | fond * 0x010101]], np.uint32)
        ecran.corriger(gris)    # le fond du tour de l'image, tel que le rendu le donne
        return demi.agrandir(petit, int(gris[0, 0]))
    return _rendre(image, ecran, a, largeur, hauteur, fond, reglages, marques, filtres, vite, min(cran, 1))


def _rendre(image, ecran, a, largeur, hauteur, fond, reglages, marques, filtres, vite, cran):
    flottant = filtres.a_calculer(reglages.gris or filtres.canal is not None)
    marquer = marques is not None and marques is not False
    tampon, s, ax, etendue = _codes(image, ecran, a, largeur, hauteur, fond, reglages, filtres, marquer, flottant,
                                    quantifie=True, vite=vite, cran=cran)
    if flottant:
        if filtres.rayon:    # les marques se placent dans la fenêtre, sans sa marge
            r = filtres.rayon
            ax[2] += (ax[0] + ax[1]) * r
            ax[5] += (ax[3] + ax[4]) * r
    ecran.corriger(tampon)
    if s.marques is not None:
        if s.bloc:
            ax = [v / s.bloc for v in a]
            etendue = (min(image.largeur / s.bloc, s.marques.shape[1]), min(image.hauteur / s.bloc, s.marques.shape[0]))
        elif s.niveau:    # marques d'une zone : repère ramené à son coin
            ax[2], ax[5] = ax[2] - s.x0, ax[5] - s.y0
            etendue = (min(etendue[0] - s.x0, s.marques.shape[1]), min(etendue[1] - s.y0, s.marques.shape[0]))
        noyau.marquer(s.marques, ax, etendue, tampon, (OMBRES, LUMIERES))
    return tampon


def differer(cotes, ecran, largeur, hauteur, fond, facteur, vite=False, cran=0):
    """Différence amplifiée de deux images. cotes : (image, a, reglages, filtres) de chacune.

    Ce sont les codes d'écran qui sont comparés ; la correction d'un profil d'écran à tables ne s'y applique pas."""
    demi = None
    if all(a_demi(image, vite, cran, filtres, a) for image, a, _, filtres in cotes):
        # une seule fenêtre à agrandir : les deux images doivent y avoir les mêmes bords (tailles et places)
        d, e = (_Demi(image, a, largeur, hauteur) for image, a, _, _ in cotes)
        if (d.dx, d.dy, d.boite, d.cases) == (e.dx, e.dy, e.boite, e.cases):
            demi = d
    if demi and not demi.vide:
        cotes = [(image, _Demi(image, a, largeur, hauteur).a, reglages, replace(filtres, echelle=2))
                 for image, a, reglages, filtres in cotes]
        largeur, hauteur, cran = demi.largeur, demi.hauteur, 2
    else:
        demi, cran = None, min(cran, 1)
    a, b = (_codes(image, ecran, affine, largeur, hauteur, fond, reglages, filtres, flottant=True, role=role,
                   vite=vite, cran=cran)[0]
            for role, (image, affine, reglages, filtres) in enumerate(cotes))
    gris = 0xff000000 | fond * 0x010101
    difference = noyau.quantifier(a, gris, b, facteur)
    return demi.agrandir(difference, gris) if demi else difference
