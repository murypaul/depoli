"""Menus : clic droit sur l'image, choix de l'image à comparer, bouton « ? »."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QMenu

from depoli import textes
from depoli.interface import bureau
from depoli.lecture.dossier import nom


class Menu(QMenu):
    """Touche, ou nom de fichier, affiché à droite en plus léger."""

    def elargir(self):
        """Libellé et valeur de droite tiennent sur une ligne."""
        m = self.fontMetrics()
        self.setMinimumWidth(max((m.horizontalAdvance(a.text()) + m.horizontalAdvance(a.data()) + 80
                                  for a in self.actions() if a.data()), default=0))

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(QColor('#9a9a9a'))
        for a in self.actions():
            if a.data():
                p.setPen(QColor('#9a9a9a' if a.isEnabled() else '#5c5c5c'))
                p.drawText(self.actionGeometry(a).adjusted(0, 0, -14, 0), Qt.AlignRight | Qt.AlignVCenter, a.data())


def menu_image(fenetre, pos):
    """Menu du clic droit ; `pos` : point visé dans la vue."""
    vue, chemin = fenetre.vue, fenetre.navigation.courant
    ou = vue.mapToGlobal(pos.toPoint() if isinstance(pos, QPointF) else pos)
    avec_image = vue.image is not None
    entrees = (
        (textes.MENU_UN, '1', lambda: vue.un_pour_un(pos), avec_image),
        (textes.MENU_ENTIERE, 'Ctrl+0', vue.tout, avec_image),
        None,
        (textes.CHANGER_IMAGE if vue.mode else textes.COMPARER_AVEC, 'C', lambda: fenetre.ouvrir_choix(ou), True),
        None,
        *([(textes.ROGNER, 'X', fenetre.basculer_rognage, True)] if vue.rognage.possible() else []),
        (textes.COPIER_VUE, 'Ctrl+C', fenetre.copier_vue, avec_image),
        (textes.COPIE_MENU, '', fenetre.copies.ouvrir, fenetre.copies.possible()),
        *([(textes.ACCELERER_MENU, '', fenetre.acceleration.ouvrir, fenetre.acceleration.ajoutable(chemin))]
          if fenetre.acceleration.proposee() else []),
        *([(textes.ACCELERER_DOSSIER_MENU, '', fenetre.acceleration.choisir, not fenetre.copies.ecriture.occupe())]
          if fenetre.acceleration.dossier_propose() else []),
        None,
        (textes.OUVRIR_AVEC, '', lambda: fenetre.ouvrir_avec(chemin, ou), True),
        (textes.COPIER, '', lambda: QApplication.clipboard().setText(chemin), True),
        (textes.DOSSIER, '', lambda: fenetre.ouvrir_dossier(chemin), True),
    )
    menu = Menu(fenetre)
    for entree in entrees:
        if entree is None:
            menu.addSeparator()
            continue
        libelle, touche, action, actif = entree
        a = menu.addAction(libelle)
        a.setData(touche)
        a.triggered.connect(lambda _=False, f=action: f())
        a.setEnabled(actif)
    return menu


def menu_applications(fenetre, chemin):
    """« Ouvrir avec… » : l'original est transmis à l'application choisie."""
    menu = Menu(fenetre)
    for app in bureau.applications_pour(chemin):
        a = menu.addAction(bureau.icone_application(app.icone), app.nom.replace('&', '&&'))
        a.triggered.connect(lambda _=False, x=app: fenetre.lancer_application(x, chemin))
    if not menu.actions():
        menu.addAction(textes.AUCUNE_APPLICATION).setEnabled(False)
    return menu


def menu_aide(fenetre):
    """Menu du bouton « ? »."""
    menu = Menu(fenetre)
    for libelle, touche, action in ((textes.RACCOURCIS, 'F1', fenetre.aide_raccourcis),
                                    (textes.MAJ_MENU, '', fenetre.rechercher_mise_a_jour),
                                    (textes.APROPOS, '', fenetre.a_propos)):
        a = menu.addAction(libelle)
        a.setData(touche)
        a.triggered.connect(lambda _=False, f=action: f())
    menu.elargir()
    return menu


def menu_choix(fenetre):
    """Image à comparer : la voisine dans le dossier du côté actif, ou un fichier."""
    menu = Menu(fenetre)
    vue, navigation = fenetre.vue, fenetre.navigation
    a = vue.actif
    for libelle, pas in ((textes.SUIVANTE, 1), (textes.PRECEDENTE, -1)):
        chemin = navigation.voisine(a, pas)
        if chemin:
            action = menu.addAction(libelle)
            action.setData(menu.fontMetrics().elidedText(nom(chemin), Qt.ElideMiddle, 260))
            action.triggered.connect(lambda _=False, c=chemin: fenetre.comparer(c))
    # la même image sous d'autres réglages : celle de l'autre côté, ou celle qui est affichée
    meme = 1 - a if vue.mode else 0
    if vue.images[meme] is not None:
        menu.addAction(textes.MEME_IMAGE).triggered.connect(
            lambda _=False, c=navigation.chemins[meme]: fenetre.comparer(c))
    if menu.actions():
        menu.addSeparator()
    menu.addAction(textes.CHOISIR_FICHIER).triggered.connect(lambda _=False: fenetre.choisir_a_comparer())
    menu.elargir()
    return menu
