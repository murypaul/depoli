"""Écran sans image, et zones de dépôt d'un fichier glissé."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import bouton
from depoli.lecture.dossier import nom


class Accueil(QWidget):
    """Sans image : le verre quadrillé."""

    def __init__(self, ouvrir, ouvrir_aide):
        super().__init__()
        self.b_aide = bouton('?', lambda: ouvrir_aide(self.b_aide), infobulle=textes.AIDE, accessible=textes.AIDE)
        self.bouton = bouton(textes.OUVRIR_BOUTON, ouvrir, nom='plein_texte', accessible=textes.OUVRIR, focus=None)
        titre = QLabel(textes.DEPOSER)
        titre.setStyleSheet('font-size: 28px; font-weight: 500;')
        boite = QVBoxLayout(self)
        boite.addWidget(self.b_aide, 0, Qt.AlignRight)
        boite.addStretch()
        boite.addWidget(titre, 0, Qt.AlignHCenter)
        boite.addSpacing(16)
        boite.addWidget(self.bouton, 0, Qt.AlignHCenter)
        boite.addStretch()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#1e1e1e'))
        L = min(760, self.width() - 48, (self.height() - 48) * 1.5)
        if L <= 0:
            return
        H = L / 1.5
        r = QRectF((self.width() - L) / 2, (self.height() - H) / 2, L, H)
        c, x, y, b, d = L * 34 / 600, r.left(), r.top(), r.right(), r.bottom()
        octogone = QPainterPath()
        octogone.moveTo(x + c, y)
        for px, py in ((b - c, y), (b, y + c), (b, d - c), (b - c, d), (x + c, d), (x, d - c), (x, y + c)):
            octogone.lineTo(px, py)
        octogone.closeSubpath()
        p.setRenderHint(QPainter.Antialiasing)
        lumiere = QRadialGradient(r.center().x(), y + H * .42, L * .6)
        lumiere.setColorAt(0, QColor(255, 255, 255, 41))
        lumiere.setColorAt(1, QColor(255, 255, 255, 10))
        p.fillPath(octogone, lumiere)
        p.setPen(QPen(QColor(168, 168, 168, 41), 1))
        p.setClipPath(octogone)
        pas = L / 12
        for i in range(1, 12):
            p.drawLine(QPointF(x + i * pas, y), QPointF(x + i * pas, d))
        v = y + (H / 2) % pas
        while v < d:
            p.drawLine(QPointF(x, v), QPointF(b, v))
            v += pas
        p.setClipping(False)
        p.setPen(QPen(QColor('#a8a8a8'), 1.2))
        p.drawPath(octogone)


class Depot(QWidget):
    """Zones de dépôt pendant un glisser."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(0, 0, 0, 0)
        boite.setSpacing(10)
        self.zones = [QLabel(), QLabel()]
        for z in self.zones:
            z.setAlignment(Qt.AlignCenter)
            z.setWordWrap(True)
            boite.addWidget(z, 1)
        self.hide()

    def montrer(self, textes_zones, visee):
        for k, z in enumerate(self.zones):
            z.setVisible(k < len(textes_zones))
            if k >= len(textes_zones):
                continue
            z.setText(textes_zones[k])
            trait, fond = (('solid #ededed', 'rgba(56, 56, 56, 217)') if k == visee
                           else ('dashed #a8a8a8', 'rgba(38, 38, 38, 190)'))
            z.setStyleSheet(f'background: {fond}; border: 2px {trait}; border-radius: 14px; font-size: 22px;'
                            'padding: 12px;')
        self.show()
        self.raise_()

    @staticmethod
    def propositions(n, chemins, courant, compare):
        """Textes des zones proposées pour `n` fichiers : une, ou la moitié gauche puis la droite."""
        if n == 2:
            return [textes.COMPARER_DEUX]
        if n > 2 or courant is None:
            return [textes.OUVRIR]
        if compare:
            return [textes.REMPLACER.format(nom(c)) for c in chemins]
        return [textes.OUVRIR, textes.COMPARER]
