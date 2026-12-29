"""Éléments posés sur l'image, et leur placement."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from depoli import textes
from depoli.interface.analyse import Panneau, mentions_analyse
from depoli.interface.comparaison import Etiquette, Rideau
from depoli.interface.enregistrement import Avis
from depoli.interface.lumiere import Lampe
from depoli.interface.rognage import Panneau as PanneauRognage
from depoli.interface.vue import RIDEAU
from depoli.interface.widgets import bouton, discret, flottant
from depoli.lecture.dossier import nom


class Flottants(QObject):
    """Pastille « Affichage modifié », nombres de la grille, lumière d'un RTI, panneau Analyse, étiquettes et ligne
    de la comparaison, flèches précédente et suivante, avis d'enregistrement, mentions en plein écran.

    L'ordre de création fixe l'empilement et l'ordre de tabulation."""

    def __init__(self, fenetre, vue):
        super().__init__(fenetre)
        self.fenetre, self.vue = fenetre, vue
        self.etiquettes = [Etiquette(vue, lambda k=k: vue.activer(k), lambda k=k: fenetre.changer(k))
                           for k in (0, 1)]
        self.rideau = Rideau(vue)
        self.rideau.tire.connect(vue.tirer)
        self.b_prec = bouton('', lambda: fenetre.navigation.aller(-1), nom='bord', dessin='precedente',
                             accessible=textes.PRECEDENTE)
        self.b_suiv = bouton('', lambda: fenetre.navigation.aller(1), nom='bord', dessin='suivante',
                             accessible=textes.SUIVANTE)
        for b in (self.b_prec, self.b_suiv):
            b.setParent(vue)
            b.setCursor(Qt.ArrowCursor)
            b.resize(46, 78)
            b.hide()
        self._creer_pastille()
        self.avis = Avis(vue, lambda: fenetre.annuler_ecriture())
        self._creer_grille()
        self.lampe = Lampe(vue)
        self.analyse = Panneau(vue)
        self.analyse_ouverte = False
        self.rognage = PanneauRognage(vue, lambda: fenetre.copies.ouvrir())
        # les fausses couleurs restent dites quand la barre d'état est cachée
        self.mention = discret()
        self.mention.setParent(vue)
        self.mention.setObjectName('mention')
        # sous le message d'un fichier qui ne s'affiche pas
        self.b_rapide = bouton(textes.COPIE_MENU, lambda: fenetre.copies.ouvrir(), nom='plein_texte')
        self.b_rapide.setParent(vue)
        self.b_rapide.setCursor(Qt.ArrowCursor)
        self.b_accelerer = bouton(textes.ACCELERER_MENU, lambda: fenetre.acceleration.ouvrir(), nom='plein_texte')
        self.b_accelerer.setParent(vue)
        self.b_accelerer.setCursor(Qt.ArrowCursor)
        for w in (self.puce, self.pas, self.lampe, self.analyse, self.rognage, self.mention, self.b_rapide,
                  self.b_accelerer):
            flottant(w)
            w.hide()
        for w in (vue, self.puce, self.pas, self.avis, self.lampe, self.analyse, self.rognage):
            w.installEventFilter(self)

    def _creer_pastille(self):
        self.puce = QWidget(self.vue)
        self.puce.setObjectName('modification')
        self.puce.setAttribute(Qt.WA_Hover)
        modifie = QLabel(textes.MODIFIE)
        modifie.setObjectName('modifie')
        self.b_retablir = bouton(textes.RETABLIR, self.vue.retablir, infobulle=textes.RETABLIR_BULLE)
        self.b_copie = bouton(textes.COPIE_MENU, lambda: self.fenetre.copies.ouvrir())
        boite = QHBoxLayout(self.puce)
        boite.setContentsMargins(9, 1, 3, 1)
        boite.setSpacing(2)
        for w in (modifie, self.b_retablir, self.b_copie):
            boite.addWidget(w)

    def _creer_grille(self):
        """Nombres de colonnes et de rangées, avec leurs boutons."""
        self.pas = QWidget(self.vue)
        self.pas.setObjectName('pas')
        boite = QHBoxLayout(self.pas)
        boite.setContentsMargins(10, 3, 8, 3)
        boite.setSpacing(2)
        self.v_grille, self.b_pas = [], []
        for libelle, attribut in ((textes.COLONNES, 'colonnes'), (textes.RANGEES, 'rangees')):
            valeur = QLabel()
            valeur.setMinimumWidth(20)
            valeur.setAlignment(Qt.AlignCenter)
            self.v_grille.append(valeur)
            moins, plus = (bouton(signe, lambda a=attribut, d=d: self.fenetre.compter(a, d), nom='pas_a_pas',
                                  accessible=gabarit.format(libelle))
                           for signe, d, gabarit in (('-', -1, textes.UNE_DE_MOINS), ('+', 1, textes.UNE_DE_PLUS)))
            self.b_pas += [moins, plus]
            for w in (discret(libelle), moins, valeur, plus):
                boite.addWidget(w)
            boite.addSpacing(8)

    def montrer(self, plein):
        """Visibilité et contenu d'après l'état de la vue ; plein : en plein écran, rien que l'image."""
        v = self.vue
        for etiquette, n in zip(self.v_grille, (v.colonnes, v.rangees), strict=True):
            etiquette.setText(str(n))
        self.puce.setVisible(v.ref is not None and v.modifie and not plein)
        self.b_retablir.setEnabled(v.retablissable or not v.modifie)    # grisé seulement sous le bandeau
        self.b_copie.setEnabled(self.fenetre.copies.possible())
        eclaire = v.cote_lumiere is not None
        if eclaire:
            self.lampe.montrer(v)
        self.lampe.setVisible(eclaire and not plein)
        if self.analyse_ouverte:
            self.analyse.montrer()
        self.analyse.setVisible(self.analyse_ouverte and v.ref is not None and not plein)
        rogne = v.rognage.en_cours and not plein
        if rogne:
            self.rognage.montrer(self.fenetre.copies.possible())
            for b in (self.b_prec, self.b_suiv):    # ils prendraient les côtés du cadre
                b.hide()
        self.rognage.setVisible(rogne)
        mentions = '   '.join(mentions_analyse(v))
        self.mention.setText(mentions)
        self.mention.setVisible(bool(mentions) and plein)
        self.pas.setVisible(v.ref is not None and v.grille and not plein)
        self.b_rapide.setVisible(v.hors[v.actif] is not None and self.fenetre.copies.possible())
        # sous un fichier trop grand pour s'afficher : la pyramide ajoutée le montrerait aussi
        self.b_accelerer.setVisible(v.hors[v.actif] is not None and self.fenetre.acceleration.possible())

    def placer(self):
        v = self.vue
        self.puce.adjustSize()
        self.puce.move(12, 12)
        self.avis.adjustSize()
        self.avis.move(12, self.puce.y() + self.puce.height() + 8 if self.puce.isVisibleTo(v) else 12)
        self.pas.adjustSize()
        self.b_rapide.adjustSize()
        cote = v.rect_cote(v.actif) if v.mode else v.rect()
        self.b_rapide.move(round(cote.x() + (cote.width() - self.b_rapide.width()) / 2), round(cote.center().y()) + 62)
        self.b_accelerer.adjustSize()
        self.b_accelerer.move(round(cote.x() + (cote.width() - self.b_accelerer.width()) / 2),
                              self.b_rapide.y() + self.b_rapide.height() + 8)
        self.lampe.adjustSize()
        self.lampe.move(v.width() - self.lampe.width() - 12, 12)
        self.analyse.adjustSize()
        dessous = self.lampe.y() + self.lampe.height() + 8 if self.lampe.isVisibleTo(v) else 12
        a_droite = v.width() - self.analyse.width() - 12
        if dessous + self.analyse.height() > v.height() and dessous > 12:    # à côté de la lumière
            a_droite, dessous = self.lampe.x() - self.analyse.width() - 8, 12
        self.analyse.move(a_droite, dessous)
        self.rognage.adjustSize()
        place = self.analyse.x() - self.rognage.width() - 8 if self.analyse.isVisibleTo(v) else \
            v.width() - self.rognage.width() - 12
        self.rognage.move(max(place, 0), 12)
        self.mention.adjustSize()
        self.mention.move(12, 12)
        self.pas.move((v.width() - self.pas.width()) // 2, v.height() - self.pas.height() - 12)
        for k, e in enumerate(self.etiquettes):
            chemin = self.fenetre.navigation.chemins[k]
            e.setVisible(bool(v.mode) and chemin is not None)
            if not v.mode or chemin is None:
                continue
            e.dire(nom(chemin), k == v.actif, int(v.width() * .46))
            if v.couche:    # au milieu, en haut et en bas
                e.move((v.width() - e.width()) // 2, 12 if k == 0 else v.height() - e.height() - 12)
                for w in (self.puce, self.avis):
                    if k == 0 and w.isVisibleTo(v) and w.geometry().intersects(e.geometry()):
                        e.move(e.x(), w.y() + w.height() + 8)
            else:
                e.move(12 if k == 0 else v.width() - e.width() - 12, v.height() - e.height() - 12)
            if self.pas.geometry().intersects(e.geometry()):
                self.pas.move(self.pas.x(), e.y() - self.pas.height() - 8)
        self.rideau.setVisible(v.mode == RIDEAU)
        if v.mode == RIDEAU:
            self.rideau.placer(v.rect_cote(1).topLeft())
            self.rideau.raise_()

    def eventFilter(self, objet, e):
        if objet is not self.vue:
            if e.type() == QEvent.LayoutRequest:
                self.placer()
        elif e.type() in (QEvent.Enter, QEvent.Leave):
            visible = e.type() == QEvent.Enter and len(self.fenetre.navigation.images) > 1 \
                and not self.vue.rognage.en_cours
            self.b_prec.setVisible(visible)
            self.b_suiv.setVisible(visible)
        elif e.type() == QEvent.Resize:
            self.placer()
            y = (self.vue.height() - self.b_prec.height()) // 2
            self.b_prec.move(10, y)
            self.b_suiv.move(self.vue.width() - self.b_suiv.width() - 10, y)
        return False
