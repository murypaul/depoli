"""Contrôle de mémoire : rien n'est alloué sans que la place soit vérifiée."""
from depoli import systeme, textes
from depoli.lecture.erreurs import Illisible

RESERVE = 512 << 20       # mémoire laissée au reste du système
BUDGET_MAXI = 8 << 30
RESERVE_ALLEGEES_MAXI = 1 << 30
FAIBLE = 2 << 30          # mémoire libre sous laquelle rien n'est préchargé tant que la taille est inconnue


def a_l_aise(image=None):
    """Vrai si la mémoire libre permet de garder d'autres images que celle affichée, de `image` octets ; None :
    taille pas encore connue."""
    disponible = systeme.memoire_disponible() - RESERVE
    return disponible >= (FAIBLE if image is None else max(4 * image, RESERVE))


def budget_defaut():
    """Octets d'images gardées en mémoire : le quart de la mémoire, BUDGET_MAXI au plus."""
    return min(systeme.memoire_totale() // 4, BUDGET_MAXI)


def reserve_allegees():
    """Octets d'images allégées du dossier : le seizième de la mémoire, 1 Gio au plus (E15.5)."""
    return min(systeme.memoire_totale() // 16, RESERVE_ALLEGEES_MAXI)


def besoin(largeur, hauteur, canaux, octets_valeur):
    """Octets d'une image entière : valeurs et niveaux réduits (16 bits, un tiers de plus de pixels)."""
    return largeur * hauteur * canaux * (3 * octets_valeur + 2) // 3


def exiger(octets, annule=None):
    """Lève Illisible, avant toute allocation, si `octets` ne tiennent pas dans la mémoire libre."""
    disponible = systeme.memoire_disponible() - RESERVE
    if octets > disponible and getattr(annule, 'liberer', None):
        annule.liberer()    # les images préchargées passent après l'image demandée
        disponible = systeme.memoire_disponible() - RESERVE
    if octets > disponible:
        def go(n):
            return textes.decimal(max(n, 0) / 1e9)
        raise Illisible(textes.TROP_GRAND.format(go(octets), go(disponible)))
