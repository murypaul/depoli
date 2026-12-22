"""Calcul d'une fenêtre d'écran : niveau de pyramide, profil de l'écran, noyau. Sert à tout affichage."""
import math

import numpy as np
from PIL import Image

from depoli import couleur, noyau


class Ecran:
    """Ce qui dépend du profil de l'écran."""

    def __init__(self, octets=None):
        self.sans_profil = self.approchee = False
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
        if profil.exact:
            self.profil = profil
        else:    # calcul en sRGB, puis lcms
            self._lcms = couleur.transformation_lcms(couleur.SRGB, profil, 'RGB')
            self.approchee = True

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
    """Niveau de pyramide à lire pour l'application écran vers image `a`, et son échelle."""
    pas = math.hypot(a[0], a[3])    # pixels de l'image par pixel d'écran
    n = int(math.log2(pas) + 1e-9) if pas >= 2 - 1e-9 else 0
    n = min(n, len(image.niveaux) - 1)
    return n, 1 << n


def rendre(image, ecran, a, largeur, hauteur, fond, fils=noyau.FILS):
    """Tableau (hauteur, largeur) en 0xffRRGGBB. a : écran vers pixels de l'image ; fond : code de gris."""
    n, echelle = niveau(image, a)
    il, premul = (image.il, image.premul) if n == 0 else (couleur.TABLE_NIVEAUX, True)
    tampon = np.empty((hauteur, largeur), np.uint32)
    noyau.rendu(image.niveaux[n], il, premul, [v / echelle for v in a],
                (image.largeur / echelle, image.hauteur / echelle), tampon,
                couleur.matrice_ecran(image.matrice, ecran.profil), ecran.table,
                0xff000000 | fond * 0x010101, ecran.lineaire(fond), fils)
    ecran.corriger(tampon)
    return tampon
