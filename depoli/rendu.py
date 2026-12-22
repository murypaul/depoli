"""Calcul d'une fenêtre d'écran : niveau de pyramide, profil de l'écran, noyau. Sert à tout affichage."""
from dataclasses import dataclass

import numpy as np
from PIL import Image

from depoli import couleur, lecture, noyau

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


def niveau(image, a):
    """Niveau de pyramide lu pour une image entière, et son échelle."""
    n = min(lecture.niveau_utile(a), len(image.niveaux) - 1)
    return n, 1 << n


def rendre(image, ecran, a, largeur, hauteur, fond, reglages=NEUTRE, marques=None, fils=noyau.FILS):
    """Tableau (hauteur, largeur) en 0xffRRGGBB. a : écran vers pixels de l'image ; fond : code de gris.

    marques : peindre les zones écrêtées, si l'image les a.
    """
    s = image.source(a, largeur, hauteur, marques is not None and marques is not False)
    tampon = np.empty((hauteur, largeur), np.uint32)
    matrice, ol, neg, olc, kl = couleur.matrice_ecran(image.matrice, ecran.profil), ecran.table, None, None, None
    if reglages != NEUTRE:
        # exposition et gris sont linéaires : ils se composent dans la matrice, après le négatif
        matrice = matrice * np.float32(2.0 ** reglages.exposition)
        if reglages.gris:
            matrice = np.outer(matrice.sum(axis=1), couleur.luminance(image.matrice))
        ol, olc, kl = ecran.tables(reglages.contraste, s.px.shape[2] in (2, 4))
        neg = couleur.TABLE_NEGATIF if reglages.negatif else None
    ax = [a[0] / s.ex, a[1] / s.ex, a[2] / s.ex, a[3] / s.ey, a[4] / s.ey, a[5] / s.ey]
    w, h = s.niveau or (s.px.shape[1], s.px.shape[0])
    etendue = min(image.largeur / s.ex, w), min(image.hauteur / s.ey, h)
    noyau.rendu(s.px, s.il, s.premul, ax, etendue, tampon, matrice, ol,
                0xff000000 | fond * 0x010101, ecran.lineaire(fond), neg, olc, kl, fils, (s.x0, s.y0))
    ecran.corriger(tampon)
    if s.marques is not None:
        if s.niveau:    # marques d'une zone : repère ramené à son coin
            ax[2], ax[5] = ax[2] - s.x0, ax[5] - s.y0
            etendue = (min(etendue[0] - s.x0, s.marques.shape[1]), min(etendue[1] - s.y0, s.marques.shape[0]))
        noyau.marquer(s.marques, ax, etendue, tampon, (OMBRES, LUMIERES), fils)
    return tampon
