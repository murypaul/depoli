"""Lumière d'un RTI : disque et curseurs qui la placent, et choix du rendu."""
import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import Curseur, Valeur, bouton, discret, groupe
from depoli.lecture import rti


def vers_disque(x, y):
    """Place sur le disque de la direction (x, y) : du centre au bord, la hauteur baisse régulièrement de 90° à 0°."""
    n = min(math.hypot(x, y), 1.0)
    k = math.asin(n) / (math.pi / 2) / n if n else 0.0
    return x * k, y * k


def depuis_disque(x, y):
    """Direction de la lumière pour une place sur le disque, ramenée au bord si elle en sort."""
    n = math.hypot(x, y)
    k = math.sin(min(n, 1.0) * math.pi / 2) / n if n else 0.0
    return x * k, y * k


def angles(x, y):
    """(azimut depuis le haut, sens horaire ; hauteur sur le plan de l'image), en degrés."""
    return math.degrees(math.atan2(x, y)) % 360, math.degrees(math.acos(min(math.hypot(x, y), 1.0)))


class Disque(QWidget):
    """La lumière : centre de face, bord rasant. Verre dépoli quadrillé, éclairé de ce côté."""

    tire = Signal(float, float)    # direction : x vers la droite, y vers le haut
    COTE, PAS = 160, 1 / 45    # une flèche : 2° de hauteur

    def __init__(self):
        super().__init__()
        self.x = self.y = 0.0    # place sur le disque, de rayon 1
        self.setFixedSize(self.COTE, self.COTE)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip(textes.LUMIERE_BULLE)
        self.setAccessibleName(textes.LUMIERE)

    def placer(self, x, y):
        self.x, self.y = vers_disque(x, y)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        milieu = self.COTE / 2
        r = milieu - 7
        centre = QPointF(milieu, milieu)
        point = QPointF(milieu + self.x * r, milieu - self.y * r)
        lueur = QRadialGradient(point, r * 1.5)
        lueur.setColorAt(0, QColor('#c4c4c4'))
        lueur.setColorAt(1, QColor('#2e2e2e'))
        p.setPen(Qt.NoPen)
        p.setBrush(lueur)
        p.drawEllipse(centre, r, r)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        for i in range(-3, 4):
            d = i * r / 3.5
            demi = math.sqrt(r * r - d * d)    # corde
            p.drawLine(QPointF(milieu + d, milieu - demi), QPointF(milieu + d, milieu + demi))
            p.drawLine(QPointF(milieu - demi, milieu + d), QPointF(milieu + demi, milieu + d))
        p.setRenderHint(QPainter.Antialiasing)    # le cercle couvre le bord de la lueur et les bouts des cordes
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor('#d0d0d0' if self.hasFocus() else '#6e6e6e'), 2 if self.hasFocus() else 1))
        p.drawEllipse(centre, r, r)
        p.setPen(QPen(QColor('#1a1a1a'), 2))
        p.setBrush(QColor('#ffffff'))
        p.drawEllipse(point, 5.5, 5.5)

    def _viser(self, pos):
        r = self.COTE / 2 - 7
        self.tire.emit(*depuis_disque((pos.x() - self.COTE / 2) / r, (self.COTE / 2 - pos.y()) / r))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._viser(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._viser(e.position())

    def mouseDoubleClickEvent(self, e):
        self.tire.emit(0.0, 0.0)

    def keyPressEvent(self, e):
        pas = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}.get(e.key())
        if pas is None:
            super().keyPressEvent(e)
        else:
            self.tire.emit(*depuis_disque(self.x + pas[0] * self.PAS, self.y + pas[1] * self.PAS))


class Lampe(QWidget):
    """Sur l'image, pour un RTI : disque de lumière, curseurs au degré près et choix du rendu."""

    def __init__(self, vue):
        super().__init__(vue)
        self.setObjectName('puce')
        self.vue = vue
        self.disque = Disque()
        self.disque.tire.connect(vue.eclairer)
        self.boutons = {}
        boite = QVBoxLayout(self)
        boite.setContentsMargins(6, 6, 6, 6)
        boite.setSpacing(2)
        boite.addWidget(self.disque, 0, Qt.AlignHCenter)
        self.azimut, self.hauteur = Curseur(0, 359, 1), Curseur(0, 90, 1, repos=90)
        self.v_azimut, self.v_hauteur = Valeur(self.azimut, '359°'), Valeur(self.hauteur, '359°')
        grille = QGridLayout()
        grille.setContentsMargins(2, 0, 2, 4)
        grille.setVerticalSpacing(2)
        for rang, (nom, curseur, valeur) in enumerate(((textes.AZIMUT, self.azimut, self.v_azimut),
                                                       (textes.HAUTEUR, self.hauteur, self.v_hauteur))):
            curseur.setAccessibleName(nom)
            curseur.valueChanged.connect(self._orienter)
            curseur.setMaximumWidth(400)    # toute la largeur du panneau
            valeur.setAlignment(Qt.AlignRight)
            # taille fixe : pas de remise en page à chaque pas de la lumière
            valeur.setFixedSize(valeur.fontMetrics().horizontalAdvance('359°') + 4, valeur.sizeHint().height())
            grille.addWidget(discret(nom), 2 * rang, 0)
            grille.addWidget(valeur, 2 * rang, 1, Qt.AlignRight)
            grille.addWidget(curseur, 2 * rang + 1, 0, 1, 2)
        boite.addLayout(grille)
        for cle in rti.RENDUS:
            b = bouton(textes.RENDUS[cle], lambda c=cle: vue.choisir_rendu(c), coche=True)
            self.boutons[cle] = b
        boite.addWidget(groupe(*self.boutons.values(), ecart=2), 0, Qt.AlignHCenter)
        self.force = Curseur(0, 100, 5)
        self.force.setAccessibleName(textes.FORCE)
        self.force.setToolTip(textes.FORCE)
        self.force.valueChanged.connect(lambda v: vue.doser(v / 100))
        boite.addWidget(self.force, 0, Qt.AlignHCenter)
        self.hide()

    def _orienter(self):
        """Lumière d'après les curseurs. De face, l'azimut n'a pas d'effet : le curseur le garde pour la suite."""
        azimut = math.radians(self.azimut.value())
        n = math.sin(math.radians(90 - self.hauteur.value()))    # 0 exactement, de face
        self.v_azimut.setText(textes.DEGRES.format(self.azimut.value()))
        self.vue.eclairer(n * math.sin(azimut), n * math.cos(azimut))

    def montrer(self, vue):
        k = vue.cote_lumiere
        a = vue.aides[k]
        x, y = vue.direction(k)
        self.disque.placer(x, y)
        azimut, hauteur = (round(v) for v in angles(x, y))
        if hauteur == 90:
            azimut = self.azimut.value()
        for curseur, etiquette, v in ((self.azimut, self.v_azimut, azimut % 360),
                                      (self.hauteur, self.v_hauteur, hauteur)):
            curseur.blockSignals(True)
            curseur.setValue(v)
            curseur.blockSignals(False)
            etiquette.setText(textes.DEGRES.format(v))
        for cle, b in self.boutons.items():
            b.setChecked(a.rendu_rti == cle)
        self.force.blockSignals(True)
        self.force.setValue(round(a.force * 100))
        self.force.blockSignals(False)
        self.force.setVisible(a.rendu_rti == rti.REFLETS)
