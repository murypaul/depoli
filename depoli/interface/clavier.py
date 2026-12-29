"""Raccourcis clavier de la fenêtre. Aucune touche n'écrit ni ne supprime."""
from PySide6.QtCore import QPointF, Qt

from depoli.interface import bureau
from depoli.interface.vue import FACTEUR
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V

PAS = 0.15    # déplacement au clavier, en part de la fenêtre
# Maj + flèche : sens du déplacement de l'image
DEPLACEMENTS = {Qt.Key_Left: (1, 0), Qt.Key_Right: (-1, 0), Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}
# outils « Recaler » et « Rogner » : la flèche dit où va l'image, ou le cadre
RECALAGES = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}


def traiter(fenetre, e):
    """Traite une touche enfoncée ; rend vrai si elle est prise."""
    k, code, mods = e.key(), e.nativeScanCode(), e.modifiers()
    ctrl, maj = bool(mods & Qt.ControlModifier), bool(mods & Qt.ShiftModifier)
    vue, navigation = fenetre.vue, fenetre.navigation
    if mods & (Qt.AltModifier | Qt.MetaModifier):
        return False
    if fenetre.aide.isVisible():    # rien n'agit derrière la liste
        if k in (Qt.Key_Escape, Qt.Key_F1):
            fenetre.aide_raccourcis()
            return True
        return k not in (Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)
    # pavé sans verrouillage numérique : la touche reste Fin ou Inser
    position = code not in bureau.PAVE or k in (Qt.Key_0, Qt.Key_1)
    un = k == Qt.Key_1 or (code in bureau.CODES_UN and position)
    zero = k == Qt.Key_0 or (code in bureau.CODES_ZERO and position)
    if ctrl:
        if zero:
            vue.tout()
        elif un:
            vue.un_pour_un()
        elif k == Qt.Key_O:
            fenetre.choisir()
        elif k == Qt.Key_C:
            fenetre.copier_vue()
        else:
            return False
        return True
    if k == Qt.Key_F1:
        fenetre.aide_raccourcis()
        return True
    if k == Qt.Key_Escape:
        if vue.recalant:    # l'outil d'abord : le recalage reste
            vue.recaler(False)
        elif vue.rognage.en_cours:    # le cadre reste
            vue.rognage.activer(False)
        elif fenetre.en_plein_ecran():
            fenetre.plein_ecran()
        elif vue.mode:
            fenetre.fermer_comparaison()
        else:
            return False
        return True
    if navigation.courant is None:
        return False
    actions = {
        Qt.Key_Right: lambda: navigation.aller(1),
        Qt.Key_PageDown: lambda: navigation.aller(1),
        Qt.Key_Left: lambda: navigation.aller(-1),
        Qt.Key_PageUp: lambda: navigation.aller(-1),
        Qt.Key_Home: lambda: navigation.aller(index=0),
        Qt.Key_End: lambda: navigation.aller(index=-1),
        Qt.Key_Plus: lambda: vue.zoomer(FACTEUR),
        Qt.Key_Equal: lambda: vue.zoomer(FACTEUR),
        Qt.Key_Minus: lambda: vue.zoomer(1 / FACTEUR),
        Qt.Key_R: lambda: vue.tourner(GAUCHE if maj else DROITE),
        Qt.Key_H: lambda: vue.tourner(MIROIR_H),
        Qt.Key_V: lambda: vue.tourner(MIROIR_V),
        Qt.Key_N: fenetre.basculer_negatif,
        Qt.Key_M: fenetre.basculer_gris,
        Qt.Key_Backspace: vue.retablir,
        Qt.Key_G: fenetre.basculer_grille,
        Qt.Key_K: fenetre.basculer_garder,
        Qt.Key_C: fenetre.basculer_comparaison,
        Qt.Key_L: fenetre.basculer_lien if maj else lambda: e.isAutoRepeat() or vue.louper(True),
        Qt.Key_A: fenetre.basculer_analyse,
        Qt.Key_X: vue.basculer_images if vue.mode else lambda: e.isAutoRepeat() or fenetre.basculer_rognage(),
        Qt.Key_I: fenetre.basculer_infos,
        Qt.Key_B: fenetre.basculer_fond,
        Qt.Key_F: fenetre.plein_ecran,
        Qt.Key_F11: fenetre.plein_ecran,
    }
    cadre = vue.rognage.montre and vue.rognage.cadre is not None
    if cadre and k in RECALAGES:
        dx, dy = RECALAGES[k]
        n = 10 if maj else 1
        vue.rognage.fleche(n * dx, n * dy)
    elif vue.rognage.en_cours and vue.rognage.cadre is not None and k in (Qt.Key_Return, Qt.Key_Enter):
        fenetre.copies.ouvrir()
    elif vue.deplacable and k in RECALAGES:
        dx, dy = RECALAGES[k]
        n = 10 if maj else 1
        vue.decaler(n * dx, n * dy, entier=True)
    elif un:
        vue.basculer(vue.pointeur)
    elif zero:
        vue.tout()
    elif maj and k in DEPLACEMENTS:
        dx, dy = DEPLACEMENTS[k]
        largeur, hauteur = vue.taille()
        vue.deplacer(dx * largeur * PAS, dy * hauteur * PAS)
    elif k in actions:
        actions[k]()
    elif k == Qt.Key_Menu or (maj and k == Qt.Key_F10):
        centre = vue.rect().center()
        fenetre.ouvrir_menu(QPointF(centre), vue.mapToGlobal(centre))
    else:
        return False
    return True
