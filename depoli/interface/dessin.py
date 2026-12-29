"""Ce qui se trace par-dessus les pixels : grille, règle, zone de la pipette et message."""
import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen


def grille(p, xs, ys, zone, facteur, decalage):
    """Traits aux abscisses `xs` et ordonnées `ys`, en pixels physiques, limités à `zone`.

    facteur : pixels physiques par pixel logique ; decalage : (x, y) du widget sur la grille physique."""
    traits = [QLineF(x + .5, ys[0], x + .5, ys[-1] + 1) for x in xs]
    traits += [QLineF(xs[0], y + .5, xs[-1] + 1, y + .5) for y in ys]
    _quadrillage(p, traits, zone, facteur, decalage)


def grille_tournee(p, segments, zone, facteur, decalage):
    """La même grille, en segments ((x, y), (x, y)) : image tournée par le recalage."""
    _quadrillage(p, [QLineF(QPointF(*a), QPointF(*b)) for a, b in segments], zone, facteur, decalage)


def _quadrillage(p, traits, zone, facteur, decalage):
    p.save()
    p.scale(1 / facteur, 1 / facteur)
    p.translate(-decalage[0], -decalage[1])
    p.setClipRect(zone)
    for couleur, largeur in ((QColor(0, 0, 0, 102), 3), (QColor(255, 255, 255, 204), 1)):
        plume = QPen(couleur, largeur)
        plume.setCosmetic(True)
        plume.setCapStyle(Qt.FlatCap)
        p.setPen(plume)
        p.drawLines(traits)
    p.restore()


def regle(p, debut, fin, texte, zone, facteur, decalage):
    """Trait de `debut` à `fin`, en pixels physiques, et sa longueur au milieu ; rend le cadre de la longueur."""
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
    return boite if texte else None


def zone(p, rectangle, volet, facteur, decalage):
    """Cadre autour du carré de la pipette : un filet clair puis un filet sombre, tous deux hors du carré."""
    p.save()
    p.scale(1 / facteur, 1 / facteur)
    p.translate(-decalage[0], -decalage[1])
    p.setClipRect(volet)
    x0, y0, x1, y1 = (math.floor(v + .5) for v in (rectangle.left(), rectangle.top(),
                                                    rectangle.right(), rectangle.bottom()))
    x1, y1 = max(x1, x0 + 1), max(y1, y0 + 1)    # visible même quand le carré tient dans un pixel d'écran
    for couleur, m in ((QColor(255, 255, 255), 1), (QColor(0, 0, 0), 2)):
        x, y, w, h = x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m
        for bande in (QRectF(x, y, w, 1), QRectF(x, y + h - 1, w, 1), QRectF(x, y + 1, 1, h - 2),
                      QRectF(x + w - 1, y + 1, 1, h - 2)):
            p.fillRect(bande, couleur)
    p.restore()


def cadre(p, image, rectangle, volet, facteur, decalage):
    """Cadre de rognage, en pixels physiques (x0, y0, x1, y1) : l'image est assombrie au dehors. Voile, filets et
    poignées restent hors du cadre, dont les pixels ne changent pas."""
    p.save()
    p.scale(1 / facteur, 1 / facteur)
    p.translate(-decalage[0], -decalage[1])
    p.setClipRect(volet)
    x0, y0, x1, y1 = rectangle
    gauche, haut, droite, bas = image
    voile = QColor(0, 0, 0, 140)
    for a, b, c, d in ((gauche, haut, droite, y0), (gauche, y1, droite, bas), (gauche, y0, x0, y1),
                       (x1, y0, droite, y1)):
        if c > a and d > b:
            p.fillRect(QRectF(a, b, c - a, d - b), voile)
    # un filet clair puis un filet sombre : visibles sur une image claire comme sur une sombre
    e = max(1, round(facteur))
    for couleur, m in ((QColor(255, 255, 255), e), (QColor(0, 0, 0), 2 * e)):
        x, y, w, h = x0 - m, y0 - m, x1 - x0 + 2 * m, y1 - y0 + 2 * m
        for bande in (QRectF(x, y, w, e), QRectF(x, y + h - e, w, e), QRectF(x, y + e, e, h - 2 * e),
                      QRectF(x + w - e, y + e, e, h - 2 * e)):
            p.fillRect(bande, couleur)
    c = round(8 * facteur)
    xs, ys = [(x0 - c, 'g'), (x1, 'd')], [(y0 - c, 'h'), (y1, 'b')]
    carres = [(x, y) for x, _ in xs for y, _ in ys]
    if x1 - x0 > 4 * c:    # milieux des côtés, quand ils ne touchent pas les coins
        carres += [((x0 + x1 - c) // 2, y) for y, _ in ys]
    if y1 - y0 > 4 * c:
        carres += [(x, (y0 + y1 - c) // 2) for x, _ in xs]
    for x, y in carres:
        p.fillRect(QRectF(x, y, c, c), QColor(0, 0, 0))
        p.fillRect(QRectF(x + e, y + e, c - 2 * e, c - 2 * e), QColor(255, 255, 255))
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
