"""Icônes au trait des boutons."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

TRACES = {
    'ouvrir': 'M2 5v11h15l2-8H7l-2 8M2 5h5l2 2h7v1',
    'plein': 'M2 7V2h5M13 2h5v5M18 13v5h-5M7 18H2v-5',
    'precedente': 'M12 3 5 10l7 7',
    'suivante': 'm7 3 7 7-7 7',
    'gauche': 'M4 9a6.5 6.5 0 1 1 1 5M4 4v5h5',
    'droite': 'M16 9a6.5 6.5 0 1 0-1 5M16 4v5h-5',
    'miroir_h': 'M10 2v16M7 5 2 15h5zM13 5l5 10h-5z',
    'miroir_v': 'M2 10h16M5 7 15 2v5zM5 13l10 5v-5z',
    'negatif': 'M10 2a8 8 0 1 0 0 16zM10 2a8 8 0 0 1 0 16',
    'rogner': 'M5 1v14h14M1 5h14v14',
    'gris': 'M3 3h14v14H3zM7.7 3v14M12.3 3v14M14 6h1M14 9h1M14 12h1',
    'grille': 'M5 2h10l3 3v10l-3 3H5l-3-3V5zM2 10h16M10 2v16',
    'garder': 'M7 2h6M8 2v6l-3 3v2h10v-2l-3-3V2M10 13v5',    # punaise
    'analyse': 'M3 5h6M13 5h4M11 3v4M3 10h2M9 10h8M7 8v4M3 15h8M15 15h2M13 13v4',    # réglettes
    'cadenas': ('M5 9V6a5 5 0 0 1 9.6-2M3 9h14v9H3z',    # ouvert, puis fermé (bouton enfoncé)
                'M5 9V6a5 5 0 0 1 10 0v3M3 9h14v9H3z'),
    'comparer': 'M2 3h16v14H2zM10 3v14',
    'rideau_horizontal': 'M2 3h16v14H2zM2 10h16',
    'infos': 'M10 9v5M10 6v.1M10 2a8 8 0 1 0 0 16 8 8 0 0 0 0-16',
}
CLAIR, SOMBRE = '#ededed', '#1a1a1a'    # sombre : sur le fond clair d'un bouton enfoncé


def icone(nom, taille=19):
    resultat = QIcon()
    trace = TRACES[nom]
    repos, enfonce = trace if isinstance(trace, tuple) else (trace, trace)
    for d, trait, etat in ((repos, CLAIR, QIcon.Off), (enfonce, SOMBRE, QIcon.On)):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><path d="{d}" fill="none" '
               f'stroke="{trait}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
        rendu = QSvgRenderer(QByteArray(svg.encode()))
        for facteur in (1, 2, 3):
            image = QPixmap(taille * facteur, taille * facteur)
            image.fill(Qt.transparent)
            p = QPainter(image)
            rendu.render(p, QRectF(0, 0, taille * facteur, taille * facteur))
            p.end()
            resultat.addPixmap(image, QIcon.Normal, etat)
    return resultat
