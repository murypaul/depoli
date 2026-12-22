"""Panneau « Analyse », posé sur l'image : outils d'analyse, règle et, en comparaison, bascule et différence."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QVBoxLayout, QWidget

from depoli import pipette, textes
from depoli.interface.vue import BASCULE, DIFFERENCE
from depoli.interface.widgets import Curseur, Valeur, bouton, discret, groupe
from depoli.lecture import rti


def mentions_analyse(vue):
    """Ce qui est à dire tant que les outils d'analyse changent les couleurs affichées."""
    mentions = []
    for k in vue.montres():
        a = vue.aides[k]
        f = a.filtres
        if f.couleurs is not None and f.couleurs.matrice is not None and not a.reglages.gris:
            mentions.append(textes.MENTION_DECORRELEES)
        elif f.couleurs is not None and (f.couleurs.grise or a.reglages.gris):
            mentions.append(textes.GRIS_SANS_EFFET)
        if f.canal is not None:
            mentions.append(textes.MENTION_CANAL.format(textes.NOMS_CANAUX[f.canal].lower()))
        if f.local:
            mentions.append(textes.MENTION_LOCAL)
    if vue.mode == DIFFERENCE and not vue.refus_difference():
        mentions.append(textes.MENTION_DIFFERENCE.format(vue.facteur))
    if vue.mode == BASCULE and None not in vue.images and vue.dims(0) != vue.dims(1):
        mentions.append(textes.TAILLES_DIFFERENTES)
    return list(dict.fromkeys(mentions))


def releve(vue):
    """(texte de la mesure de la pipette, vrai si ce sont des valeurs) ; ('', False) tant que rien n'est visé."""
    visee = vue.visee()
    if visee is None:
        return '', False
    k, i, j = visee
    image = vue.images[k]
    if isinstance(image, rti.Rti):
        return textes.PIPETTE_RTI, False
    x0, y0, x1, y1 = vue.zone_visee(k, i, j)
    valeurs = image.zone(x0, y0, x1, y1)
    if valeurs is None:
        return textes.LECTURE, False
    m = pipette.mesurer(image, valeurs)
    x, y = image.coordonnees_fichier(i, j)
    lignes = [textes.ZONE_PLACE.format(x, y, (x1 - x0) * (y1 - y0), image.bits)]
    noms = textes.NOMS_MESURE if len(m.moyennes) == 3 else (textes.GRIS_MESURE,)
    lignes += [textes.CANAL_MESURE.format(nom, textes.decimal(v), textes.decimal(e))
               for nom, v, e in zip(noms, m.moyennes, m.ecarts, strict=True)]
    if m.lab:    # + 0.0 : pas de « -0,0 »
        lignes.append(textes.LAB_D50.format(*(textes.decimal(round(v, 1) + 0.0) for v in m.lab)))
    else:
        lignes.append(textes.LAB_ALPHA if m.cause == pipette.ALPHA else textes.LAB_PROFIL)
    if image.sans_profil and m.lab:
        lignes.append(textes.SRGB_SUPPOSE)
    if m.alpha:
        lignes.append(textes.ALPHA_EXCLU)
    if image.nef:
        lignes.append(textes.APERCU_NEF)
    return '\n'.join(lignes), True


class Panneau(QWidget):
    def __init__(self, vue):
        super().__init__(vue)
        self.vue = vue
        self.setObjectName('puce')
        self.b_decorrelees = bouton(textes.DECORRELEES, lambda: vue.decorreler(self.b_decorrelees.isChecked()),
                                    coche=True)
        self.b_remesurer = bouton(textes.REMESURER, lambda: vue.decorreler(True))
        self.gris = discret(textes.GRIS_SANS_EFFET)
        self.local = Curseur(0, 100, 5)
        self.local.setAccessibleName(textes.CONTRASTE_LOCAL)
        self.local.valueChanged.connect(vue.contraster)
        self.v_local = Valeur(self.local, '')
        self.v_local.setMinimumWidth(30)
        self.b_canaux = [bouton(nom, lambda c=c: self._canal(c), coche=True)
                         for c, nom in enumerate(textes.NOMS_CANAUX)]
        self.b_regle = bouton(textes.REGLE, lambda: vue.mesurer(self.b_regle.isChecked()), coche=True)
        self.longueur = QLineEdit()
        self.longueur.setPlaceholderText(textes.LONGUEUR)
        self.longueur.setAccessibleName(textes.LONGUEUR)
        self.longueur.setFixedWidth(130)
        self.longueur.returnPressed.connect(self.etalonner)
        self.b_etalonner = bouton(textes.ETALONNER, self.etalonner)
        self.etalonne = discret()
        self.saisie = groupe(self.longueur, self.b_etalonner)
        self.b_bascule = bouton(textes.BASCULE, lambda: vue.superposer(BASCULE), infobulle=textes.BASCULE_BULLE,
                                coche=True)
        self.b_difference = bouton(textes.DIFFERENCE, lambda: vue.superposer(DIFFERENCE), coche=True)
        self.b_moins = bouton('-', lambda: vue.amplifier(-1), nom='pas_a_pas', accessible=textes.MOINS_AMPLIFIE)
        self.b_plus = bouton('+', lambda: vue.amplifier(1), nom='pas_a_pas', accessible=textes.PLUS_AMPLIFIE)
        self.v_facteur = QLabel()
        self.amplification = groupe(self.b_moins, self.v_facteur, self.b_plus)
        self.comparaison = groupe(self.b_bascule, self.b_difference)
        self.b_pipette = bouton(textes.PIPETTE, lambda: vue.pipeter(self.b_pipette.isChecked()), coche=True)
        self.b_petite = bouton('-', lambda: vue.tailler(-1), nom='pas_a_pas', accessible=textes.ZONE_PETITE)
        self.b_grande = bouton('+', lambda: vue.tailler(1), nom='pas_a_pas', accessible=textes.ZONE_GRANDE)
        self.v_cote = QLabel()
        self.taille_zone = groupe(self.b_petite, self.v_cote, self.b_grande)
        self.releve = QLabel()
        self.releve.setMinimumWidth(190)    # les valeurs qui défilent ne déplacent pas le panneau
        self.consigne = discret()
        self.b_copier = bouton(textes.COPIER_VALEURS, lambda: QApplication.clipboard().setText(self.releve.text()),
                               nom='plein_texte')
        vue.sonde.connect(self.sonder)
        boite = QVBoxLayout(self)
        boite.setContentsMargins(8, 8, 8, 8)
        boite.setSpacing(4)
        for w in (self.b_decorrelees, self.b_remesurer, self.gris,
                  groupe(discret(textes.CONTRASTE_LOCAL), self.local, self.v_local, ecart=6),
                  groupe(*self.b_canaux), self.b_regle, self.saisie, self.etalonne, discret(textes.LOUPE),
                  groupe(self.b_pipette, self.taille_zone), self.releve, self.consigne, self.b_copier,
                  self.comparaison, self.amplification):
            boite.addWidget(w)
        boite.setAlignment(Qt.AlignTop)
        self.hide()

    def _canal(self, c):
        self.vue.isoler(c if self.b_canaux[c].isChecked() else None)

    def etalonner(self):
        try:
            mm = float(self.longueur.text().replace(',', '.'))
        except ValueError:
            return
        self.vue.etalonner(mm)
        self.longueur.clear()
        self.vue.setFocus()

    def montrer(self):
        """Boutons et valeurs d'après le côté actif."""
        v = self.vue
        a = v.aides[v.actif]
        mesure = a.filtres.couleurs
        self.b_decorrelees.setChecked(mesure is not None)
        self.b_remesurer.setVisible(mesure is not None)
        self.gris.setVisible(mesure is not None and (mesure.grise or a.reglages.gris))
        self.local.blockSignals(True)
        self.local.setValue(a.filtres.local)
        self.local.blockSignals(False)
        self.v_local.setText(str(a.filtres.local))
        for c, b in enumerate(self.b_canaux):
            b.setChecked(a.filtres.canal == c)
        self.b_regle.setChecked(a.regle)
        self.saisie.setVisible(a.regle)
        self.b_etalonner.setEnabled(len(v.points()) == 2)
        self.etalonne.setVisible(a.regle)
        self.etalonne.setText(textes.NON_ETALONNE if v.etalonnage() is None else textes.ETALONNE)
        self.comparaison.setVisible(bool(v.mode))
        self.b_bascule.setChecked(v.mode == BASCULE)
        self.b_difference.setChecked(v.mode == DIFFERENCE)
        self.amplification.setVisible(v.mode == DIFFERENCE)
        self.v_facteur.setText(textes.FACTEUR.format(v.facteur))
        self.b_pipette.setChecked(a.pipette)
        self.taille_zone.setVisible(a.pipette)
        self.v_cote.setText(textes.ZONE_PX.format(v.cote_pipette, v.cote_pipette))
        self.sonder()

    def sonder(self):
        """Mesure de la pipette."""
        v = self.vue
        active = any(v.aides[k].pipette for k in v.montres())
        texte, valeurs = releve(v) if active else ('', False)
        self.releve.setText(texte)
        self.releve.setVisible(bool(texte))
        self.consigne.setText(textes.LIBERER if any(v.figee(k) for k in v.montres()) else textes.FIGER)
        self.consigne.setVisible(active)
        self.b_copier.setVisible(valeurs)
        self.adjustSize()
