"""Dialogue « Enregistrer une copie », fil d'écriture et avis. Aucune écriture ici : voir copie.py."""
import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from depoli import copie, textes
from depoli.panneaux import Nom
from depoli.segments import Annule

DUREE_AVIS = 4000    # ms


def resume(pose, reglages):
    """Aides actives, en une phrase."""
    parties = [textes.ROTATIONS[pose]] if pose != copie.DROIT else []
    r = reglages
    if r.exposition:
        parties.append(textes.RESUME_EXPOSITION.format(textes.IL.format(f'{r.exposition:+.1f}'.replace('.', ','))))
    if r.contraste:
        parties.append(textes.RESUME_CONTRASTE.format(r.contraste))
    if r.negatif:
        parties.append(textes.RESUME_NEGATIF)
    if r.gris:
        parties.append(textes.RESUME_GRIS)
    texte = ', '.join(parties) or textes.SANS_MODIFICATION
    return texte[0].upper() + texte[1:]


def _bouton(texte, action):
    b = QPushButton(texte)
    b.setObjectName('plein_texte')
    b.setAccessibleName(texte)
    b.setAutoDefault(True)
    b.clicked.connect(lambda _=False: action())
    return b


class Dialogue(QDialog):
    """Ce qui sera écrit, et où. `image`, `pose`, `reglages` : l'état au moment de l'ouverture."""

    def __init__(self, parent, image, pose, reglages):
        super().__init__(parent)
        self.image, self.pose, self.reglages = image, pose, reglages
        self.destination = copie.proposer(image.chemin)
        self.setWindowTitle(textes.COPIE)
        self.setModal(True)
        cadre = QFrame()
        cadre.setObjectName('dialogue')
        boite = QVBoxLayout(cadre)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(10)
        titre = QLabel(textes.COPIE)
        titre.setStyleSheet('font-size: 16px; font-weight: 600;')
        self.resume = QLabel(resume(pose, reglages))
        self.resume.setObjectName('discret')
        self.resume.setWordWrap(True)
        boite.addWidget(titre)
        boite.addWidget(self.resume)
        if getattr(image, 'calculee', False):
            self.calcule = QLabel(textes.COPIE_RTI.format(textes.RENDUS[image.cle[1]].lower()))
            self.calcule.setObjectName('discret')
            boite.addWidget(self.calcule)

        self.c_rotation = QCheckBox(textes.COPIE_ROTATION)
        self.c_rotation.setChecked(pose != copie.DROIT)
        self.c_rotation.setEnabled(pose != copie.DROIT)
        self.c_tons = QCheckBox(textes.COPIE_TONS)    # jamais coché d'avance
        actifs = (reglages.exposition, reglages.contraste, reglages.negatif, reglages.gris)
        possibles = copie.tons_possibles(image)
        self.c_tons.setEnabled(any(actifs) and possibles)
        note = QLabel(textes.COPIE_RECALCULEES if possibles else textes.TONS_IMPOSSIBLES)
        note.setObjectName('discret')
        note.setContentsMargins(26, 0, 0, 0)
        for case in (self.c_rotation, self.c_tons):
            palette = case.palette()    # coche claire sur fond sombre, comme le reste de l'interface
            palette.setColor(QPalette.Base, QColor('#1e1e1e'))
            palette.setColor(QPalette.Text, QColor('#ededed'))
            case.setPalette(palette)
        for w in (self.c_rotation, self.c_tons, note):
            boite.addWidget(w)

        ligne = QHBoxLayout()
        self.fichier = Nom()
        self.changer = _bouton(textes.COPIE_CHANGER, self.choisir)
        ligne.addWidget(self.fichier, 1)
        ligne.addWidget(self.changer)
        boite.addSpacing(6)
        boite.addLayout(ligne)
        details = [textes.COPIE_FORMAT.format(image.bits)]
        if image.pages > 1:
            details.append(textes.COPIE_PAGE.format(image.pages))
        self.format = QLabel('   '.join(details))
        self.format.setObjectName('discret')
        self.erreur = QLabel()
        self.erreur.setObjectName('modifie')
        boite.addWidget(self.format)
        boite.addWidget(self.erreur)

        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = _bouton(textes.COPIE_ANNULER, self.reject)
        self.valider = _bouton(textes.COPIE_VALIDER, self.accept)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.addWidget(cadre)
        self.setMinimumWidth(520)
        self._dire()
        self.annuler.setFocus()    # Entrée n'écrit pas sans un choix

    def _dire(self):
        self.fichier.dire(textes.COPIE_FICHIER.format(os.path.basename(self.destination)))
        self.fichier.setToolTip(self.destination)
        pris = copie.existe(self.destination)
        self.erreur.setText(textes.NOM_PRIS if pris else '')
        self.erreur.setVisible(pris)
        self.valider.setEnabled(not pris)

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
            self._dire()

    def choix(self):
        """(pose, réglages) à écrire."""
        return (self.pose if self.c_rotation.isChecked() else copie.DROIT,
                self.reglages if self.c_tons.isChecked() else None)


class Ecriture(QObject):
    """Un enregistrement, hors du fil de l'interface."""

    fini = Signal(object)    # chemin écrit, Echec, ou None après annulation

    def __init__(self):
        super().__init__()
        self._fil = None
        self.annule = threading.Event()
        self.destination = ''

    def occupe(self):
        return self._fil is not None

    def lancer(self, image, destination, pose, reglages):
        self.annule = threading.Event()
        self.destination = destination
        # pas un fil démon : à la sortie, Python attend qu'il ait retiré son fichier provisoire
        self._fil = threading.Thread(target=self._travailler, args=(image, destination, pose, reglages, self.annule))
        self._fil.start()

    def _travailler(self, image, destination, pose, reglages, annule):
        try:
            resultat = copie.enregistrer(image, destination, pose, reglages, annule)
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
        self.setAttribute(Qt.WA_StyledBackground)
        self.setAttribute(Qt.WA_NoMousePropagation)
        self.setCursor(Qt.ArrowCursor)
        self.texte = QLabel()
        self.annuler = QPushButton(textes.COPIE_ANNULER)
        self.fermer = QPushButton(textes.FERMER)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(12, 3, 4, 3)
        boite.addWidget(self.texte)
        for b, action in ((self.annuler, annuler), (self.fermer, self.hide)):
            b.setFocusPolicy(Qt.TabFocus)
            b.setAccessibleName(b.text())
            b.clicked.connect(lambda _=False, f=action: f())
            boite.addWidget(b)
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.timeout.connect(self.hide)
        self.hide()

    def dire(self, texte, en_cours=False, bref=False):
        self.minuterie.stop()
        self.texte.setText(texte)
        self.annuler.setVisible(en_cours)
        self.fermer.setVisible(not en_cours and not bref)
        self.layout().setContentsMargins(12, 3, 4 if en_cours or not bref else 12, 3 if en_cours or not bref else 8)
        self.show()
        self.raise_()
        if bref:
            self.minuterie.start(DUREE_AVIS)
