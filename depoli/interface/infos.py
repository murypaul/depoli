"""Panneau « Infos » : histogramme des valeurs du fichier, caractéristiques de l'image et prise de vue."""
import re

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.widgets import Nom, bouton, bulle, discret, titre
from depoli.lecture import rti, zones
from depoli.lecture.dossier import nom

LARGEURS = 290, 440    # une image, deux images comparées
LONGUEUR = 400         # caractères affichés d'une valeur ; la copie la donne entière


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
    if image.origine and (image.origine.converti or image.sans_profil and image.origine.profil):
        # le profil du fichier ne décrit pas les codes affichés
        nom_ = image.origine.profil
        profil = textes.PROFIL_AUCUN if not nom_ else nom_ if image.origine.converti else (
            textes.PROFIL_NON_APPLIQUE.format(nom_))
    if image.vectoriel:
        profil = 'sRGB'
    if image.apercu_appareil:
        format_ = textes.FORMAT_APERCU.format(image.apercu_appareil)
        if not image.sans_profil:
            profil = textes.PROFIL_APPAREIL.format(image.profil.nom)
    resultat = [
        (textes.FICHIER, nom(image.chemin)),
        (textes.DIMENSIONS, f'{L} × {H}'),
        (textes.DEFINITION, textes.MPX.format(textes.decimal(L * H / 1e6))),
        (textes.PROFONDEUR_LIGNE, image.origine.profondeur if image.origine
         else textes.DESSIN if image.vectoriel else textes.PAR_CANAL.format(image.bits)),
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


def apparier(listes):
    """[(libellé, [valeur par image])] : les lignes de chaque image, dans leur ordre. Absente d'une image : None."""
    tables = [dict(lignes_) for lignes_ in listes]
    ordre = []
    for table in tables:
        place = 0
        for libelle in table:
            if libelle in ordre:
                place = ordre.index(libelle) + 1
            else:
                ordre.insert(place, libelle)
                place += 1
    return [(libelle, [table.get(libelle) for table in tables]) for libelle in ordre]


class _Copiable:
    """Un clic copie la valeur entière, telle que le fichier la donne."""

    def preparer(self, valeur, copier):
        self.valeur, self._copier = valeur, copier
        self.setTextFormat(Qt.PlainText)    # une métadonnée n'est jamais interprétée
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(textes.COPIER_VALEUR)
        self.setAccessibleName(valeur)

    def mousePressEvent(self, e):
        e.accept()    # sinon le relâchement irait au parent

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self._copier(self.valeur)


class _Valeur(_Copiable, QLabel):
    def __init__(self, valeur, copier):
        super().__init__()
        self.preparer(valeur, copier)
        montree = valeur if len(valeur) <= LONGUEUR else valeur[:LONGUEUR] + '…'
        self.setText(re.sub(r'(\S{16})(?=\S)', '\\1\u200b', montree))    # un long mot peut se couper
        self.setWordWrap(True)


class _Fichier(_Copiable, Nom):
    def __init__(self, valeur, copier):
        super().__init__()
        self.preparer(valeur, copier)
        self.dire(valeur)
        self.setToolTip(bulle(valeur))


class Table(QGridLayout):
    """Une rangée par libellé, une colonne par image."""

    def __init__(self, copier):
        super().__init__()
        self.setHorizontalSpacing(14)
        self.setVerticalSpacing(5)
        self.copier, self._montre = copier, None

    def remplir(self, rangees, sures=True):
        """rangees : voir apparier ; sures : toutes les images ont été lues, une différence peut être dite."""
        if (rangees, sures) == self._montre:
            return
        self._montre = rangees, sures
        while self.count():
            w = self.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for c in (1, 2):
            self.setColumnStretch(c, any(len(valeurs) >= c for _, valeurs in rangees))
        for rang, (libelle, valeurs) in enumerate(rangees):
            differe = sures and libelle != textes.FICHIER and len(set(valeurs)) > 1
            intitule = QLabel(textes.DIFFERENTE.format(libelle)) if differe else discret(libelle)
            self.addWidget(intitule, rang, 0, Qt.AlignTop)
            for c, valeur in enumerate(valeurs):
                if valeur is not None:
                    genre = _Fichier if libelle == textes.FICHIER else _Valeur
                    self.addWidget(genre(valeur, self.copier), rang, c + 1, Qt.AlignTop)


class Infos(QScrollArea):
    copie = Signal(str)    # valeur à mettre dans le presse-papiers

    def __init__(self):
        super().__init__()
        self.setObjectName('infos')
        self.setFixedWidth(LARGEURS[0])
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
        self.table, self.table_prise = Table(self.copie.emit), Table(self.copie.emit)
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
        self.lignes, self.prise = [], []    # celles du côté actif
        self._montrer_prise([None], 0, [None])

    def _montrer_prise(self, images, actif, prises):
        """prises : pour chaque image, (prête, lignes ou None si illisibles), ou None sans image."""
        connues = [p for p in prises if p is not None]
        lues = [(p[1] or []) if p else [] for p in prises]
        self.prise = lues[actif]
        etats = [textes.PRISE_LECTURE] if any(not prete for prete, _ in connues) else []
        illisibles = [i for i, p in zip(images, prises, strict=True) if p and p[1] is None]
        etats += [textes.PRISE_ILLISIBLE if len(prises) == 1 else textes.PRISE_ILLISIBLE_DE.format(nom(i.chemin))
                  for i in illisibles]
        if not etats and not any(lues):
            etats = [textes.PRISE_AUCUNE]
        self.titre_prise.setVisible(bool(connues))
        self.etat_prise.setVisible(bool(connues and etats))
        self.etat_prise.setText('\n'.join(etats))
        self.table_prise.remplir(apparier(lues), sures=len(connues) == len(prises) and not etats)

    def montrer(self, images, actif, ecran, prises):
        """images : celles des côtés montrés, None sans image ; prises : ce que rend Prises.demander pour chacune.
        L'histogramme et le calcul sont ceux du côté actif."""
        self.setFixedWidth(LARGEURS[len(images) - 1])
        self._montrer_prise(images, actif, prises)
        image = images[actif]
        attente, action = '', ''
        if isinstance(image, rti.Rti):
            attente = textes.HISTOGRAMME_RTI
        elif getattr(image, 'vectoriel', False):
            attente = textes.HISTOGRAMME_DESSIN
        elif getattr(image, 'origine', None):
            attente = textes.STATISTIQUES_CONVERTIES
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
        self.ecretees.setEnabled(not isinstance(image, rti.Rti) and not getattr(image, 'origine', None)
                                 and not getattr(image, 'vectoriel', False))
        self.histogramme.montrer(None if image is None else image.histogramme, attente)
        listes = [[] if i is None else lignes(i, ecran) for i in images]
        self.lignes = listes[actif]
        self.table.remplir(apparier(listes), sures=None not in images)
