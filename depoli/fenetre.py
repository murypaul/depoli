"""La fenêtre : barres, écran sans image, menu, clavier, navigation."""
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from depoli import analyse, chargeur, lecture, rendu, systeme, textes
from depoli.icones import icone
from depoli.panneaux import Aide, Barre, Curseur, Infos, Nom, groupe
from depoli.vue import DROITE, FACTEUR, FOND_MOYEN, FOND_SOMBRE, GAUCHE, MIROIR_H, MIROIR_V, Vue

ICONES = Path(__file__).resolve().parent.parent / 'icones'
PAS = 0.15    # déplacement au clavier, en part de la fenêtre
PLACE_PIXEL = 320    # largeur réservée à la valeur du pixel dans la barre d'état

STYLE = """
QWidget#fenetre, QWidget#haut, QWidget#bas, QWidget#etat { background: #262626; color: #ededed; }
QWidget#haut { border-bottom: 1px solid #464646; }
QWidget#bas { border-top: 1px solid #464646; }
QWidget#etat { border-top: 1px solid #464646; }
QLabel { color: #ededed; background: transparent; }
QLabel#discret, QWidget#etat QLabel { color: #b8b8b8; }
QWidget#etat QLabel { font-size: 13px; }
QLabel#nom { font-weight: 600; }
QPushButton { background: transparent; color: #ededed; border: 2px solid transparent; border-radius: 7px;
              padding: 4px 9px; min-height: 26px; }
QPushButton:hover { background: #383838; }
QPushButton:checked { background: #d0d0d0; color: #1a1a1a; }
QPushButton:focus { border-color: #d0d0d0; }
QPushButton#un { font-weight: 600; min-width: 40px; }
QPushButton#bord { background: rgba(38, 38, 38, 210); }
QPushButton#bord:hover { background: #383838; }
QPushButton#plein_texte { background: #383838; border: 1px solid #464646; padding: 6px 16px; }
QPushButton#plein_texte:focus { border: 2px solid #ededed; }
QMenu { background: #262626; color: #ededed; border: 1px solid #464646; padding: 5px; }
QMenu::item { padding: 7px 90px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: #383838; }
QMenu::separator { height: 1px; background: #464646; margin: 5px 0; }
QMenu::item:disabled { color: #6e6e6e; background: transparent; }
QToolTip { background: #262626; color: #ededed; border: 1px solid #464646; }
QSlider { background: transparent; border: 2px solid transparent; border-radius: 7px; min-height: 30px; }
QSlider:focus { border-color: #d0d0d0; }
QSlider::groove:horizontal { height: 4px; background: #464646; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #464646; }
QSlider::handle:horizontal { background: #d0d0d0; width: 14px; margin: -5px 0; border-radius: 7px; }
QScrollArea#infos { border: 0; border-left: 1px solid #464646; background: #262626; }
QWidget#contenu { background: #262626; }
QWidget#puce, QWidget#pas, QFrame#dialogue { background: #262626; border: 1px solid #464646; border-radius: 9px; }
QWidget#puce QLabel, QWidget#pas QLabel, QFrame#dialogue QLabel { border: 0; }
QLabel#modifie { color: #e0b468; font-weight: 600; }
QPushButton#pas_a_pas { min-height: 24px; min-width: 16px; padding: 2px 6px; }
QPushButton#plein_texte:checked { background: #d0d0d0; color: #1a1a1a; }
"""


class Menu(QMenu):
    """Touche affichée à droite, en plus léger."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(QColor('#9a9a9a'))
        for a in self.actions():
            if a.data():
                p.setPen(QColor('#9a9a9a' if a.isEnabled() else '#5c5c5c'))
                p.drawText(self.actionGeometry(a).adjusted(0, 0, -14, 0), Qt.AlignRight | Qt.AlignVCenter, a.data())


class Accueil(QWidget):
    """Sans image : le verre quadrillé."""

    def __init__(self, ouvrir):
        super().__init__()
        self.bouton = QPushButton(textes.OUVRIR_BOUTON)
        self.bouton.setObjectName('plein_texte')
        self.bouton.setAccessibleName(textes.OUVRIR)
        self.bouton.clicked.connect(ouvrir)
        titre = QLabel(textes.DEPOSER)
        titre.setStyleSheet('font-size: 28px; font-weight: 500;')
        boite = QVBoxLayout(self)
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


class Depot(QLabel):
    """Zone de dépôt pendant un glisser."""

    def __init__(self, parent):
        super().__init__(textes.OUVRIR, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet('background: rgba(56, 56, 56, 217); border: 2px solid #ededed; border-radius: 14px;'
                           'font-size: 22px;')
        self.hide()


class Fenetre(QWidget):
    def __init__(self, profil_ecran=systeme.profil_ecran, budget=None, lire=lecture.charger):
        super().__init__()
        self.setObjectName('fenetre')
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setWindowTitle(textes.APPLICATION)
        icones = QIcon()
        for f in sorted(ICONES.glob('depoli-*.svg')):
            icones.addFile(str(f), QSize(*[int(f.stem.split('-')[1])] * 2))
        self.setWindowIcon(icones)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self.courant = None
        self.images = []
        self.dernier_menu = None
        self._profil_ecran = profil_ecran
        self._ecrans = {}
        self._avant_plein = Qt.WindowNoState
        self.preferences = QSettings('depoli', 'depoli')
        self.chargeur = chargeur.Chargeur(budget, lire=lire)
        self.chargeur.charge.connect(self._recu, Qt.QueuedConnection)
        self.chargeur.liste.connect(self._liste_recue, Qt.QueuedConnection)
        self.analyse = analyse.Analyse()
        self.analyse.fini.connect(self._analyse_faite, Qt.QueuedConnection)
        self.garder = False
        self.infos_ouvertes = False

        self._construire()
        fond = FOND_SOMBRE if self.preferences.value('fond_sombre', False, bool) else FOND_MOYEN
        self.vue.fond = fond
        self.vue.colonnes = self.preferences.value('grille_colonnes', self.vue.colonnes, int)
        self.vue.rangees = self.preferences.value('grille_rangees', self.vue.rangees, int)
        self.vue.quadriller()    # borne les nombres relus
        self.resize(self.preferences.value('taille', QSize(1280, 800), QSize))
        self._vide(True)
        QApplication.instance().installEventFilter(self)

    # construction
    def _bouton(self, texte, action, infobulle='', nom='', dessin=None):
        b = QPushButton(texte)
        if nom:
            b.setObjectName(nom)
        if dessin:
            b.setIcon(icone(dessin))
            b.setIconSize(QSize(19, 19))
        if infobulle:
            b.setToolTip(infobulle)
        b.setAccessibleName(texte or infobulle)
        b.setFocusPolicy(Qt.TabFocus)
        b.clicked.connect(lambda _=False: action())
        return b

    def _outil(self, texte, action, infobulle, dessin, coche=True):
        b = self._bouton(texte, action, infobulle, dessin=dessin)
        b.setCheckable(coche)
        return b

    def _curseur(self, libelle, mini, maxi, cran, action):
        nom, valeur, curseur = QLabel(libelle), QLabel(), Curseur(mini, maxi, cran)
        nom.setObjectName('discret')
        valeur.setMinimumWidth(52)
        curseur.setAccessibleName(libelle)
        curseur.valueChanged.connect(action)
        return curseur, valeur, groupe(nom, curseur, valeur, ecart=6)

    def _construire_outils(self):
        v = self.vue
        avec = textes.AVEC_TOUCHE.format
        self.b_gauche = self._outil('', lambda: v.tourner(GAUCHE), avec(textes.TOURNER_GAUCHE, 'Maj+R'),
                                    'gauche', False)
        self.b_droite = self._outil('', lambda: v.tourner(DROITE), avec(textes.TOURNER_DROITE, 'R'), 'droite', False)
        self.b_miroir_h = self._outil('', lambda: v.tourner(MIROIR_H), avec(textes.RETOURNER_H, 'H'), 'miroir_h')
        self.b_miroir_v = self._outil('', lambda: v.tourner(MIROIR_V), avec(textes.RETOURNER_V, 'V'), 'miroir_v')
        for b, nom in ((self.b_gauche, textes.TOURNER_GAUCHE), (self.b_droite, textes.TOURNER_DROITE),
                       (self.b_miroir_h, textes.RETOURNER_H), (self.b_miroir_v, textes.RETOURNER_V)):
            b.setAccessibleName(nom)
        self.exposition, self.v_exposition, g_exposition = self._curseur(
            textes.EXPOSITION, -40, 40, 1, lambda x: v.regler(exposition=x / 10))
        self.contraste, self.v_contraste, g_contraste = self._curseur(
            textes.CONTRASTE, -100, 100, 5, lambda x: v.regler(contraste=x))
        self.b_negatif = self._outil(textes.NEGATIF, self.basculer_negatif, avec(textes.NEGATIF, 'N'), 'negatif')
        self.b_gris = self._outil(textes.GRIS, self.basculer_gris, textes.GRIS_BULLE, 'gris')
        self.b_grille = self._outil(textes.GRILLE, self.basculer_grille, avec(textes.GRILLE, 'G'), 'grille')
        self.b_garder = self._outil(textes.GARDER, self.basculer_garder, textes.GARDER_BULLE, 'garder')

        zoom = groupe(self.b_un, self.b_ajuster, self.zoom)
        self.bas = Barre((zoom, False),
                         (groupe(self.b_gauche, self.b_droite, self.b_miroir_h, self.b_miroir_v), True),
                         (g_exposition, True), (g_contraste, False),
                         (groupe(self.b_negatif, self.b_gris), False),
                         (groupe(self.b_grille, self.b_garder), True))
        self.bas.setObjectName('bas')

        self.puce = QWidget(v)
        self.puce.setObjectName('puce')
        modifie = QLabel(textes.MODIFIE)
        modifie.setObjectName('modifie')
        self.b_retablir = self._bouton(textes.RETABLIR, v.retablir, textes.RETABLIR_BULLE)
        boite = QHBoxLayout(self.puce)
        boite.setContentsMargins(12, 3, 4, 3)
        boite.addWidget(modifie)
        boite.addWidget(self.b_retablir)

        self.pas = QWidget(v)
        self.pas.setObjectName('pas')
        boite = QHBoxLayout(self.pas)
        boite.setContentsMargins(10, 3, 8, 3)
        boite.setSpacing(2)
        self.v_grille, self.b_pas = [], []
        for libelle, attribut in ((textes.COLONNES, 'colonnes'), (textes.RANGEES, 'rangees')):
            nom, valeur = QLabel(libelle), QLabel()
            nom.setObjectName('discret')
            valeur.setMinimumWidth(20)
            valeur.setAlignment(Qt.AlignCenter)
            self.v_grille.append(valeur)
            moins, plus = (self._bouton(signe, lambda a=attribut, d=d: self.compter(a, d), nom='pas_a_pas')
                           for signe, d in (('-', -1), ('+', 1)))
            moins.setAccessibleName(textes.UNE_DE_MOINS.format(libelle))
            plus.setAccessibleName(textes.UNE_DE_PLUS.format(libelle))
            self.b_pas += [moins, plus]
            for w in (nom, moins, valeur, plus):
                boite.addWidget(w)
            boite.addSpacing(8)
        for w in (self.puce, self.pas):
            w.setAttribute(Qt.WA_StyledBackground)
            w.setAttribute(Qt.WA_NoMousePropagation)    # un clic ou la molette n'atteint pas l'image
            w.setCursor(Qt.ArrowCursor)
            w.installEventFilter(self)
            w.hide()

    def _barre(self, nom, marges=(8, 5, 8, 5), ecart=4):
        w = QWidget()
        w.setObjectName(nom)
        w.setAttribute(Qt.WA_StyledBackground)
        boite = QHBoxLayout(w)
        boite.setContentsMargins(*marges)
        boite.setSpacing(ecart)
        return w, boite

    def _construire(self):
        self.haut, h = self._barre('haut')
        self.b_ouvrir = self._bouton('', self.choisir, textes.OUVRIR_TOUCHE, dessin='ouvrir')
        self.nom = Nom()
        self.position = QLabel()
        self.position.setObjectName('discret')
        self.b_plein = self._bouton('', self.plein_ecran, textes.PLEIN_ECRAN_TOUCHE, dessin='plein')
        self.b_plein.setAccessibleName(textes.PLEIN_ECRAN)
        self.b_ouvrir.setAccessibleName(textes.OUVRIR)
        h.addWidget(self.b_ouvrir)
        h.addWidget(self.nom)
        h.addSpacing(6)
        h.addWidget(self.position)
        h.addStretch(1)
        self.b_infos = self._outil(textes.INFOS, self.basculer_infos, textes.INFOS_BULLE, 'infos')
        self.b_aide = self._bouton('?', self.aide_raccourcis, textes.RACCOURCIS_BULLE)
        self.b_aide.setAccessibleName(textes.RACCOURCIS)
        for b in (self.b_infos, self.b_plein, self.b_aide):
            h.addWidget(b)

        self.vue = Vue()
        self.vue.change.connect(self._zoom_change)
        self.vue.survol.connect(self._pixel)
        self.vue.menu.connect(self.ouvrir_menu)
        self.b_prec = self._bouton('', lambda: self.aller(-1), nom='bord', dessin='precedente')
        self.b_suiv = self._bouton('', lambda: self.aller(1), nom='bord', dessin='suivante')
        for b, nom in ((self.b_prec, textes.PRECEDENTE), (self.b_suiv, textes.SUIVANTE)):
            b.setAccessibleName(nom)
            b.setParent(self.vue)
            b.setCursor(Qt.ArrowCursor)
            b.resize(46, 78)
            b.hide()

        self.b_un = self._bouton(textes.UN, self.vue.un_pour_un, textes.UN_TOUCHE, nom='un')
        self.b_ajuster = self._bouton(textes.AJUSTER, self.vue.tout, textes.AJUSTER_TOUCHE)
        for bouton in (self.b_un, self.b_ajuster):
            bouton.setCheckable(True)
        self.zoom = QLabel()
        self.zoom.setObjectName('discret')
        self.zoom.setMinimumWidth(62)
        self.zoom.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._construire_outils()

        self.etat, e = self._barre('etat', (14, 5, 14, 5), 18)
        self.teinte = QFrame()
        self.teinte.setFixedSize(12, 12)
        self.pixel, self.dimensions, self.pages, self.profil = QLabel(), QLabel(), QLabel(), Nom()
        self.profil.setObjectName('discret')
        self.legende = Nom()
        self.mentions = QLabel()
        e.addWidget(self.teinte)
        e.addSpacing(-12)
        e.addWidget(self.pixel)
        e.addWidget(self.dimensions)
        e.addWidget(self.pages)
        e.addWidget(self.profil)
        e.addStretch(1)
        e.addWidget(self.legende)
        e.addWidget(self.mentions)
        self.teinte.hide()

        self.accueil = Accueil(self.choisir)
        boite = QVBoxLayout(self)
        boite.setContentsMargins(0, 0, 0, 0)
        boite.setSpacing(0)
        self.infos = Infos()
        self.infos.ecretees.clicked.connect(self.ecreter)
        self.infos.hide()
        self.milieu = groupe(self.vue, self.infos, ecart=0)
        for w in (self.haut, self.milieu, self.accueil, self.bas, self.etat):
            boite.addWidget(w, 1 if w in (self.milieu, self.accueil) else 0)
        self.depot = Depot(self)
        self.aide = Aide(self)
        self.vue.installEventFilter(self)

    def _vide(self, vide):
        plein = bool(self.windowState() & Qt.WindowFullScreen)
        for w in (self.haut, self.bas, self.etat):
            w.setVisible(not vide and not plein)
        self.accueil.setVisible(vide)
        self.milieu.setVisible(not vide)
        self.infos.setVisible(self.infos_ouvertes and not vide and not plein)
        self._etat_outils()

    # navigation
    def ouvrir(self, chemin):
        chemin = os.path.abspath(chemin)
        if os.path.dirname(chemin) != os.path.dirname(self.courant or ''):
            self.images = []
        self._vide(False)
        self._choisir_courant(chemin)
        self.setFocus()

    def _choisir_courant(self, chemin):
        if chemin != self.courant and not self.garder:
            self.vue.reinitialiser()
        self.courant = chemin
        nom = os.path.basename(chemin)
        self.nom.dire(nom)
        self.setWindowTitle(f'{nom} - {textes.APPLICATION}')
        self._placer_position()
        self._demander()
        self.chargeur.lister(chemin)

    def _voisines(self):
        if self.courant not in self.images or len(self.images) < 2:
            return []
        i, n = self.images.index(self.courant), len(self.images)
        return [self.images[(i + 1) % n], self.images[(i - 1) % n]]

    def _demander(self):
        image = self.chargeur.demander(self.courant, self._voisines())
        if image is not None:
            if image is not self.vue.image:
                self._afficher(image)
        elif self.vue.image is None or self.vue.image.chemin != self.courant:
            self.vue.vider(textes.LECTURE)
            self._renseigner()

    def _recu(self, chemin, resultat):
        if chemin != self.courant:
            return    # chargement périmé
        if isinstance(resultat, lecture.Illisible):
            self.vue.vider(textes.ILLISIBLE.format(os.path.basename(chemin), resultat))
            self._renseigner()
        elif resultat is not self.vue.image:
            self._afficher(resultat)

    def _afficher(self, image):
        self.vue.montrer(image)
        self._renseigner()

    def _liste_recue(self, chemin, images):
        if self.courant is None or os.path.dirname(chemin) != os.path.dirname(self.courant):
            return
        if self.courant not in images:
            return
        self.images = images
        self._placer_position()
        self._demander()

    def aller(self, pas=0, index=None):
        if not self.images or self.courant not in self.images:
            return
        if index is None:
            index = self.images.index(self.courant) + pas
        chemin = self.images[index % len(self.images)]
        if chemin != self.courant:
            self._choisir_courant(chemin)

    def choisir(self):
        chemin = self.demander_fichier()
        if chemin:
            self.ouvrir(chemin)

    def demander_fichier(self):
        dossier = os.path.dirname(self.courant) if self.courant else ''
        return QFileDialog.getOpenFileName(self, textes.TITRE_OUVRIR, dossier, textes.FILTRE)[0]

    # aides d'analyse
    def basculer_negatif(self):
        self.vue.regler(negatif=not self.vue.reglages.negatif)

    def basculer_gris(self):
        self.vue.regler(gris=not self.vue.reglages.gris)

    def basculer_grille(self):
        self.vue.quadriller(not self.vue.grille)

    def compter(self, attribut, pas):
        self.vue.quadriller(**{attribut: max(getattr(self.vue, attribut) + pas, 1)})
        self.preferences.setValue(f'grille_{attribut}', getattr(self.vue, attribut))

    def basculer_garder(self):
        self.garder = not self.garder
        self._etat_outils()

    def basculer_infos(self):
        self.infos_ouvertes = not self.infos_ouvertes
        self._vide(self.courant is None)
        self._renseigner()

    def ecreter(self):
        self.vue.ecreter(not self.vue.ecretage)
        self._renseigner()

    def _analyser(self):
        """Demande l'histogramme et les zones écrêtées quand ils sont à montrer."""
        i = self.vue.image
        if i is not None and i.marques is None and (self.infos_ouvertes or self.vue.ecretage):
            self.analyse.demander(i)

    def _analyse_faite(self, image, reussie):
        if image is not self.vue.image:
            return
        if not reussie:
            self.legende.dire(textes.MEMOIRE)
            return
        if self.vue.ecretage:
            self.vue.actualiser()
        self._renseigner()

    def aide_raccourcis(self):
        if self.aide.isVisible():
            self.aide.hide()
            self.setFocus()
            return
        self.aide.setGeometry(self.rect())
        self.aide.show()
        self.aide.raise_()
        self.aide.fermer.setFocus()

    def _etat_outils(self):
        """Boutons, curseurs et éléments flottants d'après l'état de la vue."""
        v = self.vue
        r = v.reglages
        for bouton, coche in ((self.b_miroir_h, v.miroirs[0]), (self.b_miroir_v, v.miroirs[1]),
                              (self.b_negatif, r.negatif), (self.b_gris, r.gris), (self.b_grille, v.grille),
                              (self.b_garder, self.garder), (self.b_infos, self.infos_ouvertes),
                              (self.infos.ecretees, v.ecretage)):
            bouton.setChecked(coche)
        for curseur, valeur in ((self.exposition, round(r.exposition * 10)), (self.contraste, r.contraste)):
            curseur.blockSignals(True)
            curseur.setValue(valeur)
            curseur.blockSignals(False)
        ev = f'{r.exposition:+.1f}' if r.exposition else '0,0'
        self.v_exposition.setText(textes.IL.format(ev.replace('.', ',')))
        self.v_contraste.setText(f'{r.contraste:+d}' if r.contraste else '0')
        for etiquette, n in zip(self.v_grille, (v.colonnes, v.rangees), strict=True):
            etiquette.setText(str(n))
        plein = bool(self.windowState() & Qt.WindowFullScreen)
        self.puce.setVisible(v.image is not None and v.modifie and not plein)
        self.pas.setVisible(v.image is not None and v.grille and not plein)
        self._placer_flottants()

    def _placer_flottants(self):
        self.puce.adjustSize()
        self.puce.move(12, 12)
        self.pas.adjustSize()
        self.pas.move((self.vue.width() - self.pas.width()) // 2, self.vue.height() - self.pas.height() - 12)

    # affichage des informations
    def _placer_position(self):
        connue = self.courant in self.images
        self.position.setText(f'{self.images.index(self.courant) + 1} / {len(self.images)}' if connue else '')

    def _renseigner(self):
        i = self.vue.image
        mentions = []
        if i is None:
            self.dimensions.setText('')
            self.pages.setText('')
            self.profil.dire('')
            if self.vue.message == textes.LECTURE:
                mentions.append(textes.LECTURE)
        else:
            self.dimensions.setText(f'{i.largeur} × {i.hauteur}, {textes.BITS.format(i.bits)}')
            self.pages.setText(textes.PAGES.format(i.pages) if i.pages > 1 else '')
            self.profil.dire('' if i.sans_profil else i.profil.nom)
            if i.sans_profil:
                mentions.append(textes.SANS_PROFIL)
        if self.vue.ecran.sans_profil:
            mentions.append(textes.ECRAN_SANS_PROFIL)
        if (i is not None and i.approchee) or self.vue.ecran.approchee:
            mentions.append(textes.APPROCHEE)
        self.pages.setVisible(bool(self.pages.text()))
        self.mentions.setText('   '.join(mentions))
        self._analyser()
        if self.infos_ouvertes:
            self.infos.montrer(i, self.vue.ecran)
        legende = ''
        if i is not None and self.vue.ecretage:
            legende = textes.CALCUL if i.marques is None else textes.LEGENDE_ECRETEES
        self.legende.dire(legende)
        self.legende.setVisible(bool(legende))
        self._ranger_etat()

    def _ranger_etat(self):
        """La légende et les mentions passent avant les dimensions et le profil, que le panneau redit."""
        i = self.vue.image
        reste = self.width() - PLACE_PIXEL - self.mentions.sizeHint().width() - 90
        if self.legende.complet:
            reste -= self.legende.sizeHint().width()
        self.dimensions.setVisible(i is not None and (not self.legende.complet
                                                      or reste >= self.dimensions.sizeHint().width()))
        self.profil.setVisible(not self.legende.complet
                               or reste - self.dimensions.sizeHint().width() >= self.profil.sizeHint().width())

    def _zoom_change(self):
        v = self.vue
        if v.image is None:
            self.zoom.setText('')
            un = tout = False
        else:
            z = v.zoom() * 100
            texte = f'{z:.0f}'
            if z < 10 or (texte == '100' and v.zoom() != 1):
                texte = f'{z:.1f}'.replace('.', ',')
            self.zoom.setText(f'{texte} %')
            un, tout = not v.ajuste and v.zoom() == 1, v.ajuste
        self.b_un.setChecked(un)
        self.b_ajuster.setChecked(tout)
        self._etat_outils()

    def _pixel(self, p):
        self.teinte.setVisible(p is not None)
        if p is None:
            self.pixel.setText('')
            return
        v = p['valeurs']
        if len(v) <= 2:
            texte = textes.PIXEL_GRIS.format(p['x'], p['y'], v[0])
        else:
            texte = textes.PIXEL_RVB.format(p['x'], p['y'], *v[:3])
        if len(v) in (2, 4):
            texte += textes.ALPHA.format(v[-1])
        self.pixel.setText(texte)
        self.teinte.setStyleSheet(f'background: #{p["couleur"]:06x}; border: 1px solid #464646; border-radius: 3px;')

    # écran et fond
    def actualiser_ecran(self):
        ecran = self.screen()
        nom = ecran.name() if ecran else ''
        if nom not in self._ecrans:
            trouve = self._profil_ecran(ecran)
            octets, source = trouve if isinstance(trouve, tuple) else (trouve, '')
            self._ecrans[nom] = rendu.Ecran(octets)
            self._ecrans[nom].source = source
        if self._ecrans[nom] is not self.vue.ecran:
            self.vue.changer_ecran(self._ecrans[nom])
        self._renseigner()

    def showEvent(self, e):
        super().showEvent(e)
        poignee = self.windowHandle()
        if poignee is not None and not getattr(self, '_suivi', False):
            self._suivi = True
            poignee.screenChanged.connect(lambda _: self.actualiser_ecran())
        self.actualiser_ecran()

    def basculer_fond(self):
        sombre = self.vue.fond == FOND_MOYEN
        self.vue.changer_fond(FOND_SOMBRE if sombre else FOND_MOYEN)
        self.preferences.setValue('fond_sombre', sombre)

    def plein_ecran(self):
        if self.vue.image is None and self.courant is None:
            return
        etat = self.windowState()
        if etat & Qt.WindowFullScreen:
            self.setWindowState(self._avant_plein)
        else:
            self._avant_plein = etat
            self.setWindowState(etat | Qt.WindowFullScreen)
        self._vide(self.courant is None)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange and hasattr(self, 'vue'):
            self._vide(self.courant is None)

    # menu
    def menu_image(self, pos):
        """Menu du clic droit ; `pos` : point visé dans la vue."""
        actions = {textes.MENU[0][0]: lambda: self.vue.un_pour_un(pos),
                   textes.MENU[1][0]: self.vue.tout,
                   textes.MENU[3][0]: lambda: QApplication.clipboard().setText(self.courant),
                   textes.MENU[4][0]: lambda: self.ouvrir_dossier(self.courant)}
        menu = Menu(self)
        for entree in textes.MENU:
            if entree is None:
                menu.addSeparator()
                continue
            libelle, touche = entree
            a = menu.addAction(libelle)
            a.setData(touche)
            a.triggered.connect(lambda _=False, f=actions[libelle]: f())
            a.setEnabled(self.vue.image is not None or libelle in (textes.MENU[3][0], textes.MENU[4][0]))
        return menu

    def ouvrir_menu(self, pos, ou):
        if self.dernier_menu is not None:
            self.dernier_menu.deleteLater()
        self.dernier_menu = self.menu_image(pos)
        self.dernier_menu.popup(ou)

    def ouvrir_dossier(self, chemin):
        systeme.ouvrir_dossier(chemin)

    # clavier
    def eventFilter(self, objet, e):
        if objet is self.vue:
            if e.type() in (QEvent.Enter, QEvent.Leave):
                visible = e.type() == QEvent.Enter and len(self.images) > 1
                self.b_prec.setVisible(visible)
                self.b_suiv.setVisible(visible)
            elif e.type() == QEvent.Resize:
                self._placer_flottants()
                y = (self.vue.height() - self.b_prec.height()) // 2
                self.b_prec.move(10, y)
                self.b_suiv.move(self.vue.width() - self.b_suiv.width() - 10, y)
        elif objet in (self.puce, self.pas):
            if e.type() == QEvent.LayoutRequest:
                self._placer_flottants()
        elif (e.type() == QEvent.KeyPress and isinstance(e, QKeyEvent) and isinstance(objet, QWidget)
              and objet.window() is self and not isinstance(objet, QMenu)):
            fleches = (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)
            if isinstance(objet, Curseur) and e.key() in fleches and not e.modifiers() & Qt.ShiftModifier:
                return False    # les flèches règlent le curseur qui a le clavier
            return self.touche(e)
        return False

    def touche(self, e):
        """Traite une touche ; rend vrai si elle est prise. Aucune n'écrit ni ne supprime."""
        k, code, mods = e.key(), e.nativeScanCode(), e.modifiers()
        ctrl, maj = bool(mods & Qt.ControlModifier), bool(mods & Qt.ShiftModifier)
        if mods & (Qt.AltModifier | Qt.MetaModifier):
            return False
        if self.aide.isVisible():    # rien n'agit derrière la liste
            if k in (Qt.Key_Escape, Qt.Key_F1):
                self.aide_raccourcis()
                return True
            return k not in (Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)
        # pavé sans verrouillage numérique : la touche reste Fin ou Inser
        position = code not in systeme.PAVE or k in (Qt.Key_0, Qt.Key_1)
        un = k == Qt.Key_1 or (code in systeme.CODES_UN and position)
        zero = k == Qt.Key_0 or (code in systeme.CODES_ZERO and position)
        if ctrl:
            if zero:
                self.vue.tout()
            elif un:
                self.vue.un_pour_un()
            elif k == Qt.Key_O:
                self.choisir()
            else:
                return False
            return True
        plein = bool(self.windowState() & Qt.WindowFullScreen)
        if k == Qt.Key_F1:
            self.aide_raccourcis()
            return True
        if k == Qt.Key_Escape:
            if plein:
                self.plein_ecran()
            return plein
        if self.courant is None:
            return False
        if un:
            self.vue.basculer(self.vue._pointeur)
        elif zero:
            self.vue.tout()
        elif maj and k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            dx, dy = {Qt.Key_Left: (1, 0), Qt.Key_Right: (-1, 0), Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}[k]
            largeur, hauteur = self.vue.taille()
            self.vue.deplacer(dx * largeur * PAS, dy * hauteur * PAS)
        elif k in (Qt.Key_Right, Qt.Key_PageDown):
            self.aller(1)
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.aller(-1)
        elif k == Qt.Key_Home:
            self.aller(index=0)
        elif k == Qt.Key_End:
            self.aller(index=-1)
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.vue.zoomer(FACTEUR)
        elif k == Qt.Key_Minus:
            self.vue.zoomer(1 / FACTEUR)
        elif k == Qt.Key_R:
            self.vue.tourner(GAUCHE if maj else DROITE)
        elif k == Qt.Key_H:
            self.vue.tourner(MIROIR_H)
        elif k == Qt.Key_V:
            self.vue.tourner(MIROIR_V)
        elif k == Qt.Key_N:
            self.basculer_negatif()
        elif k == Qt.Key_M:
            self.basculer_gris()
        elif k == Qt.Key_Backspace:
            self.vue.retablir()
        elif k == Qt.Key_G:
            self.basculer_grille()
        elif k == Qt.Key_K:
            self.basculer_garder()
        elif k == Qt.Key_I:
            self.basculer_infos()
        elif k == Qt.Key_B:
            self.basculer_fond()
        elif k in (Qt.Key_F, Qt.Key_F11):
            self.plein_ecran()
        elif k == Qt.Key_Menu or (maj and k == Qt.Key_F10):
            centre = self.vue.rect().center()
            self.ouvrir_menu(QPointF(centre), self.vue.mapToGlobal(centre))
        else:
            return False
        return True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.aide.setGeometry(self.rect())
        self._ranger_etat()

    # glisser-déposer
    @staticmethod
    def _fichier(e):
        return next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()), None)

    def dragEnterEvent(self, e):
        if self._fichier(e):
            e.acceptProposedAction()
            self.depot.setGeometry(self.rect().adjusted(14, 14, -14, -14))
            self.depot.show()
            self.depot.raise_()

    def dragLeaveEvent(self, _):
        self.depot.hide()

    def dropEvent(self, e):
        self.depot.hide()
        chemin = self._fichier(e)
        if chemin:
            e.acceptProposedAction()
            self.ouvrir(chemin)

    def closeEvent(self, e):
        if not self.windowState() & (Qt.WindowFullScreen | Qt.WindowMaximized):
            self.preferences.setValue('taille', self.size())
        QApplication.instance().removeEventFilter(self)
        self.chargeur.arreter()
        self.analyse.arreter()
        super().closeEvent(e)
