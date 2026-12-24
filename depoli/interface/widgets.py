"""Éléments communs : boutons, libellé abrégé, curseur, rangée."""
import html

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QStyle, QWidget

from depoli import textes
from depoli.interface.pictogrammes import icone


def bouton(texte, action=None, *, infobulle='', nom='', dessin=None, coche=False, accessible=None, focus=Qt.TabFocus):
    """accessible : nom pour les lecteurs d'écran, à défaut le texte puis l'infobulle. focus None : celui de Qt."""
    b = QPushButton(texte)
    if nom:
        b.setObjectName(nom)
    if dessin:
        b.setIcon(icone(dessin))
        b.setIconSize(QSize(19, 19))
    if infobulle:
        b.setToolTip(infobulle)
    b.setAccessibleName(accessible or texte or infobulle)
    b.setCheckable(coche)
    if focus is not None:
        b.setFocusPolicy(focus)
    if action is not None:
        b.clicked.connect(lambda _=False: action())
    return b


def titre(texte):
    libelle = QLabel(texte)
    libelle.setStyleSheet('font-size: 16px; font-weight: 600;')
    return libelle


def bouton_dialogue(texte, action):
    """Bouton d'un dialogue : Entrée l'actionne quand il a le clavier."""
    b = bouton(texte, action, nom='plein_texte', focus=None)
    b.setAutoDefault(True)
    return b


def case_dialogue(texte=''):
    """Case à coche claire sur fond sombre, comme le reste de l'interface."""
    case = QCheckBox(texte)
    palette = case.palette()
    palette.setColor(QPalette.Base, QColor('#1e1e1e'))
    palette.setColor(QPalette.Text, QColor('#ededed'))
    case.setPalette(palette)
    return case


def bulle(texte):
    """Infobulle d'un nom de fichier ou d'une métadonnée : ses balises éventuelles ne sont pas interprétées."""
    return f'<qt>{html.escape(texte)}</qt>' if '<' in texte else texte


def discret(texte=''):
    """Libellé en gris plus léger."""
    libelle = QLabel(texte)
    libelle.setObjectName('discret')
    libelle.setTextFormat(Qt.PlainText)    # peut nommer un fichier
    return libelle


def flottant(widget):
    """Élément posé sur l'image : fond dessiné, et un clic ou la molette n'atteignent pas l'image."""
    widget.setAttribute(Qt.WA_StyledBackground)
    widget.setAttribute(Qt.WA_NoMousePropagation)
    widget.setCursor(Qt.ArrowCursor)


def groupe(*widgets, ecart=4):
    w = QWidget()
    boite = QHBoxLayout(w)
    boite.setContentsMargins(0, 0, 0, 0)
    boite.setSpacing(ecart)
    for x in widgets:
        boite.addWidget(x)
    return w


class Nom(QLabel):
    """Libellé abrégé quand la place manque."""

    def __init__(self):
        super().__init__()
        self.complet = ''
        self.setTextFormat(Qt.PlainText)
        self.setMinimumWidth(1)

    def dire(self, texte):
        self.complet = texte
        self.updateGeometry()
        self._abreger()

    def sizeHint(self):
        taille = super().sizeHint()
        taille.setWidth(self.fontMetrics().horizontalAdvance(self.complet) + 8)
        return taille

    def resizeEvent(self, e):
        self._abreger()

    def _abreger(self):
        self.setText(self.fontMetrics().elidedText(self.complet, Qt.ElideMiddle, max(self.width() - 2, 0)))


class Curseur(QSlider):
    """Curseur par crans ; le clic place, le double-clic remet la valeur de repos."""

    def __init__(self, mini, maxi, cran, repos=0):
        super().__init__(Qt.Horizontal)
        self.cran, self.repos = cran, repos
        self.setRange(mini, maxi)
        self.setSingleStep(cran)
        self.setPageStep(cran * 5)
        self.setFixedWidth(100)
        self.setFocusPolicy(Qt.TabFocus)
        self._tenu = False

    def _placer(self, x):
        marge = 7    # demi-poignée
        v = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(x) - marge, self.width() - 2 * marge)
        self.setValue(round(v / self.cran) * self.cran)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._tenu = True
            self._placer(e.position().x())

    def mouseMoveEvent(self, e):
        if self._tenu:
            self._placer(e.position().x())

    def mouseReleaseEvent(self, e):
        self._tenu = False

    def remettre(self):
        """Valeur de repos."""
        if self.value() != self.repos:
            self.setValue(self.repos)
        else:    # déjà au repos : le signaler, l'autre image d'une comparaison liée peut ne pas y être
            self.valueChanged.emit(self.repos)

    def mouseDoubleClickEvent(self, e):
        self._tenu = False
        self.remettre()


class Valeur(QLabel):
    """Valeur d'un curseur ; un clic remet celle de repos."""

    def __init__(self, curseur, modele):
        super().__init__()
        self.curseur = curseur
        self.setMinimumWidth(self.fontMetrics().horizontalAdvance(modele))
        self.setAttribute(Qt.WA_Hover)
        self.setObjectName('valeur')
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(textes.REMETTRE.format(curseur.repos))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.curseur.remettre()
