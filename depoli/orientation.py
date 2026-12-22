"""Orientations : balise EXIF d'un fichier et pose d'affichage. Seul endroit où un tableau est réorienté."""
import numpy as np

# pose d'affichage (p, q, r, s) : écran = [[p, q], [r, s]] appliquée à l'image
DROIT = (1, 0, 0, 1)
DROITE, GAUCHE, MIROIR_H, MIROIR_V = (0, -1, 1, 0), (0, 1, -1, 0), (-1, 0, 0, 1), (1, 0, 0, -1)


def valide(orientation):
    """Orientation EXIF de 1 à 8 ; toute autre valeur vaut 1."""
    return orientation if orientation in range(1, 9) else 1


def couchee(orientation):
    """Vrai si l'orientation EXIF échange largeur et hauteur."""
    return orientation in (5, 6, 7, 8)


def orienter(a, orientation):
    """Tableau (h, w, ...) du repère du fichier vers le repère affiché."""
    if orientation == 1:
        return a
    if couchee(orientation):
        a = a.swapaxes(0, 1)
    if orientation in (2, 3, 6, 7):
        a = a[:, ::-1]
    if orientation in (3, 4, 7, 8):
        a = a[::-1]
    return np.ascontiguousarray(a)


def vers_fichier(orientation, x, y, L, H):
    """Repère affiché (image de L x H) vers repère du fichier, avant orientation."""
    return {1: (x, y), 2: (L - 1 - x, y), 3: (L - 1 - x, H - 1 - y), 4: (x, H - 1 - y),
            5: (y, x), 6: (y, L - 1 - x), 7: (H - 1 - y, L - 1 - x), 8: (H - 1 - y, x)}[orientation]


def appliquer(m, x, y):
    return m[0] * x + m[1] * y, m[2] * x + m[3] * y


def composer(t, m):
    """Produit t x m."""
    return (t[0] * m[0] + t[1] * m[2], t[0] * m[1] + t[1] * m[3],
            t[2] * m[0] + t[3] * m[2], t[2] * m[1] + t[3] * m[3])


def transposee(pose):
    """L'inverse d'une pose."""
    p, q, r, s = pose
    return p, r, q, s


def poser(a, pose):
    """Pose d'affichage appliquée à un tableau (h, w, c), sans rééchantillonnage."""
    p, q, r, s = pose
    if p:
        return a[::s, ::p]
    return a.swapaxes(0, 1)[::r, ::q]
