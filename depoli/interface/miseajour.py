"""Fenêtre « Mise à jour », ouverte par le menu « ? ». Le réseau et l'installation sont hors de son fil."""
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QTextBlockFormat, QTextCursor, QTextDocument, QTextFormat
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QTextEdit, QVBoxLayout

import depoli
from depoli import miseajour, textes
from depoli.interface import bureau
from depoli.interface.widgets import bouton, discret, titre
from depoli.lecture.erreurs import Annule


class Notes(QTextEdit):
    """Notes de version mises en forme (Markdown). Elles viennent du réseau : le HTML s'affiche tel quel, aucune
    image n'est chargée et les liens ne s'ouvrent pas."""

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)

    def loadResource(self, genre, adresse):
        vide = QImage(1, 1, QImage.Format_ARGB32)    # sans réponse, Qt lirait lui-même un fichier local
        vide.fill(0)
        return vide

    def montrer(self, texte):
        document = self.document()
        document.setIndentWidth(20)
        document.setDocumentMargin(10)
        document.setMarkdown(texte, QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                             | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        bloc = document.begin()
        while bloc.isValid():
            curseur, forme = QTextCursor(bloc), QTextBlockFormat()
            if bloc.blockFormat().headingLevel():
                curseur.select(QTextCursor.BlockUnderCursor)
                lettres = curseur.charFormat()
                lettres.setProperty(QTextFormat.FontSizeAdjustment, 1)    # discret, quel que soit le niveau
                curseur.setCharFormat(lettres)
            forme.setTopMargin(10 if bloc.blockFormat().headingLevel() and bloc.position() else 0)
            forme.setBottomMargin(6)
            curseur.mergeBlockFormat(forme)
            bloc = bloc.next()
        self.moveCursor(QTextCursor.Start)


class MiseAJour(QDialog):
    """phase : repos, recherche, connue, telechargement, installation, faite, echec."""

    recu = Signal(int, str, object)    # essai, genre, valeur

    def __init__(self, parent, o=None):
        super().__init__(parent)
        self.setWindowTitle(textes.MAJ_TITRE)
        self.ouvreur = o    # transport injecté par les tests
        self.phase, self.version, self.fil = 'repos', None, None
        self.annule = threading.Event()
        self._essai = 0
        self.recu.connect(self._recevoir, Qt.QueuedConnection)

        cadre = QFrame()
        cadre.setObjectName('dialogue')
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.notes = Notes()
        self.notes.setMinimumHeight(180)
        self.adresse = discret()
        self.adresse.setTextFormat(Qt.PlainText)
        self.adresse.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.action = bouton('', self._agir, nom='plein_texte', focus=None)
        self.fermer = bouton(textes.FERMER, self.reject, nom='plein_texte', focus=None)
        boite = QVBoxLayout(cadre)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(12)
        for w in (titre(textes.MAJ_TITRE), self.message, self.notes, self.adresse):
            boite.addWidget(w)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self.action)
        actions.addWidget(self.fermer)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.addWidget(cadre)
        self.setMinimumWidth(520)

    def montrer(self):
        """Nouvelle recherche, sauf si une mise à jour est en cours ou faite."""
        if self.phase not in ('telechargement', 'installation', 'faite'):
            self.rechercher()
        self.show()
        self.raise_()
        self.activateWindow()

    def _envoyer(self, essai, genre, valeur=None):
        try:
            self.recu.emit(essai, genre, valeur)
        except RuntimeError:    # la fenêtre n'existe plus
            pass

    def _lancer(self, travail, daemon):
        self._essai += 1
        essai = self._essai

        def executer():
            try:
                travail(essai)
            except Annule:
                self._envoyer(essai, 'annule')
            except miseajour.Echec as e:
                self._envoyer(essai, 'echec', str(e))
            except Exception as e:    # rien ne doit rester « en cours »
                self._envoyer(essai, 'echec', f'{type(e).__name__} : {e}'[:200])

        self.fil = threading.Thread(target=executer, daemon=daemon)
        self.fil.start()

    def rechercher(self):
        self.version = None
        self._dire('recherche', textes.MAJ_RECHERCHE)
        self._lancer(lambda essai: self._envoyer(essai, 'version', miseajour.rechercher(self.ouvreur)), daemon=True)

    def mettre_a_jour(self):
        self.annule = annule = threading.Event()
        version, app = self.version, miseajour.installation()
        self._dire('telechargement', textes.MAJ_TELECHARGEMENT.format(0))

        def travail(essai):
            dernier = [0]

            def avance(part):
                if part != dernier[0]:
                    dernier[0] = part
                    self._envoyer(essai, 'avance', part)

            miseajour.mettre_a_jour(version, app, avance, lambda: self._envoyer(essai, 'installation'), annule,
                                    self.ouvreur)
            self._envoyer(essai, 'faite')

        # pas un fil démon : à la sortie, Python attend la fin de l'installation et le retrait du téléchargement
        self._lancer(travail, daemon=False)

    def _agir(self):
        if self.phase == 'telechargement':
            self.annule.set()
        elif miseajour.installation() is None:
            bureau.ouvrir_adresse(self.version.page)
        else:
            self.mettre_a_jour()

    def _recevoir(self, essai, genre, valeur):
        if essai != self._essai:
            return
        if genre == 'version':
            self.version = valeur
            self._proposer()
        elif genre == 'avance' and self.phase == 'telechargement':
            self.message.setText(textes.MAJ_TELECHARGEMENT.format(valeur))
        elif genre == 'installation':
            self._dire('installation', textes.MAJ_INSTALLATION)
        elif genre == 'faite':
            self._dire('faite', textes.MAJ_FAITE.format(self.version.numero))
        elif genre == 'annule':
            self._proposer()
        elif genre == 'echec':
            installait = self.phase in ('telechargement', 'installation')
            self._dire('echec', textes.MAJ_ECHEC.format(valeur) if installait else valeur)

    def _proposer(self):
        v = self.version
        if not miseajour.plus_recente(v):
            self._dire('connue', textes.MAJ_A_JOUR.format(depoli.__version__))
            return
        clone = miseajour.installation() is None
        self._dire('connue', textes.MAJ_DISPONIBLE.format(v.numero, depoli.__version__))
        self.notes.montrer(v.notes)
        self.notes.setVisible(bool(v.notes))
        self.adresse.setText(v.page)
        self.adresse.setVisible(clone)
        self.action.setText(textes.MAJ_PAGE if clone else textes.MAJ_BOUTON)
        self.action.show()
        self.adjustSize()

    def _dire(self, phase, message):
        self.phase = phase
        self.message.setText(message)
        self.notes.hide()
        self.adresse.hide()
        self.action.setVisible(phase == 'telechargement')
        if phase == 'telechargement':
            self.action.setText(textes.COPIE_ANNULER)
        self.adjustSize()

    def abandonner(self):
        """Fermeture : la recherche est oubliée, le téléchargement annulé ; une installation se termine."""
        if self.phase == 'recherche':
            self._essai += 1
            self.phase = 'repos'
        self.annule.set()

    def reject(self):
        self.abandonner()
        super().reject()
