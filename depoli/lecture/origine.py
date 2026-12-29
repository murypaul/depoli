"""Valeurs du fichier quand l'image affichée n'en est qu'une traduction : étalées, converties, palette."""
from dataclasses import dataclass, replace

import numpy as np

from depoli.orientation import orienter


def _telles(a):
    return a


@dataclass(frozen=True)
class Origine:
    valeurs: np.ndarray            # (h, w, canaux) du fichier, orientées ; None pour une image allégée
    profondeur: str                # « 32 bits flottants »
    mention: str                   # barre d'état : ce qui sépare l'écran du fichier
    profil: str = ''               # profil du fichier, pour « Infos » ; '' : aucun
    noms: tuple = ()               # noms des canaux, quand ce ne sont ni gris ni R V B
    copie: str = ''                # cause qui interdit la copie ; '' : elle écrit ces valeurs
    mesure: bool = True            # la pipette sait en tirer une moyenne
    converti: bool = False         # les canaux à l'écran ne sont pas ceux du fichier
    echelle: tuple = (0.0, 1.0)    # (noir, blanc) de l'affichage, en valeurs du fichier
    lire: object = _telles         # valeurs telles qu'en mémoire vers valeurs à dire
    icc: bytes = None              # profil à écrire dans la copie, quand le fichier n'en porte pas en ICC

    def orientee(self, orientation):
        return replace(self, valeurs=orienter(self.valeurs, orientation))

    def sans_valeurs(self):
        return replace(self, valeurs=None)

    @property
    def octets(self):
        return 0 if self.valeurs is None else self.valeurs.nbytes
