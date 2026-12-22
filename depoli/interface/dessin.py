"""Ce qui se trace par-dessus les pixels : grille et message."""
from PySide6.QtCore import QLineF, Qt
from PySide6.QtGui import QColor, QPainter, QPen


def grille(p, xs, ys, zone, facteur, decalage):
    """Traits aux abscisses `xs` et ordonnées `ys`, en pixels physiques, limités à `zone`.

    facteur : pixels physiques par pixel logique ; decalage : (x, y) du widget sur la grille physique."""
    p.save()
    p.scale(1 / facteur, 1 / facteur)
    p.translate(-decalage[0], -decalage[1])
    p.setClipRect(zone)
    traits = [QLineF(x + .5, ys[0], x + .5, ys[-1] + 1) for x in xs]
    traits += [QLineF(xs[0], y + .5, xs[-1] + 1, y + .5) for y in ys]
    for couleur, largeur in ((QColor(0, 0, 0, 102), 3), (QColor(255, 255, 255, 204), 1)):
        plume = QPen(couleur, largeur)
        plume.setCosmetic(True)
        plume.setCapStyle(Qt.FlatCap)
        p.setPen(plume)
        p.drawLines(traits)
    p.restore()


def dire(p, message, zone):
    """Message encadré au milieu de `zone`."""
    marge = zone.adjusted(24, 24, -24, -24)
    options = Qt.AlignCenter | Qt.TextWordWrap
    boite = p.boundingRect(marge, options, message).adjusted(-14, -10, 14, 10)
    p.save()
    p.setClipRect(zone)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor('#464646'))
    p.setBrush(QColor('#262626'))
    p.drawRoundedRect(boite, 8, 8)
    p.setPen(QColor('#ededed'))
    p.drawText(marge, options, message)
    p.restore()
