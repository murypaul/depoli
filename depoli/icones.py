"""Icônes au trait de la maquette."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

TRACES = {
    'ouvrir': 'M2 5v11h15l2-8H7l-2 8M2 5h5l2 2h7v1',
    'plein': 'M2 7V2h5M13 2h5v5M18 13v5h-5M7 18H2v-5',
    'precedente': 'M12 3 5 10l7 7',
    'suivante': 'm7 3 7 7-7 7',
}


def icone(nom, taille=19):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><path d="{TRACES[nom]}" fill="none" '
           'stroke="#ededed" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    rendu = QSvgRenderer(QByteArray(svg.encode()))
    resultat = QIcon()
    for facteur in (1, 2, 3):
        image = QPixmap(taille * facteur, taille * facteur)
        image.fill(Qt.transparent)
        p = QPainter(image)
        rendu.render(p, QRectF(0, 0, taille * facteur, taille * facteur))
        p.end()
        resultat.addPixmap(image)
    return resultat
