"""La fenêtre : assemble la vue, les barres et les panneaux, et porte les commandes."""
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, QSize, Qt
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFileDialog,
    QLineEdit,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from depoli import rendu, textes
from depoli.interface import bureau, clavier, menus
from depoli.interface.acceleration import Accelerer
from depoli.interface.accueil import Accueil, Depot
from depoli.interface.aide import Aide, APropos
from depoli.interface.analyse import mentions_analyse
from depoli.interface.barres import BarreEtat, BarreHaut, BarreOutils
from depoli.interface.comparaison import Rideau
from depoli.interface.enregistrement import Enregistrement
from depoli.interface.flottants import Flottants
from depoli.interface.infos import Infos
from depoli.interface.lumiere import Disque
from depoli.interface.navigation import Navigation
from depoli.interface.style import STYLE
from depoli.interface.vue import COTE, FOND_MOYEN, FOND_SOMBRE, Vue
from depoli.interface.widgets import Curseur, groupe
from depoli.lecture import fichier, zones
from depoli.lecture.dossier import nom

ICONES = Path(__file__).resolve().parent.parent / 'icones'
FLECHES = (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)


class Fenetre(QWidget):
    def __init__(self, profil_ecran=bureau.profil_ecran, budget=None, lire=fichier.charger):
        super().__init__()
        self.setObjectName('fenetre')
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setWindowTitle(textes.APPLICATION)
        self.setWindowIcon(_icone_application())
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self.dernier_menu = None
        self.maj = None    # fenêtre de mise à jour, créée à la demande
        self.apropos = None
        self._profil_ecran = profil_ecran
        self._ecrans = {}
        self._ecran_suivi = False
        self._avant_plein = Qt.WindowNoState
        self.preferences = QSettings('depoli', 'depoli')
        self.infos_ouvertes = False
        self._rendus = [], []

        self._construire(budget, lire)
        fond = FOND_SOMBRE if self.preferences.value('fond_sombre', False, bool) else FOND_MOYEN
        self.vue.fond = fond
        self.vue.quadriller(colonnes=self.preferences.value('grille_colonnes', self.vue.colonnes, int),
                            rangees=self.preferences.value('grille_rangees', self.vue.rangees, int))
        self.resize(self.preferences.value('taille', QSize(1280, 800), QSize))
        self._vide(True)
        QApplication.instance().installEventFilter(self)

    def _construire(self, budget, lire):
        self.vue = Vue()
        self.navigation = Navigation(self, self.vue, budget, lire)
        self.navigation.change.connect(self._nommer)
        self.navigation.liste_recue.connect(self._liste_recue)
        self.navigation.a_renseigner.connect(self._renseigner)
        self.navigation.comparaison_ouverte.connect(lambda: self._vide(False))
        self.navigation.analyse.fini.connect(self._analyse_faite, Qt.QueuedConnection)
        self.navigation.analyse.avance.connect(self._renseigner, Qt.QueuedConnection)
        self.vue.change.connect(self._zoom_change)
        self.vue.menu.connect(self.ouvrir_menu)
        self.vue.actif_change.connect(self._actif_change)
        self.vue.lecture_change.connect(self._renseigner, Qt.QueuedConnection)
        self.vue.mesure.connect(self._mesure_faite)

        self.haut = BarreHaut(self)
        self.flottants = Flottants(self, self.vue)
        self.copies = Enregistrement(self, self.vue, self.flottants.avis)
        self.copies.change.connect(self._etat_outils)
        self.copies.ecrit.connect(self.navigation.relister)
        self.copies.remplace.connect(self.navigation.remplace)
        self.acceleration = Accelerer(self, self.navigation, self.flottants.avis)
        self.copies.autre_ecriture = self.acceleration.occupe
        self.acceleration.change.connect(self._etat_outils)
        self.navigation.chargeur.gardes.connect(self.acceleration.reprendre, Qt.QueuedConnection)
        self.bas = BarreOutils(self, self.vue)
        self.etat = BarreEtat()
        self.vue.survol.connect(self.etat.survoler)

        self.accueil = Accueil(self.choisir, self.ouvrir_aide)
        self.infos = Infos()
        self.infos.ecretees.clicked.connect(self.ecreter)
        self.infos.calcul.clicked.connect(self.calculer)
        self.infos.copie.connect(self._copier_valeur)
        self.infos.hide()
        self.milieu = groupe(self.vue, self.infos, ecart=0)
        boite = QVBoxLayout(self)
        boite.setContentsMargins(0, 0, 0, 0)
        boite.setSpacing(0)
        for w in (self.haut, self.milieu, self.accueil, self.bas, self.etat):
            boite.addWidget(w, 1 if w in (self.milieu, self.accueil) else 0)
        self.depot = Depot(self)
        self.aide = Aide(self)

    def _vide(self, vide):
        plein = self.en_plein_ecran()
        for w in (self.haut, self.bas, self.etat):
            w.setVisible(not vide and not plein)
        self.accueil.setVisible(vide)
        self.milieu.setVisible(not vide)
        self.infos.setVisible(self.infos_ouvertes and not vide and not plein)
        self._etat_outils()

    # images
    def ouvrir(self, chemin):
        if self.vue.mode:
            self.navigation.quitter_comparaison()
            self._etat_outils()
        self._vide(False)
        self.navigation.ouvrir(chemin)
        self.setFocus()

    def comparer(self, chemin):
        """Hors comparaison, `chemin` arrive à droite ; en comparaison, il remplace le côté actif."""
        self.navigation.comparer(chemin)
        self._renseigner()
        self.setFocus()

    def comparer_deux(self, gauche, droite):
        mode = self.vue.mode or COTE
        self.ouvrir(gauche)
        self.comparer(droite)
        self.disposer(mode)

    def fermer_comparaison(self):
        """L'image du côté actif reste affichée."""
        self.navigation.quitter_comparaison()
        self._etat_outils()
        self._actif_change()
        self.setFocus()

    def basculer_comparaison(self):
        if self.vue.mode:
            self.fermer_comparaison()
            return
        self._etat_outils()    # le clic a coché le bouton
        coin = self.haut.b_comparer.mapToGlobal(self.haut.b_comparer.rect().bottomLeft())
        self.ouvrir_choix(coin)

    def disposer(self, mode):
        self.vue.disposer(mode)
        self._etat_outils()

    def coucher_rideau(self):
        self.vue.coucher(not self.vue.horizontal)
        self._etat_outils()

    def ouvrir_choix(self, ou):
        self._montrer_menu(menus.menu_choix(self), ou)

    def changer(self, k):
        """« Changer… » sous la vue `k`."""
        self.vue.activer(k)
        e = self.flottants.etiquettes[k]
        self.ouvrir_choix(e.mapToGlobal(e.rect().topLeft()))

    def choisir(self):
        chemin = self.demander_fichier()
        if chemin:
            self.ouvrir(chemin)

    def choisir_a_comparer(self):
        chemin = self.demander_fichier()
        if chemin:
            self.comparer(chemin)

    def demander_fichier(self):
        courant = self.navigation.courant
        d = QFileDialog(self, textes.TITRE_OUVRIR, os.path.dirname(courant) if courant else '', textes.FILTRE)
        d.setFileMode(QFileDialog.ExistingFile)
        d.setLabelText(QFileDialog.Accept, textes.OUVRIR)
        d.setLabelText(QFileDialog.Reject, textes.COPIE_ANNULER)
        return d.selectedFiles()[0] if d.exec() else ''

    def ouvrir_dossier(self, chemin):
        bureau.ouvrir_dossier(chemin)

    def ouvrir_avec(self, chemin, ou):
        self._montrer_menu(menus.menu_applications(self, chemin), ou)

    def lancer_application(self, application, chemin):
        if not os.path.isfile(chemin):
            self.flottants.avis.dire(textes.INTROUVABLE)
        elif not bureau.lancer(application, chemin):
            self.flottants.avis.dire(textes.APPLICATION_ECHEC.format(application.nom))

    def copier_vue(self):
        """La vue dans le presse-papiers : voir Vue.instantane."""
        image, cause = self.vue.instantane()
        if image is not None:
            QApplication.clipboard().setImage(image)
            cause = textes.VUE_COPIEE.format(image.width(), image.height())
        if cause:
            self._dire_bref(cause)

    def _copier_valeur(self, valeur):
        QApplication.clipboard().setText(valeur)
        self._dire_bref(textes.VALEUR_COPIEE)

    def _dire_bref(self, texte):
        avis = self.flottants.avis
        if not (avis.isVisible() and avis.annuler.isVisibleTo(avis)):    # pas sur une écriture en cours
            avis.dire(texte, bref=True)

    def annuler_ecriture(self):
        """Bouton de l'avis : la copie ou l'accélération en cours."""
        self.copies.ecriture.annuler()
        self.acceleration.annuler()

    # aides d'analyse
    def basculer_negatif(self):
        self.vue.regler(negatif=not self.vue.reglages.negatif)

    def basculer_gris(self):
        self.vue.regler(gris=not self.vue.reglages.gris)

    def basculer_grille(self):
        self.vue.quadriller(not self.vue.grille)

    def compter(self, attribut, pas):
        """Ajoute `pas` aux 'colonnes' ou aux 'rangees' de la grille, et le retient."""
        self.vue.quadriller(**{attribut: max(getattr(self.vue, attribut) + pas, 1)})
        self.preferences.setValue(f'grille_{attribut}', getattr(self.vue, attribut))

    def basculer_lien(self):
        if self.vue.mode:
            self.vue.lier(not self.vue.lie)

    def basculer_garder(self):
        self.navigation.garder = not self.navigation.garder
        self.navigation.viser()
        self._etat_outils()

    def basculer_analyse(self):
        self.flottants.analyse_ouverte = not self.flottants.analyse_ouverte
        if not self.flottants.analyse_ouverte:
            self.vue.recaler(False)    # sans son panneau, l'outil prendrait les flèches sans le dire
        self._etat_outils()

    def basculer_rognage(self):
        self.vue.rognage.activer(not self.vue.rognage.actif)
        self._etat_outils()    # le clic a coché le bouton

    def basculer_infos(self):
        self.infos_ouvertes = not self.infos_ouvertes
        self._vide(self.navigation.courant is None)
        self._renseigner()

    def ecreter(self):
        self.vue.ecreter(not self.vue.ecretage)
        if self.vue.ecretage:    # les demander vaut demande du calcul, pour un fichier qui l'attend
            self._demander_calcul(self.vue.vises())
        self._renseigner()

    def calculer(self):
        """Bouton du panneau Infos : lance le calcul sur tout le fichier, ou l'annule."""
        image = self.vue.image
        if image.demandee:
            self.navigation.analyse.annuler(image)
        else:
            self._demander_calcul((self.vue.actif,))
        self.vue.actualiser()
        self._renseigner()

    def _demander_calcul(self, cotes):
        for k in cotes:
            image = self.vue.images[k]
            if isinstance(image, zones.ImageZones) and not image.complet:
                image.demandee = True

    # mise à jour de l'affichage
    def _etat_outils(self):
        """Boutons, curseurs et éléments flottants d'après l'état de la vue."""
        v = self.vue
        self.bas.montrer(v, self.navigation.garder, self.flottants.analyse_ouverte)
        self.haut.b_infos.setChecked(self.infos_ouvertes)
        self.infos.ecretees.setChecked(v.ecretage)
        self.haut.montrer(v.mode, v.lie, v.horizontal)
        self.flottants.montrer(self.en_plein_ecran())
        self.etat.diriger(v)
        self.flottants.placer()

    def _placer_position(self):
        courant, images = self.navigation.courant, self.navigation.images
        self.haut.position.setText(f'{images.index(courant) + 1} / {len(images)}' if courant in images else '')

    def _nommer(self):
        """Nom, titre et position suivent le côté actif."""
        titre = nom(self.navigation.courant)
        self.haut.nom.dire(titre)
        self.setWindowTitle(f'{titre} - {textes.APPLICATION}')
        self._placer_position()
        self.flottants.placer()

    def _actif_change(self):
        self._nommer()
        self.navigation.demander()
        self._renseigner()

    def _liste_recue(self):
        self._placer_position()
        self.navigation.demander()
        self.flottants.placer()

    def _renseigner(self):
        self.navigation.abandonner()
        self.etat.renseigner(self.vue)
        self.navigation.analyser(self.infos_ouvertes)
        if self.infos_ouvertes:
            images = [self.vue.images[k] for k in self.vue.cotes()]
            prises = iter(self.navigation.prises.demander([i for i in images if i is not None]))
            self.infos.montrer(images, self.vue.actif, self.vue.ecran, [i and next(prises) for i in images])
        self.etat.ranger(self.vue, self.width())

    def _analyse_faite(self, image, reussie):
        if image not in self.vue.images:
            return
        if isinstance(image, zones.ImageZones):
            if image.erreur:
                self.navigation.zone_lue(image)
                return
        elif not reussie:
            self.etat.legende.dire(textes.MEMOIRE)
            return
        if self.vue.ecretees or isinstance(image, zones.ImageZones):
            self.vue.actualiser()
        self._renseigner()

    def _mesure_faite(self):
        self._etat_outils()
        self._renseigner()

    def _zoom_change(self):
        v = self.vue
        self.navigation.viser()    # quart de tour, écran ou taille de la vue
        self.bas.montrer_zoom(v)
        self._etat_outils()
        # les mentions disent les rendus RTI et les outils d'analyse
        rendus = [v.aides[k].rendu_rti for k in v.cotes_rti()], mentions_analyse(v)
        if rendus != self._rendus:
            self._rendus = rendus
            self._renseigner()

    # écran, fond, plein écran
    def actualiser_ecran(self):
        ecran = self.screen()
        nom_ecran = ecran.name() if ecran else ''
        if nom_ecran not in self._ecrans:
            trouve = self._profil_ecran(ecran)
            octets, source = trouve if isinstance(trouve, tuple) else (trouve, '')
            self._ecrans[nom_ecran] = rendu.Ecran(octets)
            self._ecrans[nom_ecran].source = source
        if self._ecrans[nom_ecran] is not self.vue.ecran:
            self.vue.changer_ecran(self._ecrans[nom_ecran])
        self._renseigner()

    def showEvent(self, e):
        super().showEvent(e)
        poignee = self.windowHandle()
        if poignee is not None and not self._ecran_suivi:
            self._ecran_suivi = True
            poignee.screenChanged.connect(lambda _: self.actualiser_ecran())
        self.actualiser_ecran()

    def basculer_fond(self):
        sombre = self.vue.fond == FOND_MOYEN
        self.vue.changer_fond(FOND_SOMBRE if sombre else FOND_MOYEN)
        self.preferences.setValue('fond_sombre', sombre)

    def en_plein_ecran(self):
        return bool(self.windowState() & Qt.WindowFullScreen)

    def plein_ecran(self):
        if self.vue.image is None and self.navigation.courant is None:
            return
        etat = self.windowState()
        if etat & Qt.WindowFullScreen:
            self.setWindowState(self._avant_plein)
        else:
            self._avant_plein = etat
            self.setWindowState(etat | Qt.WindowFullScreen)
        self._vide(self.navigation.courant is None)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and hasattr(self, 'vue') and not self.isActiveWindow():
            self.vue.louper(False)    # le relâchement de la touche ira ailleurs
            self.vue.rognage.tenir(False)
        if e.type() == QEvent.WindowStateChange and hasattr(self, 'vue'):
            if self.en_plein_ecran():
                self.vue.recaler(False)    # le panneau de l'outil y est masqué
                self.vue.rognage.activer(False)
            self._vide(self.navigation.courant is None)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.aide.setGeometry(self.rect())
        self.etat.ranger(self.vue, self.width())

    # menus, aide, clavier
    def _montrer_menu(self, menu, ou):
        self.vue.louper(False)
        if self.dernier_menu is not None:
            self.dernier_menu.deleteLater()
        self.dernier_menu = menu
        menu.popup(ou)

    def ouvrir_menu(self, pos, ou):
        self._montrer_menu(menus.menu_image(self, pos), ou)

    def ouvrir_aide(self, bouton):
        """Menu du bouton « ? »."""
        self._montrer_menu(menus.menu_aide(self), bouton.mapToGlobal(bouton.rect().bottomLeft()))

    def a_propos(self):
        if self.apropos is None:
            self.apropos = APropos(self)
        self.apropos.show()
        self.apropos.raise_()

    def rechercher_mise_a_jour(self):
        """Seule entrée qui mène au réseau : son module n'est chargé qu'ici."""
        if self.maj is None:
            from depoli.interface.miseajour import MiseAJour

            self.maj = MiseAJour(self)
        self.maj.montrer()

    def aide_raccourcis(self):
        if self.aide.isVisible():
            self.aide.hide()
            self.setFocus()
            return
        self.aide.setGeometry(self.rect())
        self.aide.show()
        self.aide.raise_()
        self.aide.fermer.setFocus()

    def eventFilter(self, objet, e):
        """Filtre de l'application : les touches de la fenêtre, quel que soit le widget qui a le clavier."""
        if e.type() == QEvent.KeyRelease and isinstance(e, QKeyEvent) and e.key() == Qt.Key_L and not e.isAutoRepeat():
            self.vue.louper(False)    # où que soit le clavier
            return False
        if e.type() == QEvent.KeyRelease and isinstance(e, QKeyEvent) and e.key() == Qt.Key_Space \
                and not e.isAutoRepeat():
            self.vue.rognage.tenir(False)
            return False
        if not (e.type() == QEvent.KeyPress and isinstance(e, QKeyEvent) and isinstance(objet, QWidget)
                and objet.window() is self and not isinstance(objet, QMenu)):
            return False
        if isinstance(objet, QLineEdit) and e.key() != Qt.Key_Escape:
            return False    # la saisie garde ses touches
        if e.key() == Qt.Key_Space and self.vue.rognage.montre and not self.aide.isVisible() \
                and not isinstance(objet, QAbstractButton):    # un bouton qui a le clavier garde sa touche
            self.vue.rognage.tenir(True)
            return True
        regle = isinstance(objet, Curseur | Rideau | Disque)
        if regle and e.key() in FLECHES and not e.modifiers() & Qt.ShiftModifier:
            return False    # les flèches règlent le curseur qui a le clavier
        return clavier.traiter(self, e)

    # glisser-déposer
    @staticmethod
    def _fichiers(e):
        return [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]

    def _zones_depot(self, fichiers, e):
        """(textes des zones proposées, rang de la zone visée)."""
        zones_ = self.depot.propositions(len(fichiers), self.navigation.chemins, self.navigation.courant,
                                         bool(self.vue.mode))
        return zones_, int(len(zones_) > 1 and e.position().x() >= self.width() / 2)

    def dragEnterEvent(self, e):
        if self._fichiers(e):
            self.depot.setGeometry(self.rect().adjusted(14, 14, -14, -14))
            self.dragMoveEvent(e)

    def dragMoveEvent(self, e):
        fichiers = self._fichiers(e)
        if fichiers:
            e.acceptProposedAction()
            self.depot.montrer(*self._zones_depot(fichiers, e))

    def dragLeaveEvent(self, _):
        self.depot.hide()

    def dropEvent(self, e):
        self.depot.hide()
        fichiers = self._fichiers(e)
        if not fichiers:
            return
        e.acceptProposedAction()
        propositions, visee = self._zones_depot(fichiers, e)
        if len(fichiers) == 2:
            self.comparer_deux(*fichiers)
        elif len(propositions) == 1:
            self.ouvrir(fichiers[0])
        elif self.vue.mode:
            self.vue.activer(visee)
            self.comparer(fichiers[0])
        elif visee:
            self.comparer(fichiers[0])
        else:
            self.ouvrir(fichiers[0])

    def closeEvent(self, e):
        if self.acceleration.en_marche():
            e.ignore()
            self.acceleration.confirmer_fermeture()
            return
        if not self.windowState() & (Qt.WindowFullScreen | Qt.WindowMaximized):
            self.preferences.setValue('taille', self.size())
        QApplication.instance().removeEventFilter(self)
        self.arreter()
        super().closeEvent(e)

    def arreter(self):
        """Arrête les fils de lecture, de calcul et d'écriture (le fichier provisoire est retiré)."""
        if self.maj is not None:
            self.maj.abandonner()
            self.maj.hide()
        self.copies.ecriture.arreter()
        self.acceleration.arreter()
        self.navigation.arreter()


def _icone_application():
    icone = QIcon()
    for f in sorted(ICONES.glob('depoli-*.svg')):
        icone.addFile(str(f), QSize(*[int(f.stem.split('-')[1])] * 2))
    return icone
