"""Outils d'analyse qui changent les couleurs ou les tons : couleurs décorrélées, contraste local, canal isolé.

Ils n'agissent qu'à l'écran. Le canal isolé est pris dans les valeurs du fichier, par la matrice de rendu. Les deux
autres traitent les codes d'écran en virgule flottante (h, w, 4 : R, V, B et 1 dans l'image, 0 sur le fond),
calculés pour la seule fenêtre."""
from dataclasses import dataclass

import numpy as np

from depoli import noyau

RAYON = 32              # contraste local : voisinage de 65 x 65 pixels d'écran
ECART_GRIS = 2 / 255    # écart entre canaux sous lequel une image est grise
ECART_VOULU = .2        # couleurs décorrélées : écart type donné à chaque composante principale
PLANCHER = (1 / 255) ** 2    # variance minimale : borne le gain


class Mesure:
    """Statistiques des couleurs décorrélées, mesurées sur une fenêtre puis figées."""

    def __init__(self):
        self.matrice = None    # (3, 4) : codes vers codes ; None tant que rien n'est mesuré, ou image grise
        self.grise = False
        self.figee = False

    def sans_couleur(self):
        """Fichier à un seul canal : rien à décorréler, sans rien mesurer."""
        self.grise = self.figee = True

    def mesurer(self, codes, provisoire=False):
        """codes : la fenêtre affichée ; provisoire : des zones du fichier manquent encore."""
        if self.figee:
            return
        v = codes[codes[:, :, 3] > 0][:, :3].astype(np.float64)
        if len(v) < 2:
            return
        self.grise = bool(np.abs(v - v[:, 1:2]).max() < ECART_GRIS)
        self.matrice = None
        if not self.grise:
            moyenne = v.mean(0)
            variances, axes = np.linalg.eigh(np.cov(v, rowvar=False))
            t = axes @ np.diag(ECART_VOULU / np.sqrt(np.maximum(variances, PLANCHER))) @ axes.T
            self.matrice = np.ascontiguousarray(np.column_stack([t, moyenne - t @ moyenne]), np.float32)
        self.figee = not provisoire


@dataclass(frozen=True)
class Filtres:
    couleurs: Mesure = None    # couleurs décorrélées demandées
    local: int = 0             # contraste local, dosage de 0 à 100
    canal: int = None          # 0, 1 ou 2 : ce canal seul, en gris
    echelle: int = 1           # pixels d'écran par pixel calculé, pendant un mouvement

    @property
    def a_mesurer(self):
        """Vrai tant que les statistiques ne sont pas figées : elles ne se mesurent que sur un rendu exact."""
        return self.couleurs is not None and not self.couleurs.figee

    def a_calculer(self, grise):
        """Vrai si les codes d'écran doivent passer par ces filtres ; grise : la source n'a pas de couleur."""
        c = self.couleurs
        return bool(self.local) or (c is not None and not grise and (not c.figee or c.matrice is not None))

    @property
    def rayon(self):
        """Marge à calculer autour de la fenêtre."""
        return RAYON // self.echelle if self.local else 0

    def appliquer(self, codes, grise, provisoire=False, fond=None):
        """codes : la fenêtre et sa marge `rayon`, qui servent de travail. Rend la fenêtre traitée : en
        0xffRRGGBB si `fond` est donné, sinon en codes."""
        r, matrice = self.rayon, None
        if self.couleurs is not None and not grise:
            self.couleurs.mesurer(codes[r:codes.shape[0] - r, r:codes.shape[1] - r], provisoire)
            matrice = self.couleurs.matrice
        if r:
            return noyau.contraste_local(codes, r, self.local / 100, matrice, fond)
        if matrice is not None:
            noyau.colorer(codes, matrice)
        return codes if fond is None else noyau.quantifier(codes, fond)


AUCUN = Filtres()
