"""Liste des raccourcis (F1)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import bouton, discret, titre


class Aide(QWidget):
    """Voile et liste des raccourcis, par-dessus la fenêtre."""

    def __init__(self, parent):
        super().__init__(parent)
        cadre = QFrame()
        cadre.setObjectName('dialogue')
        cadre.setAccessibleName(textes.RACCOURCIS)
        grille = QGridLayout()
        grille.setHorizontalSpacing(14)
        grille.setVerticalSpacing(7)
        rangees = (len(textes.TOUCHES) + 1) // 2
        for i, (action, touche) in enumerate(textes.TOUCHES):
            colonne = 3 * (i // rangees)
            libelle = QLabel(action)
            valeur = discret(touche)
            grille.addWidget(libelle, i % rangees, colonne)
            grille.addWidget(valeur, i % rangees, colonne + 1, Qt.AlignRight)
        grille.setColumnMinimumWidth(2, 14)
        self.fermer = bouton(textes.FERMER, self.hide, nom='plein_texte', focus=None)
        boite = QVBoxLayout(cadre)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(12)
        boite.addWidget(titre(textes.RACCOURCIS))
        boite.addLayout(grille)
        boite.addWidget(self.fermer, 0, Qt.AlignRight)
        dehors = QVBoxLayout(self)
        dehors.addWidget(cadre, 0, Qt.AlignCenter)
        self.hide()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 153))

    def mousePressEvent(self, e):
        e.accept()    # rien ne passe à l'image
