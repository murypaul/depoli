"""Éléments des aides d'analyse : barre du bas, curseurs, panneau d'informations, raccourcis."""
import os

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from depoli import textes


class Nom(QLabel):
    """Libellé abrégé quand la place manque."""

    def __init__(self):
        super().__init__()
        self.complet = ''
        self.setMinimumWidth(1)

    def dire(self, texte):
        self.complet = texte
        self.updateGeometry()
        self._abreger()

    def sizeHint(self):
        taille = super().sizeHint()
        taille.setWidth(self.fontMetrics().horizontalAdvance(self.complet) + 8)
        return taille

    def resizeEvent(self, e):
        self._abreger()

    def _abreger(self):
        self.setText(self.fontMetrics().elidedText(self.complet, Qt.ElideMiddle, max(self.width() - 2, 0)))


def groupe(*widgets, ecart=4):
    w = QWidget()
    boite = QHBoxLayout(w)
    boite.setContentsMargins(0, 0, 0, 0)
    boite.setSpacing(ecart)
    for x in widgets:
        boite.addWidget(x)
    return w


class Barre(QWidget):
    """Groupes rangés de gauche à droite, à la ligne quand la place manque."""

    MARGE_X, MARGE_Y = 8, 5

    def __init__(self, *groupes):
        super().__init__()
        self.setAttribute(Qt.WA_StyledBackground)
        self.groupes = groupes    # (widget, séparé du précédent par un trait)
        self._traits = []
        for w, _ in groupes:
            w.setParent(self)
            w.installEventFilter(self)

    def eventFilter(self, objet, e):
        if e.type() == QEvent.LayoutRequest:
            self.disposer()
        return False

    def disposer(self):
        x, y, ligne = self.MARGE_X, self.MARGE_Y, 0
        places, lignes = [], []
        self._traits = []
        for w, separe in self.groupes:
            taille = w.sizeHint()
            ecart = 0 if x == self.MARGE_X else 11 if separe else 4
            if x + ecart + taille.width() > self.width() - self.MARGE_X and x > self.MARGE_X:
                lignes.append((places, y, ligne))
                x, y, ecart, places, ligne = self.MARGE_X, y + ligne + 4, 0, [], 0
            if ecart == 11:
                self._traits.append((x + 5, y))
            places.append((w, x + ecart, taille))
            x += ecart + taille.width()
            ligne = max(ligne, taille.height())
        lignes.append((places, y, ligne))
        for places, haut, h in lignes:
            for w, gauche, taille in places:
                w.setGeometry(gauche, haut + (h - taille.height()) // 2, taille.width(), taille.height())
        total = y + ligne + self.MARGE_Y + 1
        if self.height() != total:
            self.setFixedHeight(total)
        self.update()

    def showEvent(self, e):
        self.disposer()

    def resizeEvent(self, e):
        self.disposer()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), QColor('#262626'))
        p.fillRect(0, 0, self.width(), 1, QColor('#464646'))
        for x, y in self._traits:
            p.fillRect(x, y + 7, 1, 22, QColor('#464646'))


class Curseur(QSlider):
    """Curseur par crans ; le clic place, le double-clic remet à zéro."""

    def __init__(self, mini, maxi, cran):
        super().__init__(Qt.Horizontal)
        self.cran = cran
        self.setRange(mini, maxi)
        self.setSingleStep(cran)
        self.setPageStep(cran * 5)
        self.setFixedWidth(100)
        self.setFocusPolicy(Qt.TabFocus)
        self._tenu = False

    def _placer(self, x):
        marge = 7    # demi-poignée
        v = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(x) - marge, self.width() - 2 * marge)
        self.setValue(round(v / self.cran) * self.cran)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._tenu = True
            self._placer(e.position().x())

    def mouseMoveEvent(self, e):
        if self._tenu:
            self._placer(e.position().x())

    def mouseReleaseEvent(self, e):
        self._tenu = False

    def mouseDoubleClickEvent(self, e):
        self._tenu = False
        self.setValue(0)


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


def _nombre(x, decimales=1):
    return f'{x:.{decimales}f}'.replace('.', ',')


def _points(x):
    return _nombre(x, 0) if abs(x - round(x)) < .05 else _nombre(x)


def lignes(image, ecran):
    """Lignes du panneau : (libellé, valeur). Une donnée absente du fichier n'a pas de ligne."""
    L, H = image.largeur, image.hauteur
    profil = textes.PROFIL_SUPPOSE if image.sans_profil else textes.PROFIL_INCORPORE.format(image.profil.nom)
    if ecran.sans_profil or not ecran.nom:
        moniteur = textes.SANS_PROFIL_ECRAN
    else:
        moniteur = textes.PROFIL_SOURCE.format(ecran.nom, ecran.source) if ecran.source else ecran.nom
    format_ = image.format
    if image.nef:
        format_ = textes.FORMAT_NEF
        if not image.sans_profil:
            profil = textes.PROFIL_APPAREIL.format(image.profil.nom)
    resultat = [
        (textes.FICHIER, os.path.basename(image.chemin)),
        (textes.DIMENSIONS, f'{L} × {H}'),
        (textes.DEFINITION, textes.MPX.format(_nombre(L * H / 1e6))),
        (textes.PROFONDEUR_LIGNE, textes.PAR_CANAL.format(image.bits)),
        (textes.FORMAT_LIGNE, format_),
        (textes.COMPRESSION, image.compression),
        (textes.POIDS, textes.MO.format(_nombre(image.signature[1] / 1e6))),
        (textes.PROFIL_FICHIER, profil),
        (textes.PROFIL_ECRAN, moniteur),
    ]
    if image.resolution:
        x, y = image.resolution
        ppp = _points(x) if _points(x) == _points(y) else f'{_points(x)} × {_points(y)}'
        resultat.append((textes.RESOLUTION, textes.PPP.format(ppp)))
        resultat.append((textes.IMPRESSION, textes.CM.format(_nombre(L / x * 2.54), _nombre(H / y * 2.54))))
    return resultat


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
        titre = QLabel(textes.INFORMATIONS)
        titre.setStyleSheet('font-size: 16px; font-weight: 600;')
        self.histogramme = Histogramme()
        self.ecretees = QPushButton(textes.ECRETEES)
        self.ecretees.setObjectName('plein_texte')
        self.ecretees.setAccessibleName(textes.ECRETEES)
        self.ecretees.setCheckable(True)
        self.ecretees.setFocusPolicy(Qt.TabFocus)
        self.table = QGridLayout()
        self.table.setHorizontalSpacing(14)
        self.table.setVerticalSpacing(5)
        self.table.setColumnStretch(1, 1)
        for w in (titre, self.histogramme, self.ecretees):
            boite.addWidget(w)
        boite.addLayout(self.table)
        boite.addStretch(1)
        self.setWidget(contenu)
        self.lignes = []

    def montrer(self, image, ecran):
        attente = ''
        if image is not None:
            attente = textes.HISTOGRAMME_ABSENT if getattr(image, 'indisponible', False) else textes.CALCUL
        self.histogramme.montrer(None if image is None else image.histogramme, attente)
        nouvelles = [] if image is None else lignes(image, ecran)
        if nouvelles == self.lignes:
            return
        self.lignes = nouvelles
        while self.table.count():
            w = self.table.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for rang, (libelle, valeur) in enumerate(nouvelles):
            nom = QLabel(libelle)
            nom.setObjectName('discret')
            if libelle == textes.FICHIER:
                v = Nom()
                v.dire(valeur)
                v.setToolTip(valeur)
            else:
                v = QLabel(valeur)
                v.setWordWrap(True)
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.addWidget(nom, rang, 0, Qt.AlignTop)
            self.table.addWidget(v, rang, 1)


class Etiquette(QWidget):
    """Sous une vue comparée : nom de l'image (un clic active le côté) et « Changer… »."""

    def __init__(self, parent, activer, changer):
        super().__init__(parent)
        self.setObjectName('etiquette')
        self.setAttribute(Qt.WA_StyledBackground)
        self.setAttribute(Qt.WA_NoMousePropagation)
        self.setCursor(Qt.ArrowCursor)
        self.nom, self.changer = QPushButton(), QPushButton(textes.CHANGER)
        self.nom.setAccessibleName(textes.FICHIER)
        self.changer.setAccessibleName(textes.CHANGER)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(4, 1, 4, 1)
        boite.setSpacing(2)
        for bouton, action in ((self.nom, activer), (self.changer, changer)):
            bouton.setObjectName('petit')
            bouton.setFocusPolicy(Qt.TabFocus)
            bouton.clicked.connect(lambda _=False, f=action: f())
            boite.addWidget(bouton)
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


class Aide(QWidget):
    """Voile et liste des raccourcis, par-dessus la fenêtre."""

    def __init__(self, parent):
        super().__init__(parent)
        cadre = QFrame()
        cadre.setObjectName('dialogue')
        cadre.setAccessibleName(textes.RACCOURCIS)
        grille = QGridLayout()
        grille.setHorizontalSpacing(14)
        grille.setVerticalSpacing(7)
        rangees = (len(textes.TOUCHES) + 1) // 2
        for i, (action, touche) in enumerate(textes.TOUCHES):
            colonne = 3 * (i // rangees)
            libelle = QLabel(action)
            valeur = QLabel(touche)
            valeur.setObjectName('discret')
            grille.addWidget(libelle, i % rangees, colonne)
            grille.addWidget(valeur, i % rangees, colonne + 1, Qt.AlignRight)
        grille.setColumnMinimumWidth(2, 14)
        self.fermer = QPushButton(textes.FERMER)
        self.fermer.setObjectName('plein_texte')
        self.fermer.setAccessibleName(textes.FERMER)
        self.fermer.clicked.connect(self.hide)
        boite = QVBoxLayout(cadre)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(12)
        titre = QLabel(textes.RACCOURCIS)
        titre.setStyleSheet('font-size: 16px; font-weight: 600;')
        boite.addWidget(titre)
        boite.addLayout(grille)
        boite.addWidget(self.fermer, 0, Qt.AlignRight)
        dehors = QVBoxLayout(self)
        dehors.addWidget(cadre, 0, Qt.AlignCenter)
        self.hide()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 153))

    def mousePressEvent(self, e):
        e.accept()    # rien ne passe à l'image
