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

from depoli import chargeur, lecture, rendu, systeme, textes
from depoli.icones import icone
from depoli.vue import FACTEUR, FOND_MOYEN, FOND_SOMBRE, Vue

ICONES = Path(__file__).resolve().parent.parent / 'icones'
PAS = 0.15    # déplacement au clavier, en part de la fenêtre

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
QToolTip { background: #262626; color: #ededed; border: 1px solid #464646; }
"""


class Nom(QLabel):
    """Libellé abrégé quand la place manque."""

    def __init__(self):
        super().__init__()
        self.complet = ''
        self.setObjectName('nom')
        self.setMinimumWidth(1)

    def dire(self, texte):
        self.complet = texte
        self.updateGeometry()
        self._abreger()

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.complet) + 8, super().sizeHint().height())

    def resizeEvent(self, e):
        self._abreger()

    def _abreger(self):
        self.setText(self.fontMetrics().elidedText(self.complet, Qt.ElideMiddle, max(self.width() - 2, 0)))


class Menu(QMenu):
    """Touche affichée à droite, en plus léger."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(QColor('#9a9a9a'))
        for a in self.actions():
            if a.data():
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

        self._construire()
        fond = FOND_SOMBRE if self.preferences.value('fond_sombre', False, bool) else FOND_MOYEN
        self.vue.fond = fond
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
        h.addWidget(self.b_plein)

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

        self.bas, b = self._barre('bas')
        self.b_un = self._bouton(textes.UN, self.vue.un_pour_un, textes.UN_TOUCHE, nom='un')
        self.b_ajuster = self._bouton(textes.AJUSTER, self.vue.tout, textes.AJUSTER_TOUCHE)
        for bouton in (self.b_un, self.b_ajuster):
            bouton.setCheckable(True)
        self.zoom = QLabel()
        self.zoom.setObjectName('discret')
        self.zoom.setMinimumWidth(62)
        self.zoom.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        b.addWidget(self.b_un)
        b.addWidget(self.b_ajuster)
        b.addWidget(self.zoom)
        b.addStretch(1)

        self.etat, e = self._barre('etat', (14, 5, 14, 5), 18)
        self.teinte = QFrame()
        self.teinte.setFixedSize(12, 12)
        self.pixel, self.dimensions, self.pages, self.profil = QLabel(), QLabel(), QLabel(), Nom()
        self.profil.setObjectName('discret')
        self.mentions = QLabel()
        e.addWidget(self.teinte)
        e.addSpacing(-12)
        e.addWidget(self.pixel)
        e.addWidget(self.dimensions)
        e.addWidget(self.pages)
        e.addWidget(self.profil)
        e.addStretch(1)
        e.addWidget(self.mentions)
        self.teinte.hide()

        self.accueil = Accueil(self.choisir)
        boite = QVBoxLayout(self)
        boite.setContentsMargins(0, 0, 0, 0)
        boite.setSpacing(0)
        for w in (self.haut, self.vue, self.accueil, self.bas, self.etat):
            boite.addWidget(w, 1 if w in (self.vue, self.accueil) else 0)
        self.depot = Depot(self)
        self.vue.installEventFilter(self)

    def _vide(self, vide):
        plein = bool(self.windowState() & Qt.WindowFullScreen)
        for w in (self.haut, self.bas, self.etat):
            w.setVisible(not vide and not plein)
        self.accueil.setVisible(vide)
        self.vue.setVisible(not vide)

    # navigation
    def ouvrir(self, chemin):
        chemin = os.path.abspath(chemin)
        if os.path.dirname(chemin) != os.path.dirname(self.courant or ''):
            self.images = []
        self._vide(False)
        self._choisir_courant(chemin)
        self.setFocus()

    def _choisir_courant(self, chemin):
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
            relu = self.vue.image is not None and self.vue.image.chemin == chemin
            self._afficher(resultat, garder=relu)

    def _afficher(self, image, garder=False):
        self.vue.montrer(image, garder)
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
            self._ecrans[nom] = rendu.Ecran(self._profil_ecran(ecran))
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
                y = (self.vue.height() - self.b_prec.height()) // 2
                self.b_prec.move(10, y)
                self.b_suiv.move(self.vue.width() - self.b_suiv.width() - 10, y)
        elif (e.type() == QEvent.KeyPress and isinstance(e, QKeyEvent) and isinstance(objet, QWidget)
              and objet.window() is self and not isinstance(objet, QMenu)):
            return self.touche(e)
        return False

    def touche(self, e):
        """Traite une touche ; rend vrai si elle est prise. Aucune n'écrit ni ne supprime."""
        k, code, mods = e.key(), e.nativeScanCode(), e.modifiers()
        ctrl, maj = bool(mods & Qt.ControlModifier), bool(mods & Qt.ShiftModifier)
        if mods & (Qt.AltModifier | Qt.MetaModifier):
            return False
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
        super().closeEvent(e)
