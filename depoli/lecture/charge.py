"""L'image décodée : ses valeurs, sa couleur, sa pyramide, et ce que le noyau en lit."""
import math
from dataclasses import dataclass, field, replace
from typing import NamedTuple

import numpy as np
from PIL import Image

from depoli import couleur, noyau, textes
from depoli.lecture.erreurs import verifier
from depoli.orientation import couchee, orienter, valide, vers_fichier

PLUS_PETIT_NIVEAU = 512    # plus grand côté du dernier niveau de la pyramide


class Source(NamedTuple):
    """Pixels à donner au noyau : pixel (x, y) de `px` = pixel (x0 + x, y0 + y) du niveau réduit ex, ey fois."""
    px: np.ndarray
    il: np.ndarray
    premul: bool
    ex: int = 1
    ey: int = 1
    x0: int = 0
    y0: int = 0
    marques: np.ndarray = None
    niveau: tuple = None    # (largeur, hauteur) du niveau entier, quand px n'en est qu'une zone
    bloc: int = 0           # marques de l'image entière réduite `bloc` fois, quand elles ne suivent pas px


def niveau_utile(a):
    """Rang de la moitié successive à lire pour l'application écran vers image `a`."""
    pas = math.hypot(a[0], a[3])    # pixels de l'image par pixel d'écran
    return int(math.log2(pas) + 1e-9) if pas >= 2 - 1e-9 else 0


def zoom_entier(w, h, largeur, hauteur, marge):
    """Zoom de l'image entière (w x h) dans une vue : jamais agrandie, sinon ajustée avec sa marge."""
    if w <= largeur and h <= hauteur:
        return 1.0
    return max(min((largeur - marge) / w, (hauteur - marge) / h), 1 / max(w, h))


class Cible(NamedTuple):
    """Le plus grand affichage de l'image entière : la vue sur tout l'écran, en pixels physiques."""
    largeur: int
    hauteur: int
    marge: float
    couchee: bool = False    # quart de tour en cours

    def niveau(self, w, h):
        """Niveau de pyramide que lit l'image entière (w x h du fichier debout) dans cet affichage."""
        if self.couchee:
            w, h = h, w
        return niveau_utile((1 / zoom_entier(w, h, self.largeur, self.hauteur, self.marge), 0, 0, 0))


def allege(a, vite, lourd):
    """Niveaux à descendre en plus : un pendant un mouvement, pour un calcul lourd sur une image réduite."""
    return int(vite and lourd and math.hypot(a[0], a[3]) > 1.0001)


@dataclass(eq=False)
class Charge:
    """Image décodée, prête à être rendue."""
    vectoriel = False    # un SVG, sans valeurs : vectoriel.py

    chemin: str
    valeurs: np.ndarray             # valeurs du fichier, orientées, (h, w, canaux)
    orientation: int = 1
    pages: int = 1
    profil: couleur.Profil = couleur.SRGB
    sans_profil: bool = False
    approchee: bool = False
    approche = False                # vrai quand la dernière source est plus grossière que demandé (mouvement)
    premul: bool = False
    signature: tuple = ()           # (date, taille) du fichier lu
    affichage: np.ndarray = None    # valeurs, sauf conversion lcms
    il: np.ndarray = None
    matrice: np.ndarray = None      # RVB linéaire vers XYZ D50
    niveaux: list = field(default_factory=list)
    format: str = ''
    compression: str = ''
    resolution: tuple = None        # (x, y) en points par pouce, repère affiché ; None si non lue
    marques: list = None            # niveaux des zones écrêtées, calculés à la demande
    histogramme: np.ndarray = None  # (1 ou 3, 256), valeurs du fichier, calculé à la demande
    taille: tuple = None            # (largeur, hauteur) affichées, si `valeurs` n'est pas l'image entière
    apercu: tuple = None            # (ex, ey) : `valeurs` est réduite ex, ey fois, en attendant l'image ; sans
    #                                 niveaux, un pixel sur ex, ey ; avec, l'image allégée (voir `alleger`)
    apercu_appareil: str = ''       # format d'un brut : `valeurs` est son aperçu JPEG
    brut: tuple = None              # (largeur, hauteur) du brut, si elles diffèrent de celles de l'aperçu
    mention: str = ''               # barre d'état : ce que l'image montrée n'est pas
    profondeur: int = 0             # bits du fichier, s'ils n'emplissent pas ceux du tableau (10, 12)
    origine: object = None          # origine.Origine : `valeurs` n'est alors que ce qui s'affiche

    @property
    def largeur(self):
        return self.taille[0] if self.taille else self.valeurs.shape[1]

    @property
    def hauteur(self):
        return self.taille[1] if self.taille else self.valeurs.shape[0]

    @property
    def bits(self):
        """Profondeur du fichier."""
        return self.profondeur or self.bits_tableau

    def dire_profondeur(self):
        """« 16 bits », ou celle du fichier quand l'écran n'en montre qu'une traduction."""
        if self.origine:
            return self.origine.profondeur
        return textes.BIT if self.bits == 1 else textes.BITS.format(self.bits)

    @property
    def bits_tableau(self):
        """Bits des valeurs en mémoire, et d'une copie."""
        return self.valeurs.dtype.itemsize * 8

    @property
    def octets(self):
        n = self.valeurs.nbytes + sum(a.nbytes for a in self.niveaux[1:]) + sum(a.nbytes for a in self.marques or ())
        n += self.origine.octets if self.origine else 0
        return n + (self.affichage.nbytes if self.affichage is not self.valeurs else 0)

    @property
    def base(self):
        """Rang, dans la pyramide de l'image entière, du premier des `niveaux`."""
        return self.apercu[0].bit_length() - 1 if self.apercu and self.niveaux else 0

    def coordonnees_fichier(self, x, y):
        """Repère affiché vers repère du fichier (avant orientation)."""
        return vers_fichier(self.orientation, x, y, self.largeur, self.hauteur)

    def valeur(self, i, j):
        """Valeurs lues dans le fichier au pixel affiché (i, j) ; None tant qu'il n'est pas lu."""
        if self.apercu:
            return None
        if self.origine:
            return self.origine.lire(self.origine.valeurs[j, i]).tolist()
        decalage = self.bits_tableau - self.bits
        return [int(v) >> decalage for v in self.valeurs[j, i]]

    def zone(self, x0, y0, x1, y1):
        """Valeurs (h, w, canaux) de la zone affichée, telles qu'en mémoire ; None tant qu'elles ne sont pas lues."""
        if self.apercu:
            return None
        if self.origine:
            return self.origine.lire(self.origine.valeurs[y0:y1, x0:x1])
        return self.valeurs[y0:y1, x0:x1]

    def source(self, a, largeur, hauteur, marquer=False, vite=False, lourd=False):
        """Ce que le noyau lit pour une fenêtre de largeur x hauteur ; a : écran vers pixels de l'image.

        vite : l'image bouge, une approximation est admise ; `approche` dit alors si c'en est une.
        lourd : un niveau de plus convient (outils d'analyse, différence, machine lente).
        """
        if self.apercu and not self.niveaux:
            return Source(self.affichage, self.il, self.premul, *self.apercu)
        base = self.base    # une image allégée n'a rien de plus fin
        sommet = base + len(self.niveaux) - 1
        juste = max(min(niveau_utile(a), sommet), base)
        n = max(min(niveau_utile(a) + allege(a, vite, lourd), sommet), base)
        self.approche = n > juste
        il, premul = (self.il, self.premul) if n == 0 else (couleur.TABLE_NIVEAUX, True)
        return Source(self.niveaux[n - base], il, premul, 1 << n, 1 << n,
                      marques=self.marques[n] if marquer and self.marques else None)


def alleger(image, n):
    """L'image sans ses niveaux plus fins que `n` : de quoi montrer l'image entière, avec les caractéristiques du
    fichier et aucune de ses valeurs. Un nouvel objet : `image` n'est pas touchée. Rien à retirer : `image`."""
    n = min(n, image.base + len(image.niveaux) - 1)
    if n <= image.base:
        return image
    niveaux = image.niveaux[n - image.base:]
    return replace(image, valeurs=niveaux[0], affichage=niveaux[0], niveaux=niveaux, il=couleur.TABLE_NIVEAUX,
                   premul=True, apercu=(1 << n, 1 << n), taille=(image.largeur, image.hauteur),
                   profondeur=image.bits, marques=None, histogramme=None,
                   origine=image.origine and image.origine.sans_valeurs())


def reduire(image):
    """L'aperçu sans niveaux, deux fois plus petit."""
    pixels = noyau.moitie(image.affichage, image.il, image.premul)
    return replace(image, valeurs=pixels, affichage=pixels, il=couleur.TABLE_NIVEAUX, premul=True,
                   apercu=(2 * image.apercu[0], 2 * image.apercu[1]), profondeur=image.bits)


def ajuster(image, n, octets_maxi):
    """Aperçu sans niveaux ramené près du niveau `n` de l'écran, puis sous `octets_maxi` ; None s'il n'y tient
    pas."""
    while max(image.apercu) * 2 <= 1 << n:
        image = reduire(image)
    while image.octets > octets_maxi and max(image.valeurs.shape[:2]) > PLUS_PETIT_NIVEAU:
        image = reduire(image)
    return image if image.octets <= octets_maxi else None


def preparer_couleur(image, octets, inverse):
    """Profil, tables d'entrée et tableau à afficher."""
    gris = image.valeurs.shape[2] <= 2
    profil = couleur.SRGB
    if isinstance(octets, couleur.Profil):
        profil = octets
    elif not octets:
        image.sans_profil = True
    else:
        try:
            profil = couleur.lire_profil(bytes(octets))
            if profil.espace != ('GRAY' if gris else 'RGB '):
                raise couleur.ProfilIllisible('espace')
        except couleur.ProfilIllisible:
            profil, image.approchee = couleur.SRGB, True
    image.profil = profil
    image.affichage = image.valeurs if profil.exact else convertir(image.valeurs, profil)
    if not profil.exact:
        image.approchee = True
    rendu = profil if profil.exact else couleur.SRGB
    image.matrice = rendu.matrice
    image.il = couleur.table_fichier(rendu.courbes, image.affichage.dtype.itemsize * 8, inverse)


def convertir(a, profil):
    """Profil à tables : lcms vers sRGB, sur 8 bits (approché)."""
    from PIL import ImageCms

    if not a.size:
        return a.astype(np.uint8)
    if a.dtype == np.uint16:
        a = ((a.astype(np.uint32) + 128) // 257).astype(np.uint8)
    nc = a.shape[2]
    mode = 'L' if nc <= 2 else 'RGB'
    plat = a[:, :, 0] if nc <= 2 else a[:, :, :3]
    try:
        t = couleur.transformation_lcms(profil, couleur.SRGB, mode)
        rvb = np.array(ImageCms.applyTransform(Image.fromarray(np.ascontiguousarray(plat), mode), t))
    except (ImageCms.PyCMSError, OSError, ValueError):
        rvb = np.repeat(a[:, :, :1], 3, 2) if nc <= 2 else a[:, :, :3]
    if nc in (2, 4):
        rvb = np.dstack([rvb, a[:, :, -1]])
    return np.ascontiguousarray(rvb)


def _pyramide(image, annule):
    niveaux = [image.affichage]
    il, premul = image.il, image.premul
    while max(niveaux[-1].shape[:2]) > PLUS_PETIT_NIVEAU:
        verifier(annule)
        niveaux.append(noyau.moitie(niveaux[-1], il, premul))
        il, premul = couleur.TABLE_NIVEAUX, True
    image.niveaux = niveaux


def construire(chemin, valeurs, orientation, profil, pages, alpha, inverse, genre, signature, annule, origine=None):
    """Charge complète à partir des valeurs dans le repère du fichier."""
    verifier(annule)
    format_, compression, resolution, *suite = genre
    profondeur = next((x for x in suite if isinstance(x, int)), 0)
    mention = next((x for x in suite if isinstance(x, str)), '')
    orientation = valide(orientation)
    if resolution and couchee(orientation):
        resolution = resolution[::-1]
    image = Charge(chemin, orienter(valeurs, orientation), orientation, pages, premul=alpha == 1,
                   signature=signature, format=format_, compression=compression, resolution=resolution,
                   profondeur=profondeur, mention=mention,
                   origine=origine and origine.orientee(orientation))
    preparer_couleur(image, profil, inverse)
    _pyramide(image, annule)
    return image
