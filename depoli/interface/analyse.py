"""Panneau « Analyse », posé sur l'image : outils d'analyse, règle et, en comparaison, bascule et différence."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

from depoli import textes
from depoli.interface.vue import BASCULE, DIFFERENCE
from depoli.interface.widgets import Curseur, bouton, discret, groupe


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
        self.v_local = QLabel()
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
        boite = QVBoxLayout(self)
        boite.setContentsMargins(8, 8, 8, 8)
        boite.setSpacing(4)
        for w in (self.b_decorrelees, self.b_remesurer, self.gris,
                  groupe(discret(textes.CONTRASTE_LOCAL), self.local, self.v_local, ecart=6),
                  groupe(*self.b_canaux), self.b_regle, self.saisie, self.etalonne, discret(textes.LOUPE),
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
        self.adjustSize()
