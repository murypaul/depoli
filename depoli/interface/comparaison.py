"""Éléments de la comparaison : étiquette sous chaque vue, ligne du rideau."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import bouton, flottant


class Etiquette(QWidget):
    """Sous une vue comparée : nom de l'image (un clic active le côté) et « Changer… »."""

    def __init__(self, parent, activer, changer):
        super().__init__(parent)
        self.setObjectName('etiquette')
        flottant(self)
        self.nom = bouton('', activer, nom='petit', accessible=textes.FICHIER)
        self.changer = bouton(textes.CHANGER, changer, nom='petit')
        boite = QHBoxLayout(self)
        boite.setContentsMargins(4, 1, 4, 1)
        boite.setSpacing(2)
        boite.addWidget(self.nom)
        boite.addWidget(self.changer)
        self.complet, self._actif = '', None
        self.hide()

    def dire(self, nom, actif, largeur):
        """`largeur` : place disponible ; le nom est abrégé par le milieu."""
        self.complet = nom
        if actif != self._actif:
            self._actif = actif
            self.setProperty('actif', actif)
            self.style().unpolish(self)
            self.style().polish(self)
        place = largeur - self.changer.sizeHint().width() - 34
        self.nom.setText(self.nom.fontMetrics().elidedText(nom, Qt.ElideMiddle, max(place, 24)))
        self.nom.setAccessibleName(nom)
        self.nom.setToolTip(nom if self.nom.text() != nom else '')
        self.layout().activate()
        self.resize(self.sizeHint())


class Rideau(QWidget):
    """Ligne de partage : se tire à la souris, ou aux flèches quand elle a le clavier."""

    tire = Signal(float)    # place voulue, en part de la largeur de la vue
    LARGEUR, PAS = 22, .02

    def __init__(self, vue):
        super().__init__(vue)
        self.vue = vue
        self.setCursor(Qt.SizeHorCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_NoMousePropagation)
        self.setAccessibleName(textes.RIDEAU)
        self.hide()

    def placer(self, x):
        """`x` : abscisse de la ligne dans la vue, en pixels logiques."""
        self.setGeometry(round(x - self.LARGEUR / 2), 0, self.LARGEUR, self.vue.height())
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        milieu, haut = self.width() / 2, 34    # poignée en haut : le point visé au 1:1 est au centre
        p.fillRect(QRectF(milieu - 1, 0, 2, self.height()), QColor('#ededed'))
        p.setBrush(QColor('#ededed'))
        p.drawRoundedRect(QRectF(milieu - 7, haut - 18, 14, 36), 7, 7)
        if self.hasFocus():
            p.setBrush(QColor('#262626'))
            p.drawRoundedRect(QRectF(milieu - 3, haut - 12, 6, 24), 3, 3)

    def mousePressEvent(self, e):
        e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.tire.emit(self.vue.mapFromGlobal(e.globalPosition()).x() / self.vue.width())

    def keyPressEvent(self, e):
        sens = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key())
        if sens is None:
            super().keyPressEvent(e)
        else:
            self.tire.emit(self.vue.coupure + sens * self.PAS)
