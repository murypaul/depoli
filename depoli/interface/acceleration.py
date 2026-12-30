"""« Accélérer l'ouverture » : confirmation, choix dans le dossier, file, fil d'écriture, avis, reprise.

Aucune écriture ici : voir acceleration.py et remplacement.py."""
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from depoli import acceleration, original, remplacement, textes
from depoli.interface.widgets import bouton_dialogue, bulle, case_dialogue, discret, titre
from depoli.lecture.erreurs import Annule


class _Base(QDialog):
    """L'aspect commun : un titre, ce qu'il faut savoir, et deux boutons dont le premier, choisi d'avance, ne
    change rien."""

    def __init__(self, parent, titre_, lignes):
        super().__init__(parent)
        self.setWindowTitle(titre_)
        self.setModal(True)
        cadre = QFrame()
        cadre.setObjectName('dialogue')
        self.boite = QVBoxLayout(cadre)
        self.boite.setContentsMargins(22, 18, 22, 18)
        self.boite.setSpacing(10)
        self.titre = titre(titre_)
        self.boite.addWidget(self.titre)
        self.lignes = [discret(x) for x in lignes]
        for w in self.lignes:
            w.setWordWrap(True)
            self.boite.addWidget(w)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.addWidget(cadre)
        self.setMinimumWidth(520)

    def _boutons(self, refuser, accepter):
        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = bouton_dialogue(refuser, self.reject)
        self.valider = bouton_dialogue(accepter, self.accept)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        self.boite.addSpacing(6)
        self.boite.addLayout(actions)
        self.annuler.setDefault(True)    # Entrée n'écrit pas sans un choix, depuis une case non plus
        self.annuler.setFocus()
        return actions


class Dialogue(_Base):
    """Une question, ou le refus qui la rend sans objet."""

    def __init__(self, parent, titre_, lignes, refuser, accepter, erreur=''):
        super().__init__(parent, titre_, lignes)
        self.erreur = QLabel(erreur)
        self.erreur.setTextFormat(Qt.PlainText)
        self.erreur.setObjectName('modifie')
        self.erreur.setWordWrap(True)
        self.erreur.setVisible(bool(erreur))
        self.boite.addWidget(self.erreur)
        self._boutons(refuser, accepter)
        self.valider.setEnabled(not erreur)


class Choix(_Base):
    """Les fichiers du dossier que l'on peut accélérer, à cocher. La liste se remplit au fil de l'examen."""

    def __init__(self, parent):
        super().__init__(parent, textes.ACCELERER_DOSSIER, [textes.ACCELERER_NOTES, textes.ACCELERER_SOMMES])
        self.cases = []    # (case, chemin, octets ajoutés au plus)
        contenu = QWidget()
        contenu.setObjectName('contenu')
        self.liste = QVBoxLayout(contenu)
        self.liste.setContentsMargins(0, 0, 8, 0)
        self.liste.setSpacing(2)
        self.liste.addStretch()
        defile = QScrollArea()
        defile.setFrameShape(QFrame.NoFrame)
        defile.setWidgetResizable(True)
        defile.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        defile.setWidget(contenu)
        defile.setMinimumHeight(240)
        self.boite.addWidget(defile)
        self.etat = discret(textes.EXAMEN_DOSSIER)
        self.total = discret()
        self.boite.addWidget(self.etat)
        self.boite.addWidget(self.total)
        actions = self._boutons(textes.COPIE_ANNULER, textes.ACCELERER_VALIDER_PLUSIEURS)
        self.tout = bouton_dialogue(textes.TOUT_COCHER, self._tout_cocher)
        self.tout.setAutoDefault(False)    # Entrée sur une case ne doit pas tout cocher
        self.tout.setEnabled(False)        # pas avant la fin : il en manquerait
        actions.insertWidget(0, self.tout)
        self._compter()

    def ajouter(self, chemin, poids, ajout, cause, mentions):
        nom = os.path.basename(chemin)
        case = case_dialogue()
        case.setText(case.fontMetrics().elidedText(nom, Qt.ElideMiddle, 360).replace('&', '&&'))
        case.setToolTip(bulle(nom))
        case.setAccessibleName(nom)
        case.setEnabled(not cause)
        case.toggled.connect(lambda _: self._compter())
        ligne = QHBoxLayout()
        ligne.addWidget(case)
        ligne.addStretch()
        ligne.addWidget(discret(_taille(poids)))
        boite = QVBoxLayout()
        boite.setSpacing(0)
        boite.addLayout(ligne)
        for texte in [cause] if cause else mentions:
            dit = discret(texte)
            dit.setWordWrap(True)
            dit.setContentsMargins(26, 0, 0, 0)
            boite.addWidget(dit)
        self.liste.insertLayout(self.liste.count() - 1, boite)    # avant le vide qui tasse vers le haut
        self.cases.append((case, chemin, ajout))

    def finir(self):
        """L'examen est fini."""
        self.etat.setText('' if self.cases else textes.AUCUN_A_ACCELERER)
        self.etat.setVisible(not self.cases)
        self.tout.setEnabled(any(c.isEnabled() for c, _, _ in self.cases))

    def coches(self):
        return [chemin for case, chemin, _ in self.cases if case.isChecked()]

    def _tout_cocher(self):
        for case, _, _ in self.cases:
            if case.isEnabled():
                case.blockSignals(True)    # un seul compte, à la fin
                case.setChecked(True)
                case.blockSignals(False)
        self._compter()

    def _compter(self):
        coches = [ajout for case, _, ajout in self.cases if case.isChecked()]
        self.total.setText(textes.ACCELERER_AJOUTS.format(_taille(sum(coches))) if coches else '')
        self.total.setVisible(bool(coches))
        self.valider.setEnabled(bool(coches))


def _examiner_dossier(chemins, arret, dire):
    """Dans un fil : lit sans rien écrire ; dire(arret, fichier) pour chacun, puis dire(arret, None)."""
    for chemin in chemins:
        if arret.is_set():
            return
        if not acceleration.proposable(chemin):
            continue
        ajout, cause, mentions = 0, '', []
        try:
            poids = os.stat(chemin).st_size
            examen = acceleration.examiner(chemin)
            ajout, mentions = examen.ajout, examen.mentions
        except acceleration.Echec as e:
            cause = str(e)
        except OSError:    # disparu entre-temps
            continue
        except Exception as e:    # un fichier inattendu n'arrête pas la liste
            cause = f'{type(e).__name__} : {e}'[:200]
        if arret.is_set():
            return
        dire(arret, (chemin, poids, ajout, cause, mentions))
    dire(arret, None)


class Accelerer(QObject):
    """La commande de la fenêtre. Un fichier à la fois ; les suivants attendent, en mémoire seulement."""

    change = Signal()
    avance = Signal(int)
    fini = Signal(object, object)    # chemin, (issue, texte)
    repris = Signal(list, list)      # originaux remis en place, gardes à nommer
    examine = Signal(object, object)    # arrêt de l'examen en cours, fichier examiné ou None à la fin

    def __init__(self, fenetre, navigation, avis):
        super().__init__(fenetre)
        self.fenetre, self.navigation, self.avis = fenetre, navigation, avis
        self.dialogue = self.fermeture = None
        self.chemin = ''
        self._file, self._abandonnes, self._rates = [], [], []
        self._total = self._rang = self._faits = 0    # total nul : aucune suite d'accélérations en cours
        self._arrete, self._travail, self._pour_cent, self._avant = False, None, None, []
        self._examen = threading.Event()
        self.annule = threading.Event()
        self._fil = self._reprise = None
        self._nommes, self._a_dire = set(), []
        self._a_terminer = []    # originaux restés à côté, proposés un par un
        self._verbe = textes.ACCELERER_AVANCE
        avis.terminer.clicked.connect(self.terminer)
        self.avance.connect(self._avancee, Qt.QueuedConnection)
        self.fini.connect(self._finie, Qt.QueuedConnection)
        self.repris.connect(self._reprise_faite, Qt.QueuedConnection)
        self.examine.connect(self._examine, Qt.QueuedConnection)

    def occupe(self):
        return self._fil is not None or bool(self._file)

    def en_marche(self):
        """Vrai tant que le fil écrit ou contrôle, ou que d'autres fichiers attendent."""
        return bool(self._file) or self._fil is not None and self._fil.is_alive()

    def libre(self):
        return not self.occupe() and not self.fenetre.copies.ecriture.occupe()

    def prevu(self, chemin):
        """Vrai si ce fichier est en cours ou en attente."""
        return self.occupe() and (chemin == self.chemin or chemin in self._file)

    def ajoutable(self, chemin):
        return not self.fenetre.copies.ecriture.occupe() and not self.prevu(chemin)

    def proposee(self):
        """Vrai si l'image du côté actif est un TIFF de plus de 256 Mio sans pyramide."""
        return acceleration.proposable(self.navigation.courant)

    def possible(self):
        return self.ajoutable(self.navigation.courant) and self.proposee()

    def dossier_propose(self):
        """D'après les seuls noms déjà listés : le dossier n'est pas lu dans le fil de l'interface."""
        return sys.platform.startswith('linux') and len(self._tiff()) >= 2

    def _tiff(self):
        return [c for c in self.navigation.images if c.lower().endswith(('.tif', '.tiff'))]

    def ouvrir(self):
        """Confirmation ; un refus y est dit, avant toute écriture."""
        chemin = self.navigation.courant
        if not self.ajoutable(chemin):
            return
        lignes, erreur = [os.path.basename(chemin), textes.ACCELERER_NOTE, textes.ACCELERER_SOMME], ''
        try:
            examen = acceleration.examiner(chemin)
            lignes += [textes.ACCELERER_AJOUT.format(_taille(examen.ajout)), *examen.mentions]
        except acceleration.Echec as e:
            erreur = str(e)
        self._remplacer_dialogue(Dialogue(self.fenetre, textes.ACCELERER, lignes, textes.COPIE_ANNULER,
                                          textes.ACCELERER_VALIDER, erreur))
        self.dialogue.accepted.connect(lambda c=chemin: self._lancer(c))
        self.dialogue.open()

    def choisir(self):
        """Choix parmi les fichiers du dossier, examinés dans un fil à part."""
        if self.fenetre.copies.ecriture.occupe():
            return
        d = Choix(self.fenetre)
        self._remplacer_dialogue(d)
        arret = self._examen = threading.Event()
        d.finished.connect(lambda _=0, a=arret: a.set())
        d.accepted.connect(lambda d=d: self._lancer(*d.coches()))
        d.open()
        # démon : il ne fait que lire, et un partage qui ne répond plus ne doit pas retenir la sortie
        threading.Thread(target=_examiner_dossier, daemon=True, args=(
            [c for c in self._tiff() if not self.prevu(c)], arret, self.examine.emit)).start()

    def _examine(self, arret, fichier):
        if arret is not self._examen or arret.is_set():    # dialogue fermé ou remplacé
            return
        if fichier is None:
            self.dialogue.finir()
        else:
            self.dialogue.ajouter(*fichier)

    def _remplacer_dialogue(self, dialogue):
        self._examen.set()
        if self.dialogue is not None:
            self.dialogue.deleteLater()
        self.dialogue = dialogue

    def _lancer(self, *chemins):
        """Ajoute à la file, et la met en route si rien ne tourne."""
        neufs = [c for c in dict.fromkeys(chemins) if self.ajoutable(c)]
        if not neufs:
            return
        if not self._total:
            self._rang = self._faits = 0
            self._rates, self._abandonnes = [], []
        self._arrete = False
        # repris après une annulation ou un échec : le bilan ne le compte et ne le nomme qu'une fois
        essayes, abandonnes = len(self._rates), len(self._abandonnes)
        self._rates = [(c, cause) for c, cause in self._rates if c not in neufs]
        self._abandonnes = [c for c in self._abandonnes if c not in neufs]
        self._rang -= essayes - len(self._rates)
        self._total += len(neufs) - (essayes - len(self._rates)) - (abandonnes - len(self._abandonnes))
        self._file += neufs
        if self._fil is None:
            self._suivant()
        else:
            self._dire_avancement()    # le total a grandi
        self.change.emit()
        self.fenetre.setFocus()

    def _suivant(self):
        self._rang += 1
        self._demarrer(self._file.pop(0), textes.ACCELERER_AVANCE, textes.ACCELERER_EN_COURS, self._accelerer)
        if self.fermeture is not None:    # la question reste posée, pour le fichier qui commence
            self.fermeture.titre.setText(textes.ACCELERER_EN_COURS.format(os.path.basename(self.chemin)))

    def terminer(self):
        """Bouton de l'avis : refaire la preuve, puis supprimer l'original resté à côté."""
        if not self.libre() or not self._a_terminer:
            return
        garde = self._a_terminer.pop(0)
        self._demarrer(garde[:-len(remplacement.GARDE)], textes.VERIFIER_AVANCE, textes.VERIFIER_EN_COURS,
                       self._terminer)
        self.change.emit()
        self.fenetre.setFocus()

    def _demarrer(self, chemin, avance, en_cours, travail):
        self.chemin, self.annule, self._verbe = chemin, threading.Event(), avance
        self._travail, self._pour_cent, self._en_cours = travail, None, en_cours
        self._dire_avancement()
        # pas un fil démon : à la sortie, Python attend qu'il ait laissé un fichier entier sous son nom
        self._fil = threading.Thread(target=self._travailler, args=(travail, chemin, self.annule))
        self._fil.start()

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

    # dans le fil : (le fichier a changé, texte, garde à proposer de supprimer, cause d'une non-accélération)
    def _accelerer(self, chemin, annule, avancer, ceder):
        nom = os.path.basename(chemin)
        try:
            garde = acceleration.accelerer(chemin, annule, avancer, ceder)
        except Annule:
            return False, textes.ACCELERE_ANNULE.format(nom), None, textes.ANNULE
        except acceleration.Echec as e:
            return False, textes.ACCELERE_ECHEC.format(nom, e), None, str(e)
        texte = textes.ACCELERE.format(nom)
        if garde:
            texte += '. ' + textes.ORIGINAL_GARDE.format(os.path.basename(garde))
        return True, texte, garde, None

    def _terminer(self, chemin, annule, avancer, ceder):
        garde = remplacement.garde_de(chemin)
        nom = os.path.basename(garde)
        if original.concerne(garde):    # image modifiée : l'original est nommé, jamais supprimé (E24.10)
            try:
                nomme = original.terminer(garde)
            except acceleration.Echec as e:
                return False, textes.ORIGINAL_CONSERVE.format(nom, e), None, None
            return False, textes.ORIGINAL_NOMME.format(os.path.basename(nomme)), None, None
        try:
            acceleration.terminer(garde, annule, avancer, ceder)
        except Annule:
            return False, textes.ORIGINAL_GARDE.format(nom), None, None
        except acceleration.Echec as e:
            return False, textes.ORIGINAL_CONSERVE.format(nom, e), None, None
        return False, textes.ORIGINAL_SUPPRIME.format(nom), None, None

    def _avancee(self, pour_cent):
        if self._fil is not None:
            self._pour_cent = pour_cent
            self._dire_avancement()

    def _dire_avancement(self):
        nom = os.path.basename(self.chemin)
        texte = self._en_cours.format(nom) if self._pour_cent is None else self._verbe.format(nom, self._pour_cent)
        if self._total > 1 and self._travail == self._accelerer:
            texte = textes.ACCELERER_RANG.format(self._rang, self._total) + texte
        self.avis.dire(texte, en_cours=True)
        self.fenetre.flottants.placer()

    def _finie(self, chemin, resultat):
        self.termine()
        fait, texte, garde, cause = resultat
        acceleration_ = self._total and self._travail == self._accelerer
        if garde:
            self._nommes.add(garde)
            self._a_terminer = [garde, *[g for g in self._a_terminer if g != garde]]
        if acceleration_:
            self._faits += fait
            if cause is not None:
                self._rates.append((chemin, cause))
        if fait or not os.path.lexists(chemin):
            self.navigation.relire(chemin)
        else:
            self.navigation.relister(chemin)
        if self._total and not acceleration_:    # l'issue de « Terminer », dite avec le bilan
            self._avant.append(texte)
        if self._file:    # dans la foulée : rien ne doit pouvoir s'intercaler
            self._suivant()
        else:
            if self._total > 1 or self._total and not acceleration_:
                texte, garde = self._bilan(), None
            if not garde and self._a_terminer:    # le suivant
                texte += '\n' + textes.ORIGINAL_GARDE.format(os.path.basename(self._a_terminer[0]))
            self.avis.dire('\n'.join([*self._avant, texte]), terminer=bool(self._a_terminer))
            self._avant, self._total = [], 0
            if self.fermeture is not None:
                self.fermeture.close()
        self.change.emit()
        self.fenetre.flottants.placer()

    def _bilan(self):
        forme = textes.ACCELERES if self._faits > 1 else textes.ACCELERE_UN
        lignes = [forme.format(self._faits, self._total) + (textes.ACCELERATION_ARRETEE if self._arrete else '')]
        rates = [*self._rates, *[(c, textes.ANNULE) for c in self._abandonnes]]
        metrique = self.avis.texte.fontMetrics()
        lignes += [textes.ACCELERE_LIGNE.format(metrique.elidedText(os.path.basename(c), Qt.ElideMiddle, 320), cause)
                   for c, cause in rates[:4]]
        if len(rates) > 4:
            reste = len(rates) - 4
            lignes.append((textes.ET_AUTRES if reste > 1 else textes.ET_UN_AUTRE).format(reste))
        return '\n'.join(lignes)

    def termine(self):
        if self._fil is not None:
            self._fil.join()
            self._fil = None

    def annuler(self):
        """Arrête le fichier en cours et vide la file."""
        if self.occupe():
            self._arrete = True
        self._abandonnes += self._file
        self._file = []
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
        self._examen.set()
        self.annuler()
        self.termine()
        if self._reprise is not None:
            self._reprise.join()

    def reprendre(self, gardes):
        """Un dossier parcouru garde les restes d'un arrêt : voir remplacement.reprendre et nettoyer."""
        def travailler():
            self.repris.emit(*remplacement.reprendre([g for g in gardes if g.endswith(remplacement.GARDE)]))
            remplacement.nettoyer([g for g in gardes
                                   if g.endswith((remplacement.SUFFIXE_PARTIEL, remplacement.SUFFIXE_MARQUE))])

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
