"""La fenêtre : barres, écran sans image, menu, clavier, navigation."""
import math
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

from depoli import analyse, chargeur, copie, lecture, rendu, rti, systeme, textes, zones
from depoli.dossier import nom as nom_affiche
from depoli.enregistrement import Avis, Dialogue, Ecriture
from depoli.icones import icone
from depoli.panneaux import Aide, Barre, Curseur, Disque, Etiquette, Infos, Lampe, Nom, Rideau, groupe
from depoli.vue import COTE, DROITE, FACTEUR, FOND_MOYEN, FOND_SOMBRE, GAUCHE, MIROIR_H, MIROIR_V, RIDEAU, Vue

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
QDialog { background: #262626; }
QCheckBox { color: #ededed; spacing: 9px; padding: 4px 0; }
QCheckBox:disabled { color: #6e6e6e; }
QDialog QFrame#dialogue { border-radius: 0; }
QPushButton:disabled { color: #6e6e6e; }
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
QWidget#segment { background: #1e1e1e; border-radius: 8px; }
QWidget#etiquette { background: #262626; border: 2px solid #262626; border-radius: 8px; }
QWidget#etiquette[actif="true"] { border-color: #d0d0d0; }
QWidget#etiquette QPushButton { font-size: 13px; min-height: 22px; padding: 1px 6px; }
"""


class Menu(QMenu):
    """Touche, ou nom de fichier, affiché à droite en plus léger."""

    def elargir(self):
        """Libellé et valeur de droite tiennent sur une ligne."""
        m = self.fontMetrics()
        self.setMinimumWidth(max((m.horizontalAdvance(a.text()) + m.horizontalAdvance(a.data()) + 80
                                  for a in self.actions() if a.data()), default=0))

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

        self.chemins = [None, None]    # image de chaque côté ; le second ne sert qu'en comparaison
        self._montre = [None, None]    # chemin dont chaque côté montre l'image ou l'erreur
        self.dossiers = {}             # dossier -> images, pour les côtés affichés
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
        self.lecteur = zones.Lecteur()
        self.lecteur.arrive.connect(self._zone_lue, Qt.QueuedConnection)
        self.ecriture = Ecriture()
        self.ecriture.fini.connect(self._copie_finie, Qt.QueuedConnection)
        self.dialogue_copie = None
        self.garder = False
        self.infos_ouvertes = False
        self._rendus = []

        self._construire()
        fond = FOND_SOMBRE if self.preferences.value('fond_sombre', False, bool) else FOND_MOYEN
        self.vue.fond = fond
        self.vue.colonnes = self.preferences.value('grille_colonnes', self.vue.colonnes, int)
        self.vue.rangees = self.preferences.value('grille_rangees', self.vue.rangees, int)
        self.vue.quadriller()    # borne les nombres relus
        self.resize(self.preferences.value('taille', QSize(1280, 800), QSize))
        self._vide(True)
        QApplication.instance().installEventFilter(self)

    # côtés
    @property
    def courant(self):
        return self.chemins[self.vue.actif]

    @property
    def images(self):
        """Images du dossier du côté actif."""
        return self.dossiers.get(os.path.dirname(self.courant or ''), [])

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
        self.b_copie = self._bouton(textes.COPIE_MENU, self.enregistrer_copie)
        boite.addWidget(self.b_copie)
        self.avis = Avis(v, self.ecriture_annuler)
        self.avis.installEventFilter(self)
        self.avis.annuler.clicked.connect(lambda _=False: self.setFocus())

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
        self.lampe = Lampe(v)
        for w in (self.puce, self.pas, self.lampe):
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
        self.b_comparer = self._outil(textes.COMPARER, self.basculer_comparaison, textes.COMPARER_BULLE,
                                      'comparer')
        self.b_cote = self._bouton(textes.COTE_A_COTE, lambda: self.disposer(COTE))
        self.b_rideau = self._bouton(textes.RIDEAU, lambda: self.disposer(RIDEAU))
        for b in (self.b_cote, self.b_rideau):
            b.setCheckable(True)
        self.segment = groupe(self.b_cote, self.b_rideau, ecart=2)
        self.segment.setObjectName('segment')
        self.segment.setAttribute(Qt.WA_StyledBackground)
        self.segment.hide()
        h.addWidget(self.segment)
        for b in (self.b_comparer, self.b_infos, self.b_plein, self.b_aide):
            h.addWidget(b)

        self.vue = Vue()
        self.vue.change.connect(self._zoom_change)
        self.vue.survol.connect(self._pixel)
        self.vue.menu.connect(self.ouvrir_menu)
        self.vue.actif_change.connect(self._actif_change)
        self.vue.lecteur = self.lecteur
        self.vue.lecture_change.connect(self._renseigner, Qt.QueuedConnection)
        self.etiquettes = [Etiquette(self.vue, lambda k=k: self.vue.activer(k), lambda k=k: self.changer(k))
                           for k in (0, 1)]
        self.rideau = Rideau(self.vue)
        self.rideau.tire.connect(self.vue.tirer)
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
        self.direction = QLabel()
        self.direction.hide()
        self.mentions = QLabel()
        e.addWidget(self.teinte)
        e.addSpacing(-12)
        e.addWidget(self.pixel)
        e.addWidget(self.dimensions)
        e.addWidget(self.pages)
        e.addWidget(self.profil)
        e.addStretch(1)
        e.addWidget(self.direction)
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
    @staticmethod
    def _chemin(chemin):
        """Chemin absolu ; un dossier Relight s'ouvre par son info.json."""
        chemin = os.path.abspath(chemin)
        return (rti.info_dans(chemin) or chemin) if os.path.isdir(chemin) else chemin

    def ouvrir(self, chemin):
        chemin = self._chemin(chemin)
        if self.vue.mode:
            self._quitter_comparaison()
        self._vide(False)
        self._choisir_courant(chemin)
        self.setFocus()

    def _choisir_courant(self, chemin):
        """Change l'image du côté actif."""
        if chemin != self.courant and not self.garder and not self.vue.mode:
            self.vue.reinitialiser()
        self.chemins[self.vue.actif] = chemin
        self._nommer()
        self._demander()
        self.chargeur.lister(chemin)

    def _nommer(self):
        """Nom, titre et position suivent le côté actif."""
        titre = nom_affiche(self.courant)
        self.nom.dire(titre)
        self.setWindowTitle(f'{titre} - {textes.APPLICATION}')
        self._placer_position()
        self._placer_flottants()

    def _actif_change(self):
        self._nommer()
        self._demander()
        self._renseigner()

    def _voisine(self, k, pas):
        """Image suivante (pas = 1) ou précédente du dossier du côté `k`, en sautant les images affichées."""
        chemin = self.chemins[k]
        images = self.dossiers.get(os.path.dirname(chemin), [])
        if chemin not in images:
            return None
        affichees = (chemin, self.chemins[1 - k] if self.vue.mode else None)
        i = images.index(chemin)
        for n in (1, 2):
            voisine = images[(i + n * pas) % len(images)]
            if voisine not in affichees:
                return voisine
        return None

    def _demander(self):
        a = self.vue.actif
        voisines = [c for c in (self._voisine(a, 1), self._voisine(a, -1)) if c]
        image = self.chargeur.demander(self.courant, voisines, self.chemins[1 - a] if self.vue.mode else None)
        for k in self.vue.cotes():
            chemin = self.chemins[k]
            trouvee = image if k == a else self.chargeur.image(chemin)
            if trouvee is not None:
                self._montre[k] = chemin
                if trouvee is not self.vue.images[k]:
                    self._afficher(trouvee, k)
            elif self._montre[k] != chemin:
                self.vue.vider(textes.LECTURE, k)
                self._renseigner()

    def _recu(self, chemin, resultat):
        for k in self.vue.cotes():
            if chemin != self.chemins[k]:
                continue    # chargement périmé, ou de l'autre côté
            self._montre[k] = chemin
            if isinstance(resultat, lecture.Illisible):
                self.vue.vider(textes.ILLISIBLE.format(nom_affiche(chemin), resultat), k)
                self._renseigner()
            elif resultat is not self.vue.images[k]:
                self._afficher(resultat, k)

    def _afficher(self, image, k):
        self.vue.montrer(image, k)
        self._renseigner()

    def _zone_lue(self, image):
        for k in self.vue.cotes():
            if self.vue.images[k] is image and image.erreur:
                self.vue.vider(textes.ILLISIBLE.format(os.path.basename(image.chemin),
                                                       textes.DEFECTUEUX.format(image.erreur)), k)
                self._renseigner()
            elif self.vue.images[k] is image:
                self.vue.actualiser()

    def _abandonner(self):
        """Arrête les lectures et calculs des images qui ne sont plus à l'écran."""
        montrees = [i for i in self.vue.images if i is not None]
        self.lecteur.garder(montrees)
        self.analyse.garder(montrees)

    def _liste_recue(self, chemin, images):
        utiles = {os.path.dirname(c) for c in self.chemins if c}
        dossier = os.path.dirname(chemin)
        if dossier not in utiles or chemin not in images:
            return
        self.dossiers = {d: v for d, v in self.dossiers.items() if d in utiles}
        self.dossiers[dossier] = images
        self._placer_position()
        self._demander()
        self._placer_flottants()

    def aller(self, pas=0, index=None):
        """Fait défiler le côté actif dans son dossier."""
        images = self.images
        if self.courant not in images:
            return
        if index is None:
            chemin = self._voisine(self.vue.actif, pas)
        else:
            chemin = images[index % len(images)]
            if self.vue.mode and chemin == self.chemins[1 - self.vue.actif]:
                chemin = images[(index + (1 if index >= 0 else -1)) % len(images)]
        if chemin and chemin != self.courant:
            self._choisir_courant(chemin)

    # comparaison
    def comparer(self, chemin):
        """Hors comparaison, `chemin` arrive à droite ; en comparaison, il remplace le côté actif."""
        chemin = self._chemin(chemin)
        if not self.vue.mode:
            self._montre[1] = None
            self.chemins[1] = chemin
            self.vue.comparer()
            self._vide(False)
        self._choisir_courant(chemin)
        self._renseigner()
        self.setFocus()

    def comparer_deux(self, gauche, droite):
        mode = self.vue.mode or COTE
        self.ouvrir(gauche)
        self.comparer(droite)
        self.disposer(mode)

    def _quitter_comparaison(self):
        a = self.vue.actif
        self.chemins = [self.chemins[a], None]
        self._montre = [self._montre[a], None]
        self.vue.seul()
        self._etat_outils()

    def fermer_comparaison(self):
        """L'image du côté actif reste affichée."""
        self._quitter_comparaison()
        self._actif_change()
        self.setFocus()

    def basculer_comparaison(self):
        if self.vue.mode:
            self.fermer_comparaison()
            return
        self._etat_outils()    # le clic a coché le bouton
        coin = self.b_comparer.mapToGlobal(self.b_comparer.rect().bottomLeft())
        self.ouvrir_choix(coin)

    def disposer(self, mode):
        self.vue.disposer(mode)
        self._etat_outils()

    def menu_choix(self):
        """Image à comparer : la voisine dans le dossier du côté actif, ou un fichier."""
        menu = Menu(self)
        a = self.vue.actif
        # le même RTI sous une autre lumière : celui de l'autre côté, ou celui qui est affiché
        meme = 1 - a if self.vue.mode else 0
        if isinstance(self.vue.images[meme], rti.Rti):
            menu.addAction(textes.MEME_IMAGE).triggered.connect(
                lambda _=False, c=self.chemins[meme]: self.comparer(c))
        for libelle, pas in ((textes.SUIVANTE, 1), (textes.PRECEDENTE, -1)):
            chemin = self._voisine(a, pas)
            if chemin:
                action = menu.addAction(libelle)
                action.setData(menu.fontMetrics().elidedText(nom_affiche(chemin), Qt.ElideMiddle, 260))
                action.triggered.connect(lambda _=False, c=chemin: self.comparer(c))
        if menu.actions():
            menu.addSeparator()
        menu.addAction(textes.CHOISIR_FICHIER).triggered.connect(lambda _=False: self._choisir_a_comparer())
        menu.elargir()
        return menu

    def _choisir_a_comparer(self):
        chemin = self.demander_fichier()
        if chemin:
            self.comparer(chemin)

    def ouvrir_choix(self, ou):
        self._montrer_menu(self.menu_choix(), ou)

    def changer(self, k):
        """« Changer… » sous la vue `k`."""
        self.vue.activer(k)
        e = self.etiquettes[k]
        self.ouvrir_choix(e.mapToGlobal(e.rect().topLeft()))

    def _montrer_menu(self, menu, ou):
        if self.dernier_menu is not None:
            self.dernier_menu.deleteLater()
        self.dernier_menu = menu
        menu.popup(ou)

    def choisir(self):
        chemin = self.demander_fichier()
        if chemin:
            self.ouvrir(chemin)

    def demander_fichier(self):
        dossier = os.path.dirname(self.courant) if self.courant else ''
        d = QFileDialog(self, textes.TITRE_OUVRIR, dossier, textes.FILTRE)
        d.setFileMode(QFileDialog.ExistingFile)
        d.setLabelText(QFileDialog.Accept, textes.OUVRIR)
        d.setLabelText(QFileDialog.Reject, textes.COPIE_ANNULER)
        return d.selectedFiles()[0] if d.exec() else ''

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
        """Demande l'histogramme et les zones écrêtées quand ils sont à montrer.

        Image lue par zones : toujours, pour ses niveaux réduits exacts. Aperçu : rien, l'image complète suit."""
        a = self.vue.actif
        cotes = (a, 1 - a) if self.vue.ecretage else (a,) if self.infos_ouvertes else ()
        voulues = [self.vue.images[k] for k in cotes]
        voulues += [i for i in self.vue.images if isinstance(i, zones.ImageZones)]
        for i in voulues:
            if i is not None and not i.apercu and i.marques is None:
                self.analyse.demander(i)

    def _analyse_faite(self, image, reussie):
        if image not in self.vue.images:
            return
        if isinstance(image, zones.ImageZones):
            if image.erreur:
                self._zone_lue(image)
                return
        elif not reussie:
            self.legende.dire(textes.MEMOIRE)
            return
        if self.vue.ecretage or isinstance(image, zones.ImageZones):
            self.vue.actualiser()
        self._renseigner()

    # enregistrer une copie
    def copie_possible(self):
        return not copie.empeche(self.vue.image) and not self.ecriture.occupe()

    def enregistrer_copie(self):
        """Dialogue pour l'image du côté actif."""
        if not self.copie_possible():
            return
        if self.dialogue_copie is not None:
            self.dialogue_copie.deleteLater()
        image = self.vue.montree(self.vue.actif)    # un RTI : sous la lumière de ce moment
        self.dialogue_copie = Dialogue(self, image, self.vue.pose, self.vue.reglages)
        self.dialogue_copie.accepted.connect(self._lancer_copie)
        self.dialogue_copie.open()

    def _lancer_copie(self):
        d = self.dialogue_copie
        if self.ecriture.occupe():
            return
        self.avis.dire(textes.COPIE_EN_COURS, en_cours=True)
        self.ecriture.lancer(d.image, d.destination, *d.choix())
        self._etat_outils()
        self.setFocus()

    def ecriture_annuler(self):
        self.ecriture.annuler()

    def _copie_finie(self, resultat):
        self.ecriture.termine()
        if resultat is None:
            self.avis.hide()
        elif isinstance(resultat, copie.Echec):
            self.avis.dire(textes.COPIE_ECHEC.format(resultat))
        else:
            self.avis.dire(textes.COPIE_FAITE.format(os.path.basename(resultat)), bref=True)
            for chemin in self.chemins:    # la copie entre dans la liste du dossier affiché
                if chemin and os.path.dirname(chemin) == os.path.dirname(resultat):
                    self.chargeur.lister(chemin)
                    break
        self._etat_outils()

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
        self.b_comparer.setChecked(bool(v.mode))
        self.segment.setVisible(bool(v.mode))
        self.b_cote.setChecked(v.mode == COTE)
        self.b_rideau.setChecked(v.mode == RIDEAU)
        self.puce.setVisible(v.ref is not None and v.modifie and not plein)
        self.b_copie.setEnabled(self.copie_possible())
        eclaire = v.cote_lumiere is not None
        if eclaire:
            self.lampe.montrer(v)
        self.lampe.setVisible(eclaire and not plein)
        self._diriger()
        self.pas.setVisible(v.ref is not None and v.grille and not plein)
        self._placer_flottants()

    def _placer_flottants(self):
        self.puce.adjustSize()
        self.puce.move(12, 12)
        self.avis.adjustSize()
        self.avis.move(12, self.puce.y() + self.puce.height() + 8 if self.puce.isVisibleTo(self.vue) else 12)
        self.pas.adjustSize()
        v = self.vue
        self.lampe.adjustSize()
        self.lampe.move(v.width() - self.lampe.width() - 12, 12)
        self.pas.move((v.width() - self.pas.width()) // 2, v.height() - self.pas.height() - 12)
        for k, e in enumerate(self.etiquettes):
            chemin = self.chemins[k]
            e.setVisible(bool(v.mode) and chemin is not None)
            if not v.mode or chemin is None:
                continue
            e.dire(nom_affiche(chemin), k == v.actif, int(v.width() * .46))
            x = 12 if k == 0 else v.width() - e.width() - 12
            e.move(x, v.height() - e.height() - 12)
            if self.pas.geometry().intersects(e.geometry()):
                self.pas.move(self.pas.x(), e.y() - self.pas.height() - 8)
        self.rideau.setVisible(v.mode == RIDEAU)
        if v.mode == RIDEAU:
            self.rideau.placer(v.rect_cote(1).left())
            self.rideau.raise_()

    def _diriger(self):
        """Direction de la lumière en barre d'état : azimut horaire depuis le haut, hauteur sur l'image."""
        k = self.vue.cote_lumiere
        texte = ''
        if k is not None:
            x, y = self.vue.direction(k)
            azimut = round(math.degrees(math.atan2(x, y))) % 360
            hauteur = round(math.degrees(math.acos(min(math.hypot(x, y), 1.0))))
            texte = textes.DIRECTION.format(azimut, hauteur)
        self.direction.setText(texte)
        self.direction.setVisible(bool(texte))

    # affichage des informations
    def _placer_position(self):
        connue = self.courant in self.images
        self.position.setText(f'{self.images.index(self.courant) + 1} / {len(self.images)}' if connue else '')

    def _renseigner(self):
        self._abandonner()
        i = self.vue.image
        mentions = []
        montrees = [x for x in self.vue.images if x is not None]
        etats = [getattr(x, 'etat', (False, False)) for x in montrees]    # (zone attendue, niveau approché)
        if any(x.apercu for x in montrees) or any(e[1] for e in etats):
            mentions.append(textes.APERCU)
        if any(e[0] for e in etats):
            mentions.append(textes.LECTURE)
        if any(x.nef for x in montrees):
            mentions.append(textes.APERCU_NEF)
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
        rendus = {self.vue.rendus[k] for k in self.vue.cotes_rti()}
        if rti.REFLETS in rendus:
            mentions.append(textes.MENTION_REFLETS)
        if rti.RELIEF in rendus:
            mentions.append(textes.MENTION_RELIEF)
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
        affichees = [x for x in self.vue.images if x is not None and not isinstance(x, rti.Rti)]
        if self.vue.ecretage and self.vue.cotes_rti() and not affichees:
            legende = textes.ECRETEES_RTI
        if affichees and self.vue.ecretage:
            sans = [x for x in affichees if x.marques is None]
            if not sans:
                legende = textes.LEGENDE_ECRETEES
            elif all(getattr(x, 'indisponible', False) for x in sans):
                legende = textes.ECRETEES_ABSENTES
            else:
                legende = textes.CALCUL
        self.legende.dire(legende)
        self.legende.setVisible(bool(legende))
        self._ranger_etat()

    def _ranger_etat(self):
        """La légende et les mentions passent avant les dimensions et le profil, que le panneau redit."""
        i = self.vue.image
        reste = self.width() - PLACE_PIXEL - self.mentions.sizeHint().width() - 90
        if self.direction.text():
            reste -= self.direction.sizeHint().width()
        if self.legende.complet:
            reste -= self.legende.sizeHint().width()
        serre = bool(self.legende.complet or self.direction.text())
        self.dimensions.setVisible(i is not None and (not serre or reste >= self.dimensions.sizeHint().width()))
        self.profil.setVisible(not serre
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
        rendus = [v.rendus[k] for k in v.cotes_rti()]    # les mentions les disent
        if rendus != self._rendus:
            self._rendus = rendus
            self._renseigner()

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
        if p['nef']:
            texte = textes.PIXEL_NEF.format(texte)
        if p['calcule']:
            texte = textes.PIXEL_CALCULE.format(texte)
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
        chemin, ou = self.courant, self.vue.mapToGlobal(pos.toPoint() if isinstance(pos, QPointF) else pos)
        entrees = (
            (textes.MENU_UN, '1', lambda: self.vue.un_pour_un(pos)),
            (textes.MENU_ENTIERE, 'Ctrl+0', self.vue.tout),
            None,
            (textes.CHANGER_IMAGE if self.vue.mode else textes.COMPARER_AVEC, 'C', lambda: self.ouvrir_choix(ou)),
            None,
            (textes.COPIE_MENU, '', self.enregistrer_copie),
            None,
            (textes.COPIER, '', lambda: QApplication.clipboard().setText(chemin)),
            (textes.DOSSIER, '', lambda: self.ouvrir_dossier(chemin)),
        )
        menu = Menu(self)
        for entree in entrees:
            if entree is None:
                menu.addSeparator()
                continue
            libelle, touche, action = entree
            a = menu.addAction(libelle)
            a.setData(touche)
            a.triggered.connect(lambda _=False, f=action: f())
            a.setEnabled(self.vue.image is not None or libelle not in (textes.MENU_UN, textes.MENU_ENTIERE))
            if libelle == textes.COPIE_MENU:
                a.setEnabled(self.copie_possible())
        return menu

    def ouvrir_menu(self, pos, ou):
        self._montrer_menu(self.menu_image(pos), ou)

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
        elif objet in (self.puce, self.pas, self.avis, self.lampe):
            if e.type() == QEvent.LayoutRequest:
                self._placer_flottants()
        elif (e.type() == QEvent.KeyPress and isinstance(e, QKeyEvent) and isinstance(objet, QWidget)
              and objet.window() is self and not isinstance(objet, QMenu)):
            fleches = (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)
            regle = isinstance(objet, Curseur | Rideau | Disque)
            if regle and e.key() in fleches and not e.modifiers() & Qt.ShiftModifier:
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
            elif self.vue.mode:
                self.fermer_comparaison()
            else:
                return False
            return True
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
        elif k == Qt.Key_C:
            self.basculer_comparaison()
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
    def _fichiers(e):
        return [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]

    def zones(self, n):
        """Textes des zones proposées pour `n` fichiers : une, ou la moitié gauche puis la droite."""
        if n == 2:
            return [textes.COMPARER_DEUX]
        if n > 2 or self.courant is None:
            return [textes.OUVRIR]
        if self.vue.mode:
            return [textes.REMPLACER.format(nom_affiche(c)) for c in self.chemins]
        return [textes.OUVRIR, textes.COMPARER]

    def _visee(self, zones, e):
        return int(len(zones) > 1 and e.position().x() >= self.width() / 2)

    def dragEnterEvent(self, e):
        if self._fichiers(e):
            self.depot.setGeometry(self.rect().adjusted(14, 14, -14, -14))
            self.dragMoveEvent(e)

    def dragMoveEvent(self, e):
        fichiers = self._fichiers(e)
        if fichiers:
            e.acceptProposedAction()
            zones = self.zones(len(fichiers))
            self.depot.montrer(zones, self._visee(zones, e))

    def dragLeaveEvent(self, _):
        self.depot.hide()

    def dropEvent(self, e):
        self.depot.hide()
        fichiers = self._fichiers(e)
        if not fichiers:
            return
        e.acceptProposedAction()
        zones = self.zones(len(fichiers))
        visee = self._visee(zones, e)
        if len(fichiers) == 2:
            self.comparer_deux(*fichiers)
        elif len(zones) == 1:
            self.ouvrir(fichiers[0])
        elif self.vue.mode:
            self.vue.activer(visee)
            self.comparer(fichiers[0])
        elif visee:
            self.comparer(fichiers[0])
        else:
            self.ouvrir(fichiers[0])

    def closeEvent(self, e):
        if not self.windowState() & (Qt.WindowFullScreen | Qt.WindowMaximized):
            self.preferences.setValue('taille', self.size())
        QApplication.instance().removeEventFilter(self)
        self.arreter()
        super().closeEvent(e)

    def arreter(self):
        """Arrête les fils de lecture, de calcul et d'écriture (le fichier provisoire est retiré)."""
        self.ecriture.arreter()
        self.chargeur.arreter()
        self.analyse.arreter()
        self.lecteur.arreter()
