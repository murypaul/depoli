"""« Accélérer l'ouverture de ce fichier » : confirmation, fil d'écriture, avis, reprise après un arrêt.

Aucune écriture ici : voir acceleration.py et remplacement.py."""
import os
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout

from depoli import acceleration, remplacement, textes
from depoli.interface.widgets import bouton, discret, titre
from depoli.lecture.erreurs import Annule


def _bouton(texte, action):
    b = bouton(texte, action, nom='plein_texte', focus=None)
    b.setAutoDefault(True)
    return b


class Dialogue(QDialog):
    """Une question : le titre, ce qu'il faut savoir, et deux boutons dont le premier, choisi d'avance, ne
    change rien."""

    def __init__(self, parent, titre_, lignes, refuser, accepter, erreur=''):
        super().__init__(parent)
        self.setWindowTitle(titre_)
        self.setModal(True)
        cadre = QFrame()
        cadre.setObjectName('dialogue')
        boite = QVBoxLayout(cadre)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(10)
        boite.addWidget(titre(titre_))
        self.lignes = [discret(x) for x in lignes]
        for w in self.lignes:
            w.setWordWrap(True)
            boite.addWidget(w)
        self.erreur = QLabel(erreur)
        self.erreur.setObjectName('modifie')
        self.erreur.setWordWrap(True)
        self.erreur.setVisible(bool(erreur))
        boite.addWidget(self.erreur)
        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = _bouton(refuser, self.reject)
        self.valider = _bouton(accepter, self.accept)
        self.valider.setEnabled(not erreur)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        boite.addSpacing(6)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.addWidget(cadre)
        self.setMinimumWidth(520)
        self.annuler.setFocus()    # Entrée n'écrit pas sans un choix


class Accelerer(QObject):
    """La commande de la fenêtre. Un fichier à la fois."""

    change = Signal()
    avance = Signal(int)
    fini = Signal(object, object)    # chemin, (issue, texte)
    repris = Signal(list, list)      # originaux remis en place, gardes à nommer

    def __init__(self, fenetre, navigation, avis):
        super().__init__(fenetre)
        self.fenetre, self.navigation, self.avis = fenetre, navigation, avis
        self.dialogue = self.fermeture = None
        self.chemin = ''
        self.annule = threading.Event()
        self._fil = self._reprise = None
        self._nommes, self._a_dire = set(), []
        self._a_terminer = []    # originaux restés à côté, proposés un par un
        self._verbe = textes.ACCELERER_AVANCE
        avis.terminer.clicked.connect(self.terminer)
        self.avance.connect(self._avancee, Qt.QueuedConnection)
        self.fini.connect(self._finie, Qt.QueuedConnection)
        self.repris.connect(self._reprise_faite, Qt.QueuedConnection)

    def occupe(self):
        return self._fil is not None

    def en_marche(self):
        """Vrai tant que le fil écrit ou contrôle."""
        return self._fil is not None and self._fil.is_alive()

    def libre(self):
        return not self.occupe() and not self.fenetre.copies.ecriture.occupe()

    def proposee(self):
        """Vrai si l'image du côté actif est un TIFF de plus de 256 Mio sans pyramide."""
        return acceleration.proposable(self.navigation.courant)

    def possible(self):
        return self.libre() and self.proposee()

    def ouvrir(self):
        """Confirmation ; un refus y est dit, avant toute écriture."""
        if not self.libre():
            return
        chemin = self.navigation.courant
        if self.dialogue is not None:
            self.dialogue.deleteLater()
        lignes, erreur = [os.path.basename(chemin), textes.ACCELERER_NOTE, textes.ACCELERER_SOMME], ''
        try:
            examen = acceleration.examiner(chemin)
            lignes += [textes.ACCELERER_AJOUT.format(_taille(examen.ajout)), *examen.mentions]
        except acceleration.Echec as e:
            erreur = str(e)
        self.dialogue = Dialogue(self.fenetre, textes.ACCELERER, lignes, textes.COPIE_ANNULER,
                                 textes.ACCELERER_VALIDER, erreur)
        self.dialogue.accepted.connect(lambda c=chemin: self._lancer(c))
        self.dialogue.open()

    def _lancer(self, chemin):
        if not self.libre():
            return
        self._demarrer(chemin, textes.ACCELERER_AVANCE, textes.ACCELERER_EN_COURS, self._accelerer)

    def terminer(self):
        """Bouton de l'avis : refaire la preuve, puis supprimer l'original resté à côté."""
        if not self.libre() or not self._a_terminer:
            return
        garde = self._a_terminer.pop(0)
        self._demarrer(garde[:-len(remplacement.GARDE)], textes.VERIFIER_AVANCE, textes.VERIFIER_EN_COURS,
                       self._terminer)

    def _demarrer(self, chemin, avance, en_cours, travail):
        self.chemin, self.annule, self._verbe = chemin, threading.Event(), avance
        self.avis.dire(en_cours.format(os.path.basename(chemin)), en_cours=True)
        # pas un fil démon : à la sortie, Python attend qu'il ait laissé un fichier entier sous son nom
        self._fil = threading.Thread(target=self._travailler, args=(travail, chemin, self.annule))
        self._fil.start()
        self.change.emit()
        self.fenetre.setFocus()

    def _travailler(self, travail, chemin, annule):
        try:    # priorité basse, héritée par les fils de calcul : l'image à l'écran passe d'abord
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
        except (AttributeError, OSError):
            pass
        dit = 0

        def avancer(part):
            nonlocal dit
            if int(part * 100) > dit:
                dit = int(part * 100)
                self.avance.emit(dit)

        def ceder():
            navigation = self.navigation
            while not annule.is_set() and (navigation.chargeur.presse() or navigation.lecteur.occupe()):
                time.sleep(.05)

        self.fini.emit(chemin, travail(chemin, annule, avancer, ceder))

    # dans le fil : (le fichier a changé, texte, garde à proposer de supprimer)
    def _accelerer(self, chemin, annule, avancer, ceder):
        nom = os.path.basename(chemin)
        try:
            garde = acceleration.accelerer(chemin, annule, avancer, ceder)
        except Annule:
            return False, textes.ACCELERE_ANNULE.format(nom), None
        except acceleration.Echec as e:
            return False, textes.ACCELERE_ECHEC.format(nom, e), None
        texte = textes.ACCELERE.format(nom)
        if garde:
            texte += '. ' + textes.ORIGINAL_GARDE.format(os.path.basename(garde))
        return True, texte, garde

    def _terminer(self, chemin, annule, avancer, ceder):
        garde = remplacement.garde_de(chemin)
        nom = os.path.basename(garde)
        try:
            acceleration.terminer(garde, annule, avancer, ceder)
        except Annule:
            return False, textes.ORIGINAL_GARDE.format(nom), None
        except acceleration.Echec as e:
            return False, textes.ORIGINAL_CONSERVE.format(nom, e), None
        return False, textes.ORIGINAL_SUPPRIME.format(nom), None

    def _avancee(self, pour_cent):
        if self.occupe():
            self.avis.dire(self._verbe.format(os.path.basename(self.chemin), pour_cent), en_cours=True)
            self.fenetre.flottants.placer()

    def _finie(self, chemin, resultat):
        self.termine()
        fait, texte, garde = resultat
        if garde:
            self._nommes.add(garde)
            self._a_terminer = [garde, *[g for g in self._a_terminer if g != garde]]
        elif self._a_terminer:    # le suivant
            texte += '\n' + textes.ORIGINAL_GARDE.format(os.path.basename(self._a_terminer[0]))
        self.avis.dire(texte, terminer=bool(self._a_terminer))
        if fait or not os.path.lexists(chemin):
            self.navigation.relire(chemin)
        else:
            self.navigation.relister(chemin)
        if self.fermeture is not None:
            self.fermeture.close()
        self.change.emit()
        self.fenetre.flottants.placer()

    def termine(self):
        if self._fil is not None:
            self._fil.join()
            self._fil = None

    def annuler(self):
        self.annule.set()

    def confirmer_fermeture(self):
        if self.fermeture is not None:
            self.fermeture.deleteLater()
        self.fermeture = Dialogue(self.fenetre, textes.ACCELERER_EN_COURS.format(os.path.basename(self.chemin)), [],
                                  textes.CONTINUER, textes.ARRETER_FERMER)
        self.fermeture.accepted.connect(self._fermer)
        self.fermeture.open()

    def _fermer(self):
        self.annuler()
        self.termine()
        self.fenetre.close()

    def arreter(self):
        self.annuler()
        self.termine()
        if self._reprise is not None:
            self._reprise.join()

    def reprendre(self, gardes):
        """Un dossier parcouru garde les restes d'un arrêt : voir remplacement.reprendre et nettoyer."""
        def travailler():
            self.repris.emit(*remplacement.reprendre([g for g in gardes if g.endswith(remplacement.GARDE)]))
            remplacement.nettoyer([g for g in gardes if g.endswith(remplacement.SUFFIXE_PARTIEL)])

        if self._reprise is None or not self._reprise.is_alive():
            self._reprise = threading.Thread(target=travailler)
            self._reprise.start()

    def _reprise_faite(self, remis, nommes):
        for chemin in remis:
            if self.navigation.courant == remplacement.garde_de(chemin):    # ouvert sous son nom de garde
                self.fenetre.ouvrir(chemin)
            self.navigation.relire(chemin)
            self._a_dire.append(textes.ORIGINAL_REMIS.format(os.path.basename(chemin)))
        for garde in nommes:
            if garde not in self._nommes:    # une fois par séance
                self._nommes.add(garde)
                self._a_terminer.append(garde)
                self._a_dire.append(textes.ORIGINAL_GARDE.format(os.path.basename(garde)))
        if self._a_dire and self.libre():
            # « Terminer » porte sur le premier nommé
            self.avis.dire('\n'.join(self._a_dire[:2]), terminer=bool(self._a_terminer))
            self._a_dire = []
            self.fenetre.flottants.placer()


def _taille(octets):
    if octets >= 1e9:
        return textes.GO.format(textes.decimal(octets / 1e9))
    return textes.MO.format(round(octets / 1e6) or 1)
