"""Dialogue « Enregistrer une copie », fil d'écriture et avis. Aucune écriture ici : voir copie.py."""
import os
import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QVBoxLayout,
    QWidget,
)

from depoli import cadre as cadres
from depoli import copie, formats_copie, rendu, textes
from depoli.filtres import AUCUN
from depoli.interface.vue import DIFFERENCE
from depoli.interface.widgets import (
    Curseur,
    Nom,
    Valeur,
    bouton,
    bouton_dialogue,
    bulle,
    case_dialogue,
    discret,
    flottant,
    titre,
)
from depoli.lecture import balises, zones
from depoli.lecture.erreurs import Annule
from depoli.orientation import DROIT

DUREE_AVIS = 4000    # ms
LARGEUR = 560        # du dialogue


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


class Formats(QWidget):
    """Les formats côte à côte, un seul choisi. Tab mène au choisi, les flèches passent à un autre."""

    choisi = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName('segment')
        self.setAttribute(Qt.WA_StyledBackground)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(2, 2, 2, 2)
        boite.setSpacing(2)
        self.boutons = {}
        for cle in formats_copie.FORMATS:
            b = bouton(textes.FORMATS[cle], coche=True)
            b.clicked.connect(lambda _=False, cle=cle: self.choisi.emit(cle))
            b.installEventFilter(self)
            boite.addWidget(b, 1)
            self.boutons[cle] = b

    def montrer(self, cle, causes):
        """`cle` choisi ; causes : {format: pourquoi il est grisé, ou ''}."""
        entree = cle if not causes[cle] else next(f for f in formats_copie.FORMATS if not causes[f])
        for f, b in self.boutons.items():
            b.setChecked(f == cle)
            b.setEnabled(not causes[f])
            b.setToolTip(causes[f])
            b.setFocusPolicy(Qt.StrongFocus if f == entree else Qt.ClickFocus)

    def eventFilter(self, objet, e):
        pas = {Qt.Key_Left: -1, Qt.Key_Up: -1, Qt.Key_Right: 1, Qt.Key_Down: 1}
        if e.type() != QEvent.KeyPress or e.key() not in pas:
            return False
        libres = [f for f, b in self.boutons.items() if b.isEnabled()]
        ici = next(f for f, b in self.boutons.items() if b is objet)
        cible = libres[(libres.index(ici) + pas[e.key()]) % len(libres)]
        self.choisi.emit(cible)
        self.boutons[cible].setFocus(Qt.TabFocusReason)
        return True


class Metadonnees(QObject):
    """Balises de l'original, lues hors du fil de l'interface (un fichier du NAS peut être long à répondre)."""

    lues = Signal(object)    # Balises, ou False si elles sont illisibles

    def __init__(self, parent, chemin):
        super().__init__(parent)
        self.chemin = chemin

    def lancer(self):
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self):
        try:
            source = balises.lire(self.chemin)
        except Exception:    # illisibles, fichier parti : le dialogue le dit
            source = False
        try:
            self.lues.emit(source)
        except RuntimeError:    # la fenêtre a disparu entre-temps
            pass


def _filet():
    w = QWidget()
    w.setObjectName('filet')
    w.setAttribute(Qt.WA_StyledBackground)
    w.setFixedHeight(1)
    return w


class Dialogue(QDialog):
    """Ce qui sera écrit, et où. `image`, `pose`, `reglages` : l'état au moment de l'ouverture ; `cadre` : celui de
    l'image, coché d'avance si `rogner`."""

    def __init__(self, parent, image, pose, reglages, outils=False, cadre=None, rogner=False):
        super().__init__(parent)
        self.image, self.pose, self.reglages = image, pose, reglages
        self.cadre = cadre
        rogner = rogner and cadre is not None
        self.destination, self._propose, self._choisi = '', None, False
        self.cle, self._format_choisi = 'tif', False
        self._source = None    # métadonnées, lues quand un format peut en perdre
        self._lecture = None
        self.setWindowTitle(textes.COPIE)
        self.setModal(True)
        fond = QFrame()
        fond.setObjectName('dialogue')
        fond.setFixedWidth(LARGEUR)
        boite = QVBoxLayout(fond)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(8)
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

        boite.addSpacing(6)
        boite.addWidget(discret(textes.FORMAT))
        self.formats = Formats()
        self.formats.choisi.connect(self.choisir_format)
        boite.addWidget(self.formats)
        self.refus = discret()
        self.refus.setWordWrap(True)
        boite.addWidget(self.refus)

        self.rangee_qualite = QWidget()
        rangee = QHBoxLayout(self.rangee_qualite)
        rangee.setContentsMargins(0, 0, 0, 0)
        rangee.setSpacing(10)
        self.qualite = Curseur(1, 100, 1, formats_copie.QUALITE)
        self.qualite.setValue(formats_copie.QUALITE)
        self.qualite.setFixedWidth(260)
        self.qualite.setAccessibleName(textes.QUALITE)
        valeur = Valeur(self.qualite, '100')
        valeur.setText(str(formats_copie.QUALITE))
        self.qualite.valueChanged.connect(lambda v: valeur.setText(str(v)))
        for w in (discret(textes.QUALITE), self.qualite, valeur):
            rangee.addWidget(w)
        rangee.addStretch()
        boite.addWidget(self.rangee_qualite)

        boite.addSpacing(6)
        boite.addWidget(discret(textes.MODIFICATIONS))
        self.c_rotation = case_dialogue(textes.COPIE_ROTATION)
        self.c_rotation.setChecked(pose != DROIT)
        self.c_rotation.setEnabled(pose != DROIT)
        self.c_cadre = None
        if cadre is not None:
            self.c_cadre = case_dialogue()
            self.c_cadre.setChecked(rogner)
        self.c_tons = case_dialogue(textes.COPIE_TONS)    # jamais coché d'avance
        actifs = (reglages.exposition, reglages.contraste, reglages.negatif, reglages.gris)
        possibles = copie.tons_possibles(image)
        self.c_tons.setEnabled(any(actifs) and possibles)
        for w in (self.c_rotation, self.c_cadre, self.c_tons):
            if w is not None:
                boite.addWidget(w)
        if not possibles:
            note = discret(textes.TONS_CONVERTIS if image.origine else textes.TONS_IMPOSSIBLES)
            note.setContentsMargins(26, 0, 0, 0)
            boite.addWidget(note)

        # une image qui ne s'affiche pas ne s'écrit que morceau par morceau
        self.hors = image is parent.vue.hors[parent.vue.actif]
        self.c_rapide = case_dialogue(textes.RAPIDE)
        self.c_rapide.setChecked(self.hors)
        self.c_rapide.setEnabled(not self.hors and copie.rapide_possible(image))
        self.filet = _filet()
        boite.addWidget(self.filet)
        boite.addWidget(self.c_rapide)
        for case in (self.c_rotation, self.c_cadre, self.c_tons, self.c_rapide):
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
        self.format.setWordWrap(True)
        self.attente = discret(textes.METADONNEES_LECTURE)
        self.avertissements, self.erreur = QLabel(), QLabel()
        boite.addWidget(self.format)
        boite.addWidget(self.attente)
        for libelle in (self.avertissements, self.erreur):
            libelle.setObjectName('modifie')
            libelle.setTextFormat(Qt.PlainText)
            libelle.setWordWrap(True)
            boite.addWidget(libelle)

        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = bouton_dialogue(textes.COPIE_ANNULER, self.reject)
        self.valider = bouton_dialogue(textes.COPIE_VALIDER, self.accept)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        boite.addSpacing(6)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.setSizeConstraint(QLayout.SetFixedSize)    # suit les éléments qui paraissent et disparaissent
        dehors.addWidget(fond)
        self._dire()
        self.annuler.setFocus()    # Entrée n'écrit pas sans un choix

    def _dire_cadre(self):
        """Libellé de la case, résumé et copie par morceaux suivent le cadre."""
        rogne = self.c_cadre.isChecked()
        image, pose = self.image, self.choix()[0]
        vu = cadres.tourner(self.cadre, pose, image.largeur, image.hauteur)
        self.c_cadre.setText(textes.COPIE_ROGNER.format(vu.largeur, vu.hauteur))
        self.resume.setText(resume(self.pose, self.reglages, rogne))
        if self.hors:    # un cadre qui tient en mémoire se lit d'un bloc
            oblige = not (rogne and image.tient(self.cadre))
            if oblige or not self.c_rapide.isEnabled():
                self.c_rapide.blockSignals(True)
                self.c_rapide.setChecked(oblige)
                self.c_rapide.setEnabled(not oblige)
                self.c_rapide.blockSignals(False)

    def cadre_choisi(self):
        return self.cadre if self.c_cadre is not None and self.c_cadre.isChecked() else None

    def rapide(self):
        return self.cle == 'tif' and self.c_rapide.isChecked()

    def choisir_format(self, cle):
        self.cle, self._format_choisi = cle, True
        self._dire()

    def _nommer(self):
        """Le nom proposé suit le cadre et le format ; un nom choisi ne change que d'extension."""
        ext = formats_copie.extension(self.cle, self.image.chemin)
        if not self._choisi:
            cle = textes.NOM_ROGNAGE if self.cadre_choisi() else None, ext
            if cle != self._propose:
                self._propose, self.destination = cle, copie.proposer(self.image.chemin, *cle)
        elif formats_copie.du_nom(self.destination) != self.cle:
            self.destination = os.path.splitext(self.destination)[0] + ext

    def _pertes(self):
        """(métadonnées que le format ne reprend pas, cause si elles sont illisibles, lecture en cours)."""
        image = self.image
        if getattr(image, 'calculee', False):
            return [], '', False
        if self._source is None:
            if self._lecture is None:
                # rattaché à la fenêtre : le fil peut finir après le dialogue
                self._lecture = Metadonnees(self.parent(), image.chemin)
                self._lecture.lues.connect(self._recevoir, Qt.QueuedConnection)
                self._lecture.lues.connect(self._lecture.deleteLater, Qt.QueuedConnection)
                self._lecture.lancer()
            return [], '', True
        if self._source is False:
            return [], textes.METADONNEES, False
        icc = self._source.icc or image.profil.octets or None
        rogne = self.cadre_choisi() is not None
        return formats_copie.pertes(self.cle, self._source, image, icc, rogne), '', False

    def _recevoir(self, source):
        self._source = source
        self._dire()

    def _dire(self):
        if self.cadre is not None:
            self._dire_cadre()
        image = self.image
        pose, reglages = self.choix()
        cadre = self.cadre_choisi()
        tons = reglages is not None and reglages != rendu.NEUTRE
        causes = {f: formats_copie.empeche(f, image, pose, cadre, tons) for f in formats_copie.FORMATS}
        if not self._format_choisi:    # celui de l'original s'il peut porter l'image ; rien n'est retenu
            origine = formats_copie.de_l_original(image)
            self.cle = origine if origine and not causes[origine] else 'tif'
        cle = self.cle
        self.formats.montrer(cle, causes)
        groupes = {}
        for f, cause in causes.items():
            if cause:
                groupes.setdefault(cause[0].lower() + cause[1:], []).append(textes.FORMATS[f])
        self.refus.setText('\n'.join(textes.FORMAT_REFUS.format(', '.join(n), c) for c, n in groupes.items()))
        self.refus.setVisible(bool(groupes))
        self._nommer()
        self.fichier.dire(textes.COPIE_FICHIER.format(os.path.basename(self.destination)))
        self.fichier.setToolTip(bulle(self.destination))

        recopie = formats_copie.sans_recompression(cle, image, cadre, tons)
        self.rangee_qualite.setVisible(cle == 'jpg' and not recopie)
        self.filet.setVisible(cle == 'tif')
        self.c_rapide.setVisible(cle == 'tif')

        bits = formats_copie.profondeur(cle, image, tons)
        # les valeurs propres au fichier s'écrivent telles quelles
        profondeur = image.origine.profondeur if image.origine and cle == 'tif' else textes.BITS.format(bits)
        perte = textes.SANS_RECOMPRESSION if recopie else textes.AVEC_PERTE if cle == 'jpg' else textes.SANS_PERTE
        garde = cadre or cadres.Cadre(0, 0, image.largeur, image.hauteur)
        details = [textes.COPIE_FORMAT.format(textes.FORMATS[cle], profondeur, perte),
                   textes.COPIE_DIMENSIONS.format(*cadres.tournees(pose, garde.largeur, garde.hauteur))]
        if image.pages > 1 and not recopie:    # la recopie garde tout le fichier
            details.append(textes.COPIE_PAGE.format(image.pages))
        self.format.setText('   '.join(details))

        avis, illisible, attente = [], '', False
        if not recopie:
            if bits == 8 and not image.origine and image.bits > 8:
                avis.append(textes.REDUITS.format(image.bits))
            if tons:
                avis.append(textes.TONS_8_BITS if bits == 8 else textes.COPIE_RECALCULEES)
            if cle == 'jpg' and formats_copie.de_l_original(image) == 'jpg':
                avis.append(textes.RECOMPRESSE)
            if cle != 'tif' and not causes[cle]:
                pertes, illisible, attente = self._pertes()
                if pertes:
                    avis.append(textes.NON_REPRIS.format(', '.join(pertes)))
        self.avertissements.setText('\n'.join(avis))
        self.avertissements.setVisible(bool(avis))

        cause = causes[cle] or (textes.NOM_PRIS if copie.existe(self.destination) else illisible)
        if not cause and self.rapide() and isinstance(image, zones.HorsMemoire):
            cause = image.empeche_copie(pose, cadre)
        self.erreur.setText(cause)
        self.erreur.setVisible(bool(cause))
        self.attente.setVisible(attente)
        self.valider.setEnabled(not cause and not attente)

    def demander_destination(self):
        filtres = {f: textes.FILTRE_COPIE.format(textes.FORMATS[f], ' '.join('*' + e for e in connues))
                   for f, connues in formats_copie.EXTENSIONS.items()}
        # sans confirmation de remplacement : un nom pris est refusé, jamais remplacé
        d = QFileDialog(self, textes.COPIE, os.path.dirname(self.destination), ';;'.join(filtres.values()))
        d.selectNameFilter(filtres[self.cle])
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
            self.destination, self.cle = copie.nommer(os.path.abspath(chemin), self.cle)
            self._choisi = self._format_choisi = True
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

    def lancer(self, image, destination, pose, reglages, rapide=False, cadre=None, qualite=formats_copie.QUALITE):
        self.annule = threading.Event()
        self.destination = destination
        # pas un fil démon : à la sortie, Python attend qu'il ait retiré son fichier provisoire
        self._fil = threading.Thread(target=self._travailler, args=(image, destination, pose, reglages, self.annule,
                                                                    rapide, cadre, qualite))
        self._fil.start()

    def _travailler(self, image, destination, pose, reglages, annule, rapide, cadre, qualite):
        dit = 0

        def avancer(part):
            nonlocal dit
            if int(part * 100) > dit:
                dit = int(part * 100)
                self.avance.emit(dit)

        try:
            resultat = copie.enregistrer(image, destination, pose, reglages, annule, rapide, avancer, cadre,
                                         qualite)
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
        self.ecriture.lancer(d.image, d.destination, *d.choix(), d.rapide(), d.cadre_choisi(), d.qualite.value())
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
