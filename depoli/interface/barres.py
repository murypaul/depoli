"""Barres de la fenêtre : en-tête, outils en bas, état."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from depoli import textes
from depoli.interface.analyse import mentions_analyse
from depoli.interface.lumiere import angles
from depoli.interface.vue import COTE, RIDEAU
from depoli.interface.widgets import Curseur, Nom, Valeur, bouton, discret, groupe
from depoli.lecture import rti, zones
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V

PLACE_PIXEL = 320    # largeur réservée à la valeur du pixel dans la barre d'état


def _barre(barre, nom, marges, ecart):
    barre.setObjectName(nom)
    barre.setAttribute(Qt.WA_StyledBackground)
    boite = QHBoxLayout(barre)
    boite.setContentsMargins(*marges)
    boite.setSpacing(ecart)
    return boite


class BarreHaut(QWidget):
    """Ouvrir, nom et position de l'image, comparaison, informations, plein écran, aide."""

    def __init__(self, fenetre):
        super().__init__()
        h = _barre(self, 'haut', (8, 5, 8, 5), 4)
        self.b_ouvrir = bouton('', fenetre.choisir, infobulle=textes.OUVRIR_TOUCHE, dessin='ouvrir',
                               accessible=textes.OUVRIR)
        self.nom = Nom()
        self.position = discret()
        self.b_comparer = bouton(textes.COMPARER, fenetre.basculer_comparaison, infobulle=textes.COMPARER_BULLE,
                                 dessin='comparer', coche=True)
        self.b_infos = bouton(textes.INFOS, fenetre.basculer_infos, infobulle=textes.INFOS_BULLE, dessin='infos',
                              coche=True)
        self.b_plein = bouton('', fenetre.plein_ecran, infobulle=textes.PLEIN_ECRAN_TOUCHE, dessin='plein',
                              accessible=textes.PLEIN_ECRAN)
        self.b_aide = bouton('?', lambda: fenetre.ouvrir_aide(self.b_aide), infobulle=textes.AIDE,
                             accessible=textes.AIDE)
        self.b_lier = bouton(textes.LIER, fenetre.basculer_lien, infobulle=textes.LIER_BULLE, dessin='cadenas',
                             coche=True)
        self.b_lier.hide()
        self.b_cote = bouton(textes.COTE_A_COTE, lambda: fenetre.disposer(COTE), coche=True)
        self.b_rideau = bouton(textes.RIDEAU, lambda: fenetre.disposer(RIDEAU), coche=True)
        self.b_coucher = bouton('', fenetre.coucher_rideau, infobulle=textes.RIDEAU_HORIZONTAL,
                                dessin='rideau_horizontal', coche=True)
        self.segment = groupe(self.b_cote, self.b_rideau, self.b_coucher, ecart=2)
        self.segment.setObjectName('segment')
        self.segment.setAttribute(Qt.WA_StyledBackground)
        self.segment.hide()
        h.addWidget(self.b_ouvrir)
        h.addWidget(self.nom)
        h.addSpacing(6)
        h.addWidget(self.position)
        h.addStretch(1)
        h.addWidget(self.b_lier)
        h.addWidget(self.segment)
        for b in (self.b_comparer, self.b_infos, self.b_plein, self.b_aide):
            h.addWidget(b)

    def montrer(self, mode, lie, horizontal):
        """mode : disposition de la comparaison, ou '' ; horizontal : sens du rideau."""
        self.b_lier.setVisible(bool(mode))
        self.b_lier.setChecked(lie)
        self.b_comparer.setChecked(bool(mode))
        self.segment.setVisible(bool(mode))
        self.b_cote.setChecked(mode == COTE)
        self.b_rideau.setChecked(mode == RIDEAU)
        self.b_coucher.setVisible(mode == RIDEAU)
        self.b_coucher.setChecked(horizontal)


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


class BarreOutils(Barre):
    """En bas : zoom, orientation, tons, grille, « Garder » et « Analyse »."""

    def __init__(self, fenetre, vue):
        def outil(texte, action, infobulle, dessin, coche=True, accessible=None):
            return bouton(texte, action, infobulle=infobulle, dessin=dessin, coche=coche, accessible=accessible)

        def curseur(libelle, mini, maxi, cran, action):
            glissiere = Curseur(mini, maxi, cran)
            valeur = Valeur(glissiere, '')
            valeur.setMinimumWidth(52)
            glissiere.setAccessibleName(libelle)
            glissiere.valueChanged.connect(action)
            return glissiere, valeur, groupe(discret(libelle), glissiere, valeur, ecart=6)

        def pose(t, texte, touche, dessin, coche):
            return outil('', lambda: vue.tourner(t), textes.AVEC_TOUCHE.format(texte, touche), dessin, coche, texte)

        self.b_un = bouton(textes.UN, vue.un_pour_un, infobulle=textes.UN_BULLE, nom='un', coche=True)
        self.b_ajuster = bouton(textes.MENU_ENTIERE, vue.tout, infobulle=textes.ENTIERE_BULLE, coche=True)
        self.zoom = discret()
        self.zoom.setMinimumWidth(62)
        self.zoom.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.b_gauche = pose(GAUCHE, textes.TOURNER_GAUCHE, 'Maj+R', 'gauche', False)
        self.b_droite = pose(DROITE, textes.TOURNER_DROITE, 'R', 'droite', False)
        self.b_miroir_h = pose(MIROIR_H, textes.RETOURNER_H, 'H', 'miroir_h', True)
        self.b_miroir_v = pose(MIROIR_V, textes.RETOURNER_V, 'V', 'miroir_v', True)
        self.exposition, self.v_exposition, g_exposition = curseur(
            textes.EXPOSITION, -40, 40, 1, lambda x: vue.regler(exposition=x / 10))
        self.contraste, self.v_contraste, g_contraste = curseur(
            textes.CONTRASTE, -100, 100, 5, lambda x: vue.regler(contraste=x))
        self.b_negatif = outil(textes.NEGATIF, fenetre.basculer_negatif, textes.NEGATIF_BULLE, 'negatif')
        self.b_gris = outil(textes.GRIS, fenetre.basculer_gris, textes.GRIS_BULLE, 'gris')
        self.b_grille = outil(textes.GRILLE, fenetre.basculer_grille, textes.GRILLE_BULLE, 'grille')
        self.b_garder = outil(textes.GARDER, fenetre.basculer_garder, textes.GARDER_BULLE, 'garder')
        self.b_analyse = outil(textes.ANALYSE, fenetre.basculer_analyse, textes.ANALYSE_BULLE, 'analyse')
        self.b_rogner = outil(textes.ROGNER, fenetre.basculer_rognage, textes.ROGNER_BULLE, 'rogner')
        super().__init__((groupe(self.b_un, self.b_ajuster, self.zoom), False),
                         (groupe(self.b_gauche, self.b_droite, self.b_miroir_h, self.b_miroir_v), True),
                         (g_exposition, True), (g_contraste, False),
                         (groupe(self.b_negatif, self.b_gris), False),
                         (groupe(self.b_grille, self.b_garder, self.b_analyse, self.b_rogner), True))
        self.setObjectName('bas')

    def montrer(self, vue, garder, analyse):
        """Boutons et curseurs d'après l'état de la vue."""
        r = vue.reglages
        for b, coche in ((self.b_miroir_h, vue.miroirs[0]), (self.b_miroir_v, vue.miroirs[1]),
                         (self.b_negatif, r.negatif), (self.b_gris, r.gris), (self.b_grille, vue.grille),
                         (self.b_garder, garder), (self.b_analyse, analyse)):
            b.setChecked(coche)
        self.b_rogner.setVisible(not vue.mode)    # en comparaison, X sert à la bascule
        self.b_rogner.setEnabled(vue.rognage.possible())
        self.b_rogner.setChecked(vue.rognage.en_cours)
        for curseur, valeur in ((self.exposition, round(r.exposition * 10)), (self.contraste, r.contraste)):
            curseur.blockSignals(True)
            curseur.setValue(valeur)
            curseur.blockSignals(False)
        il = textes.decimal(r.exposition, '+.1f') if r.exposition else '0,0'
        self.v_exposition.setText(textes.IL.format(il))
        self.v_contraste.setText(f'{r.contraste:+d}' if r.contraste else '0')

    def montrer_zoom(self, vue):
        if vue.image is None:
            self.zoom.setText('')
            un = tout = False
        else:
            z = vue.zoom() * 100
            texte = f'{z:.0f}'
            if z < 10 or (texte == '100' and vue.zoom() != 1):
                texte = textes.decimal(z)
            self.zoom.setText(f'{texte} %')
            un, tout = not vue.ajuste and vue.zoom() == 1, vue.ajuste
        self.b_un.setChecked(un)
        self.b_ajuster.setChecked(tout)


class BarreEtat(QWidget):
    """Valeur sous le pointeur, dimensions, profil ; lumière, légende et mentions à droite."""

    def __init__(self):
        super().__init__()
        e = _barre(self, 'etat', (14, 5, 14, 5), 18)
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
        for w in (self.pixel, self.dimensions, self.pages, self.profil):
            e.addWidget(w)
        e.addStretch(1)
        for w in (self.direction, self.legende, self.mentions):
            e.addWidget(w)
        self.teinte.hide()

    def survoler(self, p):
        """p : pixel sous le pointeur, tel que le rend Vue.lire, ou None."""
        self.teinte.setVisible(p is not None)
        if p is None:
            self.pixel.setText('')
            return
        v = [textes.nombre(x) for x in p['valeurs']]
        noms = p['noms']
        if noms:    # CMJN, Lab, palette : chaque canal par son nom
            alpha = len(v) > len(noms)
            nommees = ' '.join(f'{n} {x}' for n, x in zip(noms, v, strict=False))    # l'alpha suit
            texte = textes.PIXEL_CANAUX.format(p['x'], p['y'], nommees)
        else:
            alpha = len(v) in (2, 4)
            if len(v) <= 2:
                texte = textes.PIXEL_GRIS.format(p['x'], p['y'], v[0])
            else:
                texte = textes.PIXEL_RVB.format(p['x'], p['y'], *v[:3])
        if alpha:
            texte += textes.ALPHA.format(v[-1])
        if p['appareil']:
            texte = textes.PIXEL_APERCU.format(texte)
        if p['calcule']:
            texte = textes.PIXEL_CALCULE.format(texte)
        self.pixel.setText(texte)
        self.teinte.setStyleSheet(f'background: #{p["couleur"]:06x}; border: 1px solid #464646; border-radius: 3px;')

    def diriger(self, vue):
        """Direction de la lumière : azimut horaire depuis le haut, hauteur sur le plan de l'image."""
        k = vue.cote_lumiere
        texte = ''
        if k is not None:
            azimut, hauteur = angles(*vue.direction(k))
            texte = textes.DIRECTION.format(round(azimut) % 360, round(hauteur))
        self.direction.setText(texte)
        self.direction.setVisible(bool(texte))

    def renseigner(self, vue):
        """Caractéristiques de l'image active, mentions et légende d'après ce qui est montré."""
        i = vue.image
        mentions = []
        montrees = [x for x in vue.images if x is not None]
        etats = [getattr(x, 'etat', (False, False)) for x in montrees]    # (zone attendue, niveau approché, ...)
        if any(x.apercu for x in montrees) or any(e[1] for e in etats):
            mentions.append(textes.APERCU)
        if any(e[0] for e in etats):
            mentions.append(textes.LECTURE)
        for x in montrees:
            if x.apercu_appareil:
                mentions.append(textes.APERCU_DIMENSIONS.format(x.largeur, x.hauteur, *x.brut) if x.brut
                                else textes.APERCU_APPAREIL)
        mentions += [x.mention for x in montrees if x.mention]
        mentions += [x.origine.mention for x in montrees if x.origine]
        if i is None:
            self.dimensions.setText('')
            self.pages.setText('')
            self.profil.dire('')
            if vue.message == textes.LECTURE:
                mentions.append(textes.LECTURE)
        else:
            self.dimensions.setText(f'{i.largeur} × {i.hauteur}, {i.dire_profondeur()}')
            self.pages.setText(textes.PAGES.format(i.pages) if i.pages > 1 else '')
            converti = i.origine is not None and i.origine.converti
            self.profil.dire('' if i.sans_profil or converti or i.vectoriel else i.profil.nom)
            if i.sans_profil and not (i.origine and i.origine.profil):
                mentions.append(textes.SANS_PROFIL)
        rendus = {vue.aides[k].rendu_rti for k in vue.cotes_rti()}
        if rti.REFLETS in rendus:
            mentions.append(textes.MENTION_REFLETS)
        if rti.RELIEF in rendus:
            mentions.append(textes.MENTION_RELIEF)
        mentions += mentions_analyse(vue)
        if vue.ecran.sans_profil:
            mentions.append(textes.ECRAN_SANS_PROFIL)
        if (i is not None and i.approchee) or vue.ecran.approchee:
            mentions.append(textes.APPROCHEE)
        self.pages.setVisible(bool(self.pages.text()))
        self.mentions.setText('   '.join(mentions))
        legende = self._legende(vue)
        self.legende.dire(legende)
        self.legende.setVisible(bool(legende))

    @staticmethod
    def _legende(vue):
        """Sens des couleurs des zones écrêtées, ou pourquoi elles manquent."""
        cotes = [k for k in vue.cotes() if vue.aides[k].ecretage and vue.images[k] is not None
                 and not vue.images[k].origine and not vue.images[k].vectoriel]
        affichees = [vue.images[k] for k in cotes if not isinstance(vue.images[k], rti.Rti)]
        if not affichees:
            return textes.ECRETEES_RTI if cotes else ''
        # une image lue par zones dit ce que sa fenêtre porte (etat) ; une image entière, si ses marques sont là
        absentes, blocs = [], 0
        for x in affichees:
            if isinstance(x, zones.ImageZones):
                marquage = x.etat[2]
                if marquage == 0:
                    absentes.append(x)
                blocs = max(blocs, marquage or 0)
            elif x.marques is None:
                absentes.append(x)
        if not absentes:
            return textes.LEGENDE_BLOCS.format(blocs) if blocs else textes.LEGENDE_ECRETEES
        if all(getattr(x, 'indisponible', False) for x in absentes):
            return textes.ECRETEES_ABSENTES
        x = absentes[0]
        if isinstance(x, zones.ImageZones) and not x.complet:
            return textes.ECRETEES_CALCUL.format(x.avancement) if x.demandee else textes.ECRETEES_NON_CALCULEES
        return textes.CALCUL

    def ranger(self, vue, largeur):
        """La légende et les mentions passent avant les dimensions et le profil, que le panneau redit."""
        i = vue.image
        reste = largeur - PLACE_PIXEL - self.mentions.sizeHint().width() - 90
        if self.direction.text():
            reste -= self.direction.sizeHint().width()
        if self.legende.complet:
            reste -= self.legende.sizeHint().width()
        serre = bool(self.legende.complet or self.direction.text())
        self.dimensions.setVisible(i is not None and (not serre or reste >= self.dimensions.sizeHint().width()))
        self.profil.setVisible(not serre
                               or reste - self.dimensions.sizeHint().width() >= self.profil.sizeHint().width())
