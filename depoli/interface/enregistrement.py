"""Dialogue « Enregistrer une copie », fil d'écriture et avis. Aucune écriture ici : voir copie.py."""
import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from depoli import cadre as cadres
from depoli import copie, rendu, textes
from depoli.filtres import AUCUN
from depoli.interface.vue import DIFFERENCE
from depoli.interface.widgets import Nom, bouton, bouton_dialogue, bulle, case_dialogue, discret, flottant, titre
from depoli.lecture import zones
from depoli.lecture.erreurs import Annule
from depoli.orientation import DROIT

DUREE_AVIS = 4000    # ms


def resume(pose, reglages, rogne=False):
    """Aides actives, en une phrase."""
    parties = [textes.ROTATIONS[pose]] if pose != DROIT else []
    if rogne:
        parties.append(textes.RESUME_ROGNAGE)
    r = reglages
    if r.exposition:
        parties.append(textes.RESUME_EXPOSITION.format(textes.IL.format(textes.decimal(r.exposition, '+.1f'))))
    if r.contraste:
        parties.append(textes.RESUME_CONTRASTE.format(r.contraste))
    if r.negatif:
        parties.append(textes.RESUME_NEGATIF)
    if r.gris:
        parties.append(textes.RESUME_GRIS)
    texte = ', '.join(parties) or textes.SANS_MODIFICATION
    return texte[0].upper() + texte[1:]


class Dialogue(QDialog):
    """Ce qui sera écrit, et où. `image`, `pose`, `reglages` : l'état au moment de l'ouverture ; `cadre` : celui de
    l'image, coché d'avance si `rogner`."""

    def __init__(self, parent, image, pose, reglages, outils=False, cadre=None, rogner=False):
        super().__init__(parent)
        self.image, self.pose, self.reglages = image, pose, reglages
        self.cadre = cadre
        rogner = rogner and cadre is not None
        self._propose_rogne, self._choisi = rogner, False
        self.destination = copie.proposer(image.chemin, textes.NOM_ROGNAGE if rogner else None)
        self.setWindowTitle(textes.COPIE)
        self.setModal(True)
        fond = QFrame()
        fond.setObjectName('dialogue')
        boite = QVBoxLayout(fond)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(10)
        self.resume = discret(resume(pose, reglages, rogner))
        self.resume.setWordWrap(True)
        boite.addWidget(titre(textes.COPIE))
        boite.addWidget(self.resume)
        if outils:
            self.outils = discret(textes.COPIE_OUTILS)
            boite.addWidget(self.outils)
        if getattr(image, 'calculee', False):
            self.calcule = discret(textes.COPIE_RTI.format(textes.RENDUS[image.cle[1]].lower()))
            boite.addWidget(self.calcule)

        self.c_cadre = None
        if cadre is not None:
            self.c_cadre = case_dialogue()
            self.c_cadre.setChecked(rogner)
            boite.addWidget(self.c_cadre)
        self.c_rotation = case_dialogue(textes.COPIE_ROTATION)
        self.c_rotation.setChecked(pose != DROIT)
        self.c_rotation.setEnabled(pose != DROIT)
        self.c_tons = case_dialogue(textes.COPIE_TONS)    # jamais coché d'avance
        actifs = (reglages.exposition, reglages.contraste, reglages.negatif, reglages.gris)
        possibles = copie.tons_possibles(image)
        self.c_tons.setEnabled(any(actifs) and possibles)
        note = discret(textes.COPIE_RECALCULEES if possibles else textes.TONS_CONVERTIS if image.origine
                       else textes.TONS_IMPOSSIBLES)
        note.setContentsMargins(26, 0, 0, 0)
        # une image qui ne s'affiche pas ne s'écrit que morceau par morceau
        self.hors = image is parent.vue.hors[parent.vue.actif]
        self.c_rapide = case_dialogue(textes.RAPIDE)
        self.c_rapide.setChecked(self.hors)
        self.c_rapide.setEnabled(not self.hors and copie.rapide_possible(image))
        note_rapide = discret(textes.RAPIDE_NOTE)
        note_rapide.setContentsMargins(26, 0, 0, 0)
        for w in (self.c_rotation, self.c_tons, note, self.c_rapide, note_rapide):
            boite.addWidget(w)
        for case in (self.c_cadre, self.c_rotation, self.c_tons, self.c_rapide):
            if case is not None:
                case.toggled.connect(lambda _: self._dire())

        ligne = QHBoxLayout()
        self.fichier = Nom()
        self.changer = bouton_dialogue(textes.COPIE_CHANGER, self.choisir)
        ligne.addWidget(self.fichier, 1)
        ligne.addWidget(self.changer)
        boite.addSpacing(6)
        boite.addLayout(ligne)
        self.format = discret()
        self.erreur = QLabel()
        self.erreur.setObjectName('modifie')
        self.erreur.setWordWrap(True)
        boite.addWidget(self.format)
        boite.addWidget(self.erreur)

        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = bouton_dialogue(textes.COPIE_ANNULER, self.reject)
        self.valider = bouton_dialogue(textes.COPIE_VALIDER, self.accept)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.addWidget(fond)
        self.setMinimumWidth(520)
        self._dire()
        self.annuler.setFocus()    # Entrée n'écrit pas sans un choix

    def _dire_cadre(self):
        """Libellé de la case, résumé, nom proposé et copie par morceaux suivent le cadre."""
        rogne = self.c_cadre.isChecked()
        image, pose = self.image, self.choix()[0]
        vu = cadres.tourner(self.cadre, pose, image.largeur, image.hauteur)
        self.c_cadre.setText(textes.COPIE_ROGNER.format(vu.largeur, vu.hauteur))
        self.resume.setText(resume(self.pose, self.reglages, rogne))
        if rogne != self._propose_rogne and not self._choisi:
            self._propose_rogne = rogne
            self.destination = copie.proposer(image.chemin, textes.NOM_ROGNAGE if rogne else None)
        if self.hors:    # un cadre qui tient en mémoire se lit d'un bloc
            oblige = not (rogne and image.tient(self.cadre))
            if oblige or not self.c_rapide.isEnabled():
                self.c_rapide.blockSignals(True)
                self.c_rapide.setChecked(oblige)
                self.c_rapide.setEnabled(not oblige)
                self.c_rapide.blockSignals(False)

    def cadre_choisi(self):
        return self.cadre if self.c_cadre is not None and self.c_cadre.isChecked() else None

    def _dire(self):
        if self.cadre is not None:
            self._dire_cadre()
        self.fichier.dire(textes.COPIE_FICHIER.format(os.path.basename(self.destination)))
        self.fichier.setToolTip(bulle(self.destination))
        details = [copie.format_ecrit(self.image, self.c_tons.isChecked())]
        if self.cadre is not None:    # ce qui sera écrit, entier ou rogné
            garde = self.cadre_choisi() or cadres.Cadre(0, 0, self.image.largeur, self.image.hauteur)
            details.append(textes.COPIE_DIMENSIONS.format(
                *cadres.tournees(self.choix()[0], garde.largeur, garde.hauteur)))
        if self.image.pages > 1:
            details.append(textes.COPIE_PAGE.format(self.image.pages))
        self.format.setText('   '.join(details))
        cause = textes.NOM_PRIS if copie.existe(self.destination) else ''
        if not cause and self.c_rapide.isChecked() and isinstance(self.image, zones.HorsMemoire):
            cause = self.image.empeche_copie(self.choix()[0], self.cadre_choisi())
        self.erreur.setText(cause)
        self.erreur.setVisible(bool(cause))
        self.valider.setEnabled(not cause)

    def demander_destination(self):
        # sans confirmation de remplacement : un nom pris est refusé, jamais remplacé
        d = QFileDialog(self, textes.COPIE, os.path.dirname(self.destination), textes.FILTRE_COPIE)
        d.setAcceptMode(QFileDialog.AcceptSave)
        d.setOption(QFileDialog.DontConfirmOverwrite)
        d.setLabelText(QFileDialog.Accept, textes.COPIE_CHOISIR)
        d.setLabelText(QFileDialog.Reject, textes.COPIE_ANNULER)
        d.selectFile(os.path.basename(self.destination))
        chemin = d.selectedFiles()[0] if d.exec() else ''
        d.deleteLater()
        return chemin

    def choisir(self):
        chemin = self.demander_destination()
        if chemin:
            self.destination = copie.en_tiff(os.path.abspath(chemin))
            self._choisi = True
            self._dire()

    def choix(self):
        """(pose, réglages) à écrire."""
        return (self.pose if self.c_rotation.isChecked() else DROIT,
                self.reglages if self.c_tons.isChecked() else None)


class Ecriture(QObject):
    """Un enregistrement, hors du fil de l'interface."""

    fini = Signal(object)    # chemin écrit, Echec, ou None après annulation
    avance = Signal(int)     # part faite d'une copie à ouverture rapide, en pour cent

    def __init__(self):
        super().__init__()
        self._fil = None
        self.annule = threading.Event()
        self.destination = ''

    def occupe(self):
        return self._fil is not None

    def lancer(self, image, destination, pose, reglages, rapide=False, cadre=None):
        self.annule = threading.Event()
        self.destination = destination
        # pas un fil démon : à la sortie, Python attend qu'il ait retiré son fichier provisoire
        self._fil = threading.Thread(target=self._travailler, args=(image, destination, pose, reglages, self.annule,
                                                                    rapide, cadre))
        self._fil.start()

    def _travailler(self, image, destination, pose, reglages, annule, rapide, cadre):
        dit = 0

        def avancer(part):
            nonlocal dit
            if int(part * 100) > dit:
                dit = int(part * 100)
                self.avance.emit(dit)

        try:
            resultat = copie.enregistrer(image, destination, pose, reglages, annule, rapide, avancer, cadre)
        except Annule:
            resultat = None
        except copie.Echec as e:
            resultat = e
        self.fini.emit(resultat)

    def termine(self):
        if self._fil is not None:
            self._fil.join()
            self._fil = None

    def annuler(self):
        self.annule.set()

    def arreter(self):
        self.annuler()
        if self._fil is not None:
            self._fil.join(timeout=30)


class Avis(QWidget):
    """Sur l'image : enregistrement en cours, puis son issue."""

    def __init__(self, parent, annuler):
        super().__init__(parent)
        self.setObjectName('puce')
        flottant(self)
        self.texte = QLabel()
        self.texte.setTextFormat(Qt.PlainText)
        self.annuler = bouton(textes.COPIE_ANNULER, annuler)
        self.fermer = bouton(textes.FERMER, self.hide)
        self.terminer = bouton(textes.TERMINER, lambda: None)    # original resté à côté (E17.14)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(12, 3, 4, 3)
        boite.addWidget(self.texte)
        boite.addWidget(self.annuler)
        boite.addWidget(self.terminer)
        boite.addWidget(self.fermer)
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.timeout.connect(self.hide)
        self.hide()

    def dire(self, texte, en_cours=False, bref=False, terminer=False):
        self.minuterie.stop()
        self.texte.setText(texte)
        self.annuler.setVisible(en_cours)
        self.terminer.setVisible(terminer)
        self.fermer.setVisible(not en_cours and not bref)
        self.layout().setContentsMargins(12, 3, 4 if en_cours or not bref else 12, 3 if en_cours or not bref else 8)
        self.show()
        self.raise_()
        if bref:
            self.minuterie.start(DUREE_AVIS)


class Enregistrement(QObject):
    """La commande « Enregistrer une copie » de la fenêtre : dialogue, écriture, avis."""

    change = Signal()       # la copie devient possible, ou ne l'est plus
    ecrit = Signal(str)     # chemin de la copie faite

    def __init__(self, fenetre, vue, avis):
        super().__init__(fenetre)
        self.fenetre, self.vue = fenetre, vue
        self.dialogue = None
        self.autre_ecriture = lambda: False    # jamais deux écritures à la fois
        self.ecriture = Ecriture()
        self.ecriture.fini.connect(self._finie, Qt.QueuedConnection)
        self.ecriture.avance.connect(self._avancee, Qt.QueuedConnection)
        self.avis = avis
        self.avis.annuler.clicked.connect(lambda _=False: fenetre.setFocus())

    def _image(self):
        """L'image du côté actif, ou celle qui ne s'affiche pas mais peut s'enregistrer."""
        return self.vue.image or self.vue.hors[self.vue.actif]

    def possible(self):
        return not copie.empeche(self._image()) and not self.ecriture.occupe() and not self.autre_ecriture()

    def ouvrir(self):
        """Dialogue pour l'image du côté actif."""
        if not self.possible():
            return
        if self.dialogue is not None:
            self.dialogue.deleteLater()
        rognage = self.vue.rognage
        if self.vue.image is None:
            image = self._image()
            self.dialogue = Dialogue(self.fenetre, image, DROIT, rendu.NEUTRE, cadre=rognage.cadre_de(image),
                                     rogner=rognage.en_cours)
        else:
            image = self.vue.montree(self.vue.actif)    # un RTI : sous la lumière de ce moment
            outils = (self.vue.mode == DIFFERENCE or self.vue.aides[self.vue.actif].filtres != AUCUN
                      or self.vue.recalage(self.vue.actif) is not None)
            cadre = None if getattr(image, 'calculee', False) else rognage.cadre_de(image)
            self.dialogue = Dialogue(self.fenetre, image, self.vue.pose, self.vue.reglages, outils, cadre,
                                     rognage.en_cours)
        self.dialogue.accepted.connect(self._lancer)
        self.dialogue.open()

    def _lancer(self):
        d = self.dialogue
        if self.ecriture.occupe() or self.autre_ecriture():
            return
        self.avis.dire(textes.COPIE_EN_COURS, en_cours=True)
        self.ecriture.lancer(d.image, d.destination, *d.choix(), d.c_rapide.isChecked(), d.cadre_choisi())
        self.change.emit()
        self.fenetre.setFocus()

    def _avancee(self, pour_cent):
        if self.ecriture.occupe():
            self.avis.dire(textes.COPIE_AVANCE.format(pour_cent), en_cours=True)

    def _finie(self, resultat):
        self.ecriture.termine()
        if resultat is None:
            self.avis.hide()
        elif isinstance(resultat, copie.Echec):
            self.avis.dire(textes.COPIE_ECHEC.format(resultat))
        else:
            self.avis.dire(textes.COPIE_FAITE.format(os.path.basename(resultat)), bref=True)
            self.ecrit.emit(resultat)
        self.change.emit()
