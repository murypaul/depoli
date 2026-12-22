"""Lumière d'un RTI : disque qui la place, et choix du rendu."""
import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import Curseur, bouton
from depoli.lecture import rti


class Disque(QWidget):
    """La lumière vue de face : centre de face, bord rasant. Verre dépoli quadrillé, éclairé de ce côté."""

    tire = Signal(float, float)    # x vers la droite, y vers le haut ; le disque a un rayon de 1
    COTE, PAS = 104, .05

    def __init__(self):
        super().__init__()
        self.x = self.y = 0.0
        self.setFixedSize(self.COTE, self.COTE)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip(textes.LUMIERE_BULLE)
        self.setAccessibleName(textes.LUMIERE)

    def placer(self, x, y):
        self.x, self.y = x, y
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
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
        bord = QPainterPath()
        bord.addEllipse(centre, r, r)
        p.save()
        p.setClipPath(bord)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        for i in range(-3, 4):
            d = milieu + i * r / 3.5
            p.drawLine(QPointF(d, 0), QPointF(d, self.COTE))
            p.drawLine(QPointF(0, d), QPointF(self.COTE, d))
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor('#d0d0d0' if self.hasFocus() else '#6e6e6e'), 2 if self.hasFocus() else 1))
        p.drawEllipse(centre, r, r)
        p.setPen(QPen(QColor('#1a1a1a'), 2))
        p.setBrush(QColor('#ffffff'))
        p.drawEllipse(point, 5.5, 5.5)

    def _viser(self, pos):
        r = self.COTE / 2 - 7
        x, y = (pos.x() - self.COTE / 2) / r, (self.COTE / 2 - pos.y()) / r
        n = math.hypot(x, y)
        self.tire.emit(x / n, y / n) if n > 1 else self.tire.emit(x, y)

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
            self.tire.emit(self.x + pas[0] * self.PAS, self.y + pas[1] * self.PAS)


class Lampe(QWidget):
    """Sur l'image, pour un RTI : disque de lumière et choix du rendu."""

    def __init__(self, vue):
        super().__init__(vue)
        self.setObjectName('puce')
        self.disque = Disque()
        self.disque.tire.connect(vue.eclairer)
        self.boutons = {}
        boite = QVBoxLayout(self)
        boite.setContentsMargins(6, 6, 6, 6)
        boite.setSpacing(2)
        boite.addWidget(self.disque, 0, Qt.AlignHCenter)
        for cle in rti.RENDUS:
            b = bouton(textes.RENDUS[cle], lambda c=cle: vue.choisir_rendu(c), coche=True)
            self.boutons[cle] = b
            boite.addWidget(b)
        self.force = Curseur(0, 100, 5)
        self.force.setAccessibleName(textes.FORCE)
        self.force.setToolTip(textes.FORCE)
        self.force.valueChanged.connect(lambda v: vue.doser(v / 100))
        boite.addWidget(self.force, 0, Qt.AlignHCenter)
        self.liee = bouton(textes.LIEE, lambda: vue.lier(not vue.liee), coche=True)
        boite.addWidget(self.liee)
        self.hide()



    def montrer(self, vue):
        k = vue.cote_lumiere
        self.disque.placer(*vue.direction(k))
        for cle, b in self.boutons.items():
            b.setChecked(vue.rendus[k] == cle)
        self.force.blockSignals(True)
        self.force.setValue(round(vue.force[k] * 100))
        self.force.blockSignals(False)
        self.force.setVisible(vue.rendus[k] == rti.REFLETS)
        self.liee.setVisible(bool(vue.mode))
        self.liee.setChecked(vue.liee)
        self.adjustSize()
