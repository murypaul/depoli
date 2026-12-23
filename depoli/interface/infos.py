"""Panneau « Infos » : histogramme des valeurs du fichier, caractéristiques de l'image et prise de vue."""
import re

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import Nom, bouton, discret, titre
from depoli.lecture import rti, zones
from depoli.lecture.dossier import nom


class Histogramme(QWidget):
    """Valeurs du fichier : 256 classes par canal, hauteur en racine carrée."""

    def __init__(self):
        super().__init__()
        self.valeurs, self.attente = None, ''
        self.setFixedHeight(84)
        self.setAccessibleName(textes.HISTOGRAMME)

    def montrer(self, valeurs, attente=''):
        """attente : texte à la place de l'histogramme tant qu'il manque."""
        self.valeurs, self.attente = valeurs, attente
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#1e1e1e'))
        p.drawRoundedRect(self.rect(), 5, 5)
        if self.valeurs is None:
            p.setPen(QColor('#b8b8b8'))
            p.drawText(self.rect().adjusted(6, 0, -6, 0), Qt.AlignCenter | Qt.TextWordWrap, self.attente)
            return
        # les extrêmes ne fixent pas l'échelle : un fond noir écraserait le reste
        sommet = self.valeurs[:, 4:-4].max() or self.valeurs.max() or 1
        hauteurs = np.minimum(np.sqrt(self.valeurs / sommet), 1) * (self.height() - 4)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        teintes = ('#999999',) if len(hauteurs) == 1 else ('#aa3333', '#33aa33', '#4466cc')
        L, H = self.width(), self.height()
        for teinte, canal in zip(teintes, hauteurs, strict=True):
            chemin = QPainterPath(QPointF(0, H))
            for i, v in enumerate(canal):
                chemin.lineTo(QPointF(i * L / 256, H - v))
                chemin.lineTo(QPointF((i + 1) * L / 256, H - v))
            chemin.lineTo(QPointF(L, H))
            p.fillPath(chemin, QColor(teinte))


def _points(x):
    return textes.decimal(x, '.0f') if abs(x - round(x)) < .05 else textes.decimal(x)


def _coefficients(image):
    if image.espace == 'rgb':
        return textes.PAR_CANAL_RTI.format(image.termes)
    gabarit = textes.PAR_LUMINANCE if image.espace == 'lrgb' else textes.AU_TOTAL
    return gabarit.format(image.termes)


def lignes(image, ecran):
    """Lignes du panneau : (libellé, valeur). Une donnée absente du fichier n'a pas de ligne."""
    L, H = image.largeur, image.hauteur
    profil = textes.PROFIL_SUPPOSE if image.sans_profil else textes.PROFIL_INCORPORE.format(image.profil.nom)
    if ecran.sans_profil or not ecran.nom:
        moniteur = textes.SANS_PROFIL_ECRAN
    else:
        moniteur = textes.PROFIL_SOURCE.format(ecran.nom, ecran.source) if ecran.source else ecran.nom
    format_ = image.format
    calcule = isinstance(image, rti.Rti)
    if calcule:
        profil = textes.PROFIL_SUPPOSE
    if image.nef:
        format_ = textes.FORMAT_NEF
        if not image.sans_profil:
            profil = textes.PROFIL_APPAREIL.format(image.profil.nom)
    resultat = [
        (textes.FICHIER, nom(image.chemin)),
        (textes.DIMENSIONS, f'{L} × {H}'),
        (textes.DEFINITION, textes.MPX.format(textes.decimal(L * H / 1e6))),
        (textes.PROFONDEUR_LIGNE, textes.PAR_CANAL.format(image.bits)),
        (textes.FORMAT_LIGNE, format_),
        *([(textes.VARIANTE_LIGNE, image.variante), (textes.COEFFICIENTS, _coefficients(image))] if calcule else []),
        (textes.COMPRESSION, image.compression),
        (textes.POIDS, textes.MO.format(textes.decimal((image.poids if calcule else image.signature[1]) / 1e6))),
        (textes.PROFIL_FICHIER, profil),
        (textes.PROFIL_ECRAN, moniteur),
    ]
    if image.resolution:
        x, y = image.resolution
        ppp = _points(x) if _points(x) == _points(y) else f'{_points(x)} × {_points(y)}'
        resultat.append((textes.RESOLUTION, textes.PPP.format(ppp)))
        cm = textes.decimal(L / x * 2.54), textes.decimal(H / y * 2.54)
        resultat.append((textes.IMPRESSION, textes.CM.format(*cm)))
    return resultat


def _table():
    table = QGridLayout()
    table.setHorizontalSpacing(14)
    table.setVerticalSpacing(5)
    table.setColumnStretch(1, 1)
    return table


def _remplir(table, lignes_):
    while table.count():
        w = table.takeAt(0).widget()
        w.hide()
        w.deleteLater()
    for rang, (libelle, valeur) in enumerate(lignes_):
        intitule = discret(libelle)
        if libelle == textes.FICHIER:
            v = Nom()
            v.dire(valeur)
            v.setToolTip(valeur)
        else:
            v = QLabel(re.sub(r'(\S{16})(?=\S)', '\\1\u200b', valeur))    # un long mot peut se couper
            v.setTextFormat(Qt.PlainText)    # une métadonnée n'est jamais interprétée
            v.setWordWrap(True)
        v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        table.addWidget(intitule, rang, 0, Qt.AlignTop)
        table.addWidget(v, rang, 1)


class Infos(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setObjectName('infos')
        self.setFixedWidth(290)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        contenu = QWidget()
        contenu.setObjectName('contenu')
        boite = QVBoxLayout(contenu)
        boite.setContentsMargins(16, 14, 16, 14)
        boite.setSpacing(12)
        self.histogramme = Histogramme()
        self.ecretees = bouton(textes.ECRETEES, nom='plein_texte', coche=True)
        self.calcul = bouton(textes.CALCULER, nom='plein_texte')    # fichier dont le calcul se demande
        self.calcul.hide()
        self.table, self.table_prise = _table(), _table()
        self.titre_prise = titre(textes.PRISE)
        self.etat_prise = discret()
        for w in (titre(textes.INFOS), self.histogramme, self.calcul, self.ecretees):
            boite.addWidget(w)
        boite.addLayout(self.table)
        boite.addWidget(self.titre_prise)
        boite.addWidget(self.etat_prise)
        boite.addLayout(self.table_prise)
        boite.addStretch(1)
        self.setWidget(contenu)
        self.lignes, self.prise = [], []
        self._montrer_prise(None)

    def _montrer_prise(self, prise):
        """prise : (prête, lignes ou None si illisibles), ou None sans image."""
        prete, nouvelles = prise or (True, [])
        self.titre_prise.setVisible(prise is not None)
        self.etat_prise.setVisible(prise is not None and not nouvelles)
        self.etat_prise.setText(textes.PRISE_LECTURE if not prete else
                                textes.PRISE_ILLISIBLE if nouvelles is None else textes.PRISE_AUCUNE)
        if (nouvelles or []) != self.prise:
            self.prise = nouvelles or []
            _remplir(self.table_prise, self.prise)

    def montrer(self, image, ecran, prise=None):
        """prise : ce que rend Prises.demander pour cette image."""
        self._montrer_prise(prise)
        attente, action = '', ''
        if isinstance(image, rti.Rti):
            attente = textes.HISTOGRAMME_RTI
        elif getattr(image, 'indisponible', False):
            attente = textes.HISTOGRAMME_ABSENT
        elif isinstance(image, zones.ImageZones) and not image.complet and image.histogramme is None:
            attente, action = ((textes.CALCUL_AVANCE.format(image.avancement), textes.ANNULER_CALCUL)
                               if image.demandee else (textes.NON_CALCULE, textes.CALCULER))
        elif image is not None:
            attente = textes.CALCUL
        self.calcul.setText(action)
        self.calcul.setAccessibleName(action)
        self.calcul.setVisible(bool(action))
        self.ecretees.setEnabled(not isinstance(image, rti.Rti))
        self.histogramme.montrer(None if image is None else image.histogramme, attente)
        nouvelles = [] if image is None else lignes(image, ecran)
        if nouvelles != self.lignes:
            self.lignes = nouvelles
            _remplir(self.table, nouvelles)
