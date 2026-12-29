"""Cadre de rognage, sans Qt.

Un cadre (x, y, largeur, hauteur) compte en pixels entiers de l'image telle qu'elle est lue : valeurs du fichier,
orientation EXIF appliquée, avant la pose (rotation et retournement). C'est la seule forme gardée et écrite ;
`tourner` en donne la vue sous une pose, `detourner` en revient.

Une poignée dit les côtés tenus : des lettres parmi g, d, h, b (gauche, droite, haut, bas)."""
from typing import NamedTuple

from depoli.orientation import appliquer, transposee


class Cadre(NamedTuple):
    x: int
    y: int
    largeur: int
    hauteur: int


DEDANS = 'dedans'


def _borne(v, mini, maxi):
    return min(max(v, mini), maxi)


def tournees(pose, W, H):
    """Dimensions d'une image de W x H sous la pose."""
    return (W, H) if pose[0] else (H, W)


def tourner(cadre, pose, W, H):
    """Le cadre dans l'image de W x H vue sous la pose."""
    w, h = tournees(pose, W, H)
    coins = [appliquer(pose, 2 * X - W, 2 * Y - H)    # doublés : tout reste entier
             for X, Y in ((cadre.x, cadre.y), (cadre.x + cadre.largeur, cadre.y + cadre.hauteur))]
    (x0, x1), (y0, y1) = (sorted((c[i] + n) // 2 for c in coins) for i, n in ((0, w), (1, h)))
    return Cadre(x0, y0, x1 - x0, y1 - y0)


def detourner(cadre, pose, W, H):
    """L'inverse de `tourner` ; W x H reste l'image avant la pose."""
    return tourner(cadre, transposee(pose), *tournees(pose, W, H))


def valable(cadre, W, H):
    x, y, largeur, hauteur = cadre
    return x >= 0 and y >= 0 and largeur >= 1 and hauteur >= 1 and x + largeur <= W and y + hauteur <= H


def tracer(depart, arrivee, W, H):
    """Cadre qui contient les deux pixels visés, ramenés dans l'image."""
    (i0, i1), (j0, j1) = (sorted(_borne(p[i], 0, n - 1) for p in (depart, arrivee)) for i, n in ((0, W), (1, H)))
    return Cadre(i0, j0, i1 - i0 + 1, j1 - j0 + 1)


def deplacer(cadre, dx, dy, W, H):
    """Le cadre entier, sans changer de taille ni sortir de l'image."""
    return cadre._replace(x=_borne(cadre.x + dx, 0, W - cadre.largeur), y=_borne(cadre.y + dy, 0, H - cadre.hauteur))


def tirer(cadre, poignee, dx, dy, W, H):
    """Déplace les côtés tenus ; 1 pixel au moins reste entre deux côtés opposés."""
    x0, y0, x1, y1 = cadre.x, cadre.y, cadre.x + cadre.largeur, cadre.y + cadre.hauteur
    if 'g' in poignee:
        x0 = _borne(x0 + dx, 0, x1 - 1)
    if 'd' in poignee:
        x1 = _borne(x1 + dx, x0 + 1, W)
    if 'h' in poignee:
        y0 = _borne(y0 + dy, 0, y1 - 1)
    if 'b' in poignee:
        y1 = _borne(y1 + dy, y0 + 1, H)
    return Cadre(x0, y0, x1 - x0, y1 - y0)


def saisir(cadre, champ, v, W, H):
    """Une valeur écrite. La place cède la taille ; la taille, au besoin, recule la place."""
    x, y, largeur, hauteur = cadre
    if champ == 'x':
        x = _borne(v, 0, W - 1)
        largeur = min(largeur, W - x)
    elif champ == 'y':
        y = _borne(v, 0, H - 1)
        hauteur = min(hauteur, H - y)
    elif champ == 'largeur':
        largeur = _borne(v, 1, W)
        x = min(x, W - largeur)
    else:
        hauteur = _borne(v, 1, H)
        y = min(y, H - hauteur)
    return Cadre(x, y, largeur, hauteur)


def viser(rectangle, point, marge):
    """Ce que vise `point` sur le rectangle (x0, y0, x1, y1) de l'écran : une poignée, DEDANS ou None.

    On saisit un côté à `marge` près au dehors, et au plus au quart du cadre au dedans : un petit cadre garde un
    intérieur."""
    x0, y0, x1, y1 = rectangle
    x, y = point
    if not (x0 - marge <= x <= x1 + marge and y0 - marge <= y <= y1 + marge):
        return None

    def cote(v, a, b, petit, grand):
        dedans = min(marge, (b - a) / 4)
        pres = [(abs(v - a), petit)] if v < a + dedans else []
        pres += [(abs(v - b), grand)] if v > b - dedans else []
        return min(pres)[1] if pres else ''

    return cote(y, y0, y1, 'h', 'b') + cote(x, x0, x1, 'g', 'd') or DEDANS
