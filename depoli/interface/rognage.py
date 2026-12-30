"""Outil « Rogner » : le cadre de chaque image, sa souris, son tracé et son panneau. Calcul : cadre.py.

Le cadre est gardé en pixels de l'image, avant la pose ; la souris, les flèches et les champs le lisent et
l'écrivent sous la pose, comme on le voit."""
import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QGridLayout, QLineEdit, QVBoxLayout, QWidget

from depoli import cadre as cadres
from depoli import textes
from depoli.interface import dessin
from depoli.interface.widgets import bouton, discret, titre
from depoli.lecture import rti
from depoli.orientation import DROIT

PRISE = 7    # pixels logiques autour d'un côté
CURSEURS = {'g': Qt.SizeHorCursor, 'd': Qt.SizeHorCursor, 'h': Qt.SizeVerCursor, 'b': Qt.SizeVerCursor,
            'hg': Qt.SizeFDiagCursor, 'bd': Qt.SizeFDiagCursor, 'hd': Qt.SizeBDiagCursor,
            'bg': Qt.SizeBDiagCursor, cadres.DEDANS: Qt.SizeAllCursor, None: Qt.CrossCursor}


class Rognage:
    """État de l'outil. Les cadres restent en mémoire, par image, le temps de la séance."""

    def __init__(self, vue):
        self.vue = vue
        self.actif = False
        self.cadres = {}
        self.espace = False       # tenue : glisser déplace la vue
        self._pan = None          # dernière position d'un déplacement de la vue
        self._geste = None        # (poignée, position, point d'image, cadre et image au moment de l'appui)
        self._glisse = False

    # image visée
    @property
    def image(self):
        """L'image à rogner : affichée, ou trop grande pour l'être."""
        v = self.vue
        return None if v.mode else v.images[0] or v.hors[0]

    def possible(self):
        image = self.image
        return (image is not None and not isinstance(image, rti.Rti) and not image.apercu_appareil
                and not image.vectoriel
                and not (image.origine and image.origine.copie))

    @property
    def en_cours(self):
        return self.actif and self.possible()

    @property
    def montre(self):
        """Vrai si le cadre se trace à la souris."""
        return self.en_cours and self.vue.images[0] is not None

    def activer(self, actif):
        if actif and not self.possible() or actif == self.actif:
            return
        self.actif = actif
        self.lacher_tout()
        self.vue.update()
        self.vue.change.emit()

    def lacher_tout(self):
        self.espace, self._pan, self._geste = False, None, None
        self.curseur()

    # cadre
    @staticmethod
    def _cle(image):
        return image.chemin, image.largeur, image.hauteur, image.signature

    def cadre_de(self, image):
        return None if image is None else self.cadres.get(self._cle(image))

    @property
    def cadre(self):
        """Cadre de l'image visée, avant la pose, ou None."""
        return self.cadre_de(self.image)

    def pose(self):
        return self.vue.aides[0].pose if self.vue.images[0] is not None else DROIT

    def dims(self):
        return cadres.tournees(self.pose(), self.image.largeur, self.image.hauteur)

    def vu(self):
        """Le cadre sous la pose, ou None."""
        c = self.cadre
        return None if c is None else cadres.tourner(c, self.pose(), self.image.largeur, self.image.hauteur)

    def poser_vu(self, c):
        """Garde un cadre donné sous la pose."""
        cle = self._cle(self.image)
        garde = cadres.detourner(c, self.pose(), self.image.largeur, self.image.hauteur)
        if self.cadres.get(cle) != garde:
            self.cadres[cle] = garde
            self.vue.update()
            self.vue.change.emit()

    def remplace(self, resultat):
        """Le fichier a été réécrit : un cadre écrit n'a plus de sens ; un cadre non écrit suit la pose écrite."""
        for cle in [c for c in self.cadres if c[0] == resultat.chemin]:
            chemin, w, h, signature = cle
            cadre = self.cadres.pop(cle)
            if resultat.cadre is None and signature == resultat.avant:
                nouveau = (chemin, *cadres.tournees(resultat.pose, w, h), resultat.apres)
                self.cadres[nouveau] = cadres.tourner(cadre, resultat.pose, w, h)
        self._geste = None

    def retirer(self):
        if self.image is not None and self.cadres.pop(self._cle(self.image), None) is not None:
            self._geste = None
            self.vue.update()
            self.vue.change.emit()

    def saisir(self, champ, valeur):
        w, h = self.dims()
        self.poser_vu(cadres.saisir(self.vu() or cadres.Cadre(0, 0, w, h), champ, valeur, w, h))

    def fleche(self, dx, dy):
        self.poser_vu(cadres.deplacer(self.vu(), dx, dy, *self.dims()))

    # géométrie à l'écran, en pixels physiques
    def _rectangle(self, c):
        """(x0, y0, x1, y1) des pixels d'écran dont le centre tombe dans le cadre vu `c`, comme le noyau."""
        (ox, oy), z = self.vue.origine(0), self.vue.zoom(0)
        return (math.ceil(ox + z * c.x - .5), math.ceil(oy + z * c.y - .5),
                math.ceil(ox + z * (c.x + c.largeur) - .5), math.ceil(oy + z * (c.y + c.hauteur) - .5))

    def vise(self, pos):
        c = self.vu()
        if c is None:
            return None
        d = self.vue.devicePixelRatioF()
        return cadres.viser(self._rectangle(c), (pos.x() * d, pos.y() * d), PRISE * d)

    def peindre(self, p, decalage):
        c = self.vu() if self.montre else None
        if c is None:
            return
        v = self.vue
        (_, _, s0, s1), (r0, r1) = v.volet(0), v.bande(0)
        image = self._rectangle(cadres.Cadre(0, 0, *self.dims()))
        dessin.cadre(p, image, self._rectangle(c), QRectF(s0, r0, s1 - s0, r1 - r0), v.devicePixelRatioF(),
                     decalage)

    # souris : chaque méthode rend vrai quand l'outil prend l'événement
    def curseur(self, pos=None):
        if not self.montre:
            self.vue._curseur()
        elif self._pan is not None:
            self.vue.setCursor(Qt.ClosedHandCursor)
        elif self.espace:
            self.vue.setCursor(Qt.OpenHandCursor)
        elif self._geste is not None and self._glisse:
            self.vue.setCursor(CURSEURS.get(self._geste[0], Qt.CrossCursor))
        else:
            self.vue.setCursor(CURSEURS[None if pos is None else self.vise(pos)])

    def presser(self, e):
        if not self.montre:
            return False
        bouton_, mods = e.button(), e.modifiers()
        if bouton_ == Qt.MiddleButton or bouton_ == Qt.LeftButton and self.espace:
            self._pan = e.position()
        elif bouton_ != Qt.LeftButton or mods & Qt.ControlModifier or (
                mods & Qt.ShiftModifier and self.vue.aides[0].pipette):
            return False
        else:
            self._geste = (self.vise(e.position()), e.position(), self.vue.point_vue(e.position(), 0), self.vu(),
                           self._cle(self.image))
            self._glisse = False
        self.curseur(e.position())
        return True

    def bouger(self, e):
        if not self.montre:
            return False
        if self._pan is not None:
            delta = (e.position() - self._pan) * self.vue.devicePixelRatioF()
            self._pan = e.position()
            self.vue.deplacer(delta.x(), delta.y())
            return True
        if self._geste is None:
            self.curseur(e.position())
            return False
        poignee, appui, depart, origine, cle = self._geste
        if cle != self._cle(self.image):    # l'image a changé pendant le geste
            self._geste = None
            return True
        # un côté saisi suit dès le premier pixel ; ailleurs, un clic qui tremble reste un clic
        seuil = 1 if poignee not in (None, cadres.DEDANS) else 4
        if not self._glisse and (e.position() - appui).manhattanLength() < seuil:
            return True
        self._glisse = True
        ici = self.vue.point_vue(e.position(), 0)
        w, h = self.dims()
        if poignee is None:
            self.poser_vu(cadres.tracer(_pixel(depart), _pixel(ici), w, h))
        else:
            dx, dy = (math.floor(b - a + .5) for a, b in zip(depart, ici, strict=True))
            if poignee == cadres.DEDANS:
                self.poser_vu(cadres.deplacer(origine, dx, dy, w, h))
            else:
                self.poser_vu(cadres.tirer(origine, poignee, dx, dy, w, h))
        self.curseur(e.position())
        return True

    def relacher(self, e):
        """'clic' : appui sans mouvement, hors des côtés, que la vue traite comme ailleurs."""
        if self._pan is not None and e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._pan = None
        elif self._geste is not None and e.button() == Qt.LeftButton:
            clic = not self._glisse and self._geste[0] in (None, cadres.DEDANS)
            self._geste = None
            self.curseur(e.position())
            return 'clic' if clic else True
        else:
            return False
        self.curseur(e.position())
        return True

    def tenir(self, espace):
        if espace != self.espace:
            self.espace = espace
            self.curseur(self.vue.pointeur)


def _pixel(point):
    return tuple(map(math.floor, point))


class Saisie(QLineEdit):
    """Entrée y valide la valeur, sans aller jusqu'à la fenêtre, où elle ouvre la copie."""

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            e.accept()


class Panneau(QWidget):
    """Gauche, haut, largeur, hauteur du cadre tel qu'on le voit ; le retirer, l'enregistrer."""

    def __init__(self, vue, enregistrer):
        super().__init__(vue)
        self.vue = vue
        self.setObjectName('puce')
        self.champs = {}
        grille = QGridLayout()
        grille.setHorizontalSpacing(6)
        grille.setVerticalSpacing(4)
        for i, (champ, libelle) in enumerate(textes.ROGNAGE_CHAMPS.items()):
            saisie = Saisie()
            saisie.setAccessibleName(libelle)
            saisie.setFixedWidth(76)
            saisie.setAlignment(Qt.AlignRight)
            saisie.setValidator(QIntValidator(0, 999_999_999, saisie))
            saisie.editingFinished.connect(lambda c=champ: self._saisi(c))
            saisie.returnPressed.connect(vue.setFocus)
            self.champs[champ] = saisie
            grille.addWidget(discret(libelle), i // 2, 2 * (i % 2))
            grille.addWidget(saisie, i // 2, 2 * (i % 2) + 1)
        self.consigne = discret()
        self.b_retirer = bouton(textes.ROGNAGE_RETIRER, vue.rognage.retirer, nom='plein_texte')
        self.b_enregistrer = bouton(textes.COPIE_MENU, enregistrer, nom='plein_texte',
                                    infobulle=textes.ROGNAGE_ENTREE)
        boite = QVBoxLayout(self)
        boite.setContentsMargins(8, 8, 8, 8)
        boite.setSpacing(6)
        boite.addWidget(titre(textes.ROGNER))
        boite.addLayout(grille)
        boite.addWidget(self.consigne)
        boite.addWidget(self.b_retirer)
        boite.addWidget(self.b_enregistrer)
        self.hide()

    def _saisi(self, champ):
        saisie = self.champs[champ]
        if not saisie.isModified() or not self.vue.rognage.en_cours:
            return
        saisie.setModified(False)
        if saisie.text():
            self.vue.rognage.saisir(champ, int(saisie.text()))
        self.montrer(self.b_enregistrer.isEnabled(), forcer=champ)

    def montrer(self, possible, forcer=None):
        """possible : une copie peut s'enregistrer maintenant."""
        outil = self.vue.rognage
        vu = outil.vu()
        valeurs = vu or cadres.Cadre(0, 0, *outil.dims())    # sans cadre : l'image entière
        for champ, v in zip(cadres.Cadre._fields, valeurs, strict=True):
            saisie = self.champs[champ]
            if champ == forcer or not (saisie.hasFocus() and saisie.isModified()):
                saisie.setText(str(v))
        if vu is not None:
            consigne = textes.ROGNAGE_VUE if outil.montre else ''
        else:
            consigne = textes.ROGNAGE_TRACER if outil.montre else textes.ROGNAGE_SAISIR
        self.consigne.setText(consigne)
        self.consigne.setVisible(bool(consigne))
        self.b_retirer.setEnabled(vu is not None)
        self.b_enregistrer.setEnabled(possible and vu is not None)
        self.adjustSize()
