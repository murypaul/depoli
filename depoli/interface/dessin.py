"""Ce qui se trace par-dessus les pixels : grille, règle et message."""
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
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


def regle(p, debut, fin, texte, zone, facteur, decalage):
    """Trait de `debut` à `fin`, en pixels physiques, et sa longueur au milieu."""
    p.save()
    p.scale(1 / facteur, 1 / facteur)
    p.translate(-decalage[0], -decalage[1])
    p.setClipRect(zone)
    p.setRenderHint(QPainter.Antialiasing)
    a, b = QPointF(*debut), QPointF(*fin)
    for couleur, largeur, rayon in ((QColor(0, 0, 0, 160), 3, 5), (QColor(255, 255, 255, 230), 1, 5)):
        plume = QPen(couleur, largeur * facteur)
        p.setPen(plume)
        p.drawLine(a, b)
        for point in (a, b):
            p.drawEllipse(point, rayon * facteur, rayon * facteur)
    if texte:
        police = p.font()
        police.setPixelSize(round(13 * facteur))
        p.setFont(police)
        milieu = (a + b) / 2
        boite = p.boundingRect(QRectF(milieu.x(), milieu.y(), 0, 0), Qt.AlignCenter | Qt.TextDontClip, texte)
        boite = boite.translated(0, -boite.height()).adjusted(-6 * facteur, -2 * facteur, 6 * facteur, 2 * facteur)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#262626'))
        p.drawRoundedRect(boite, 5 * facteur, 5 * facteur)
        p.setPen(QColor('#ededed'))
        p.drawText(boite, Qt.AlignCenter, texte)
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
