"""Dialogue « Enregistrer » (copie ou original), fil d'écriture et avis. Aucune écriture ici : voir copie.py et
original.py."""
import os
import threading

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QVBoxLayout,
    QWidget,
)

from depoli import cadre as cadres
from depoli import copie, formats_copie, inventaire, original, remplacement, rendu, textes
from depoli.filtres import AUCUN
from depoli.interface.acceleration import Dialogue as Confirmation
from depoli.interface.vue import DIFFERENCE
from depoli.interface.widgets import (
    Curseur,
    Nom,
    Valeur,
    bouton,
    bouton_dialogue,
    bulle,
    case_dialogue,
    discret,
    flottant,
    titre,
)
from depoli.lecture import balises, zones
from depoli.lecture.erreurs import Annule
from depoli.orientation import DROIT

DUREE_AVIS = 4000    # ms
LARGEUR = 560        # du dialogue
ATTENTE_LECTURE = .2    # s : un fichier local répond avant que le dialogue paraisse ; au-delà, il n'est pas attendu


def resume(pose, reglages, rogne=False):
    """Aides actives, en une phrase."""
    parties = [textes.ROTATIONS[pose]] if pose != DROIT else []
    if rogne:
        parties.append(textes.RESUME_ROGNAGE)
    r = reglages
    if r.exposition:
        parties.append(textes.RESUME_EXPOSITION.format(textes.IL.format(textes.decimal(r.exposition, '+.1f'))))
    if r.contraste:
        parties.append(textes.RESUME_CONTRASTE.format(r.contraste))
    if r.negatif:
        parties.append(textes.RESUME_NEGATIF)
    if r.gris:
        parties.append(textes.RESUME_GRIS)
    texte = ', '.join(parties) or textes.SANS_MODIFICATION
    return texte[0].upper() + texte[1:]


class Segment(QWidget):
    """Des choix côte à côte, un seul pris. Tab mène au choisi, les flèches passent à un autre."""

    choisi = Signal(str)

    def __init__(self, choix):
        super().__init__()
        self.setObjectName('segment')
        self.setAttribute(Qt.WA_StyledBackground)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(2, 2, 2, 2)
        boite.setSpacing(2)
        self.boutons = {}
        for cle, libelle in choix.items():
            b = bouton(libelle, coche=True)
            b.clicked.connect(lambda _=False, cle=cle: self.choisi.emit(cle))
            b.installEventFilter(self)
            boite.addWidget(b, 1)
            self.boutons[cle] = b

    def montrer(self, cle, causes):
        """`cle` choisi ; causes : {choix: pourquoi il est grisé, ou ''}."""
        entree = cle if not causes[cle] else next((f for f in self.boutons if not causes[f]), None)
        for f, b in self.boutons.items():
            b.setChecked(f == cle)
            b.setEnabled(not causes[f])
            b.setToolTip(causes[f])
            b.setFocusPolicy(Qt.StrongFocus if f == entree else Qt.ClickFocus)

    def eventFilter(self, objet, e):
        pas = {Qt.Key_Left: -1, Qt.Key_Up: -1, Qt.Key_Right: 1, Qt.Key_Down: 1}
        if e.type() != QEvent.KeyPress or e.key() not in pas:
            return False
        libres = [f for f, b in self.boutons.items() if b.isEnabled()]
        ici = next(f for f, b in self.boutons.items() if b is objet)
        cible = libres[(libres.index(ici) + pas[e.key()]) % len(libres)]
        self.choisi.emit(cible)
        self.boutons[cible].setFocus(Qt.TabFocusReason)
        return True


class Fichier(QObject):
    """Ce que le fichier de l'original dit, lu hors du fil de l'interface : ce qu'un fichier neuf n'aura pas, et,
    s'il peut être remplacé d'après l'image, son examen."""

    lu = Signal(object)    # (noms perdus, original.Examen, cause du refus, ou None), à chaque réponse
    fini = Signal()

    def __init__(self, parent, chemin, remplacable):
        super().__init__(parent)
        self.chemin, self.remplacable = chemin, remplacable
        self.resultat = None
        self.fil = threading.Thread(target=self._lire, daemon=True)

    def _lire(self):
        noms = inventaire.inventorier(self.chemin)
        if self.remplacable:
            self._dire(noms, None)    # la copie n'attend pas l'examen de l'original
            try:
                examen = original.examiner(self.chemin)
            except copie.Echec as e:
                examen = str(e)
            except Exception as e:    # un fichier inattendu : pas de remplacement
                examen = f'{type(e).__name__} : {e}'[:200]
            self._dire(noms, examen)
        else:
            self._dire(noms, None)
        try:
            self.fini.emit()
        except RuntimeError:
            pass

    def _dire(self, noms, examen):
        self.resultat = noms, examen
        try:
            self.lu.emit(self.resultat)
        except RuntimeError:    # la fenêtre a disparu entre-temps
            pass


class Metadonnees(QObject):
    """Balises de l'original, lues hors du fil de l'interface (un fichier du NAS peut être long à répondre)."""

    lues = Signal(object)    # Balises, ou False si elles sont illisibles

    def __init__(self, parent, chemin):
        super().__init__(parent)
        self.chemin = chemin

    def lancer(self):
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self):
        try:
            source = balises.lire(self.chemin)
        except Exception:    # illisibles, fichier parti : le dialogue le dit
            source = False
        try:
            self.lues.emit(source)
        except RuntimeError:    # la fenêtre a disparu entre-temps
            pass


def _filet():
    w = QWidget()
    w.setObjectName('filet')
    w.setAttribute(Qt.WA_StyledBackground)
    w.setFixedHeight(1)
    return w


class Dialogue(QDialog):
    """Ce qui sera écrit, et où. `image`, `pose`, `reglages` : l'état au moment de l'ouverture ; `cadre` : celui de
    l'image, coché d'avance si `rogner`."""

    def __init__(self, parent, image, pose, reglages, outils=False, cadre=None, rogner=False):
        super().__init__(parent)
        self.image, self.pose, self.reglages = image, pose, reglages
        self.cadre = cadre
        rogner = rogner and cadre is not None
        self._propose, self._choisi = None, False
        self._copie = ''    # nom de la copie, gardé quand on passe par « L'original »
        self.cle, self._format_choisi = 'tif', None
        self.sur = 'copie'    # « Une copie » à chaque ouverture (E24.1)
        self._source = None    # métadonnées, lues quand un format peut en perdre
        self._lecture = None
        self._fichier = None    # (noms perdus, examen de l'original), quand le fil les a rendus
        self.confirmation = None
        self.setWindowTitle(textes.ENREGISTRER)
        self.setModal(True)
        fond = QFrame()
        fond.setObjectName('dialogue')
        fond.setFixedWidth(LARGEUR)
        boite = QVBoxLayout(fond)
        boite.setContentsMargins(22, 18, 22, 18)
        boite.setSpacing(8)
        self.resume = discret(resume(pose, reglages, rogner))
        self.resume.setWordWrap(True)
        boite.addWidget(titre(textes.ENREGISTRER))
        boite.addWidget(self.resume)
        if outils:
            self.outils = discret(textes.COPIE_OUTILS)
            boite.addWidget(self.outils)
        if getattr(image, 'calculee', False):
            self.calcule = discret(textes.COPIE_RTI.format(textes.RENDUS[image.cle[1]].lower()))
            boite.addWidget(self.calcule)

        boite.addSpacing(6)
        boite.addWidget(discret(textes.OU))
        self.ou = Segment(textes.DESTINATIONS)
        self.ou.choisi.connect(self.choisir_destination)
        boite.addWidget(self.ou)
        self.refus_original = discret()
        self.refus_original.setWordWrap(True)
        boite.addWidget(self.refus_original)

        boite.addSpacing(6)
        boite.addWidget(discret(textes.FORMAT))
        self.formats = Segment({cle: textes.FORMATS[cle] for cle in formats_copie.FORMATS})
        self.formats.choisi.connect(self.choisir_format)
        boite.addWidget(self.formats)
        self.refus = discret()
        self.refus.setWordWrap(True)
        boite.addWidget(self.refus)

        self.rangee_qualite = QWidget()
        rangee = QHBoxLayout(self.rangee_qualite)
        rangee.setContentsMargins(0, 0, 0, 0)
        rangee.setSpacing(10)
        self.qualite = Curseur(1, 100, 1, formats_copie.QUALITE)
        self.qualite.setValue(formats_copie.QUALITE)
        self.qualite.setFixedWidth(260)
        self.qualite.setAccessibleName(textes.QUALITE)
        valeur = Valeur(self.qualite, '100')
        valeur.setText(str(formats_copie.QUALITE))
        self.qualite.valueChanged.connect(lambda v: valeur.setText(str(v)))
        for w in (discret(textes.QUALITE), self.qualite, valeur):
            rangee.addWidget(w)
        rangee.addStretch()
        boite.addWidget(self.rangee_qualite)

        boite.addSpacing(6)
        boite.addWidget(discret(textes.MODIFICATIONS))
        self.c_rotation = case_dialogue(textes.COPIE_ROTATION)
        self.c_rotation.setChecked(pose != DROIT)
        self.c_rotation.setEnabled(pose != DROIT)
        self.c_cadre = None
        if cadre is not None:
            self.c_cadre = case_dialogue()
            self.c_cadre.setChecked(rogner)
        self.c_tons = case_dialogue(textes.COPIE_TONS)    # jamais coché d'avance
        actifs = (reglages.exposition, reglages.contraste, reglages.negatif, reglages.gris)
        possibles = copie.tons_possibles(image)
        self.c_tons.setEnabled(any(actifs) and possibles)
        for w in (self.c_rotation, self.c_cadre, self.c_tons):
            if w is not None:
                boite.addWidget(w)
        if not possibles:
            note = discret(textes.TONS_CONVERTIS if image.origine else textes.TONS_IMPOSSIBLES)
            note.setContentsMargins(26, 0, 0, 0)
            boite.addWidget(note)

        # une image qui ne s'affiche pas ne s'écrit que morceau par morceau
        self.hors = image is parent.vue.hors[parent.vue.actif]
        self.c_rapide = case_dialogue(textes.RAPIDE)
        self.c_rapide.setChecked(self.hors)
        self.c_rapide.setEnabled(not self.hors and copie.rapide_possible(image))
        self.filet = _filet()
        boite.addWidget(self.filet)
        boite.addWidget(self.c_rapide)
        self.rangee_garde = QWidget()
        garde = QVBoxLayout(self.rangee_garde)
        garde.setContentsMargins(0, 0, 0, 0)
        garde.setSpacing(0)
        self.c_garder = case_dialogue(textes.GARDER_ORIGINAL)
        self.c_garder.setChecked(True)    # à chaque ouverture (E24.2)
        self.nom_garde = Nom()
        self.nom_garde.setObjectName('discret')
        self.nom_garde.setContentsMargins(26, 0, 0, 0)
        garde.addWidget(self.c_garder)
        garde.addWidget(self.nom_garde)
        boite.addWidget(self.rangee_garde)
        for case in (self.c_rotation, self.c_cadre, self.c_tons, self.c_rapide, self.c_garder):
            if case is not None:
                case.toggled.connect(lambda _: self._dire())

        ligne = QHBoxLayout()
        self.fichier = Nom()
        self.changer = bouton_dialogue(textes.COPIE_CHANGER, self.choisir)
        ligne.addWidget(self.fichier, 1)
        ligne.addWidget(self.changer)
        boite.addSpacing(6)
        boite.addLayout(ligne)
        self.format = discret()
        self.format.setWordWrap(True)
        self.attente = discret(textes.METADONNEES_LECTURE)
        self.avertissements, self.erreur = QLabel(), QLabel()
        boite.addWidget(self.format)
        boite.addWidget(self.attente)
        for libelle in (self.avertissements, self.erreur):
            libelle.setObjectName('modifie')
            libelle.setTextFormat(Qt.PlainText)
            libelle.setWordWrap(True)
            boite.addWidget(libelle)

        actions = QHBoxLayout()
        actions.addStretch()
        self.annuler = bouton_dialogue(textes.COPIE_ANNULER, self.reject)
        self.valider = bouton_dialogue(textes.COPIE_VALIDER, self.accept)
        actions.addWidget(self.annuler)
        actions.addWidget(self.valider)
        boite.addSpacing(6)
        boite.addLayout(actions)
        dehors = QVBoxLayout(self)
        dehors.setContentsMargins(0, 0, 0, 0)
        dehors.setSizeConstraint(QLayout.SetFixedSize)    # suit les éléments qui paraissent et disparaissent
        dehors.addWidget(fond)
        self._lire_fichier()
        self._dire()
        self.annuler.setDefault(True)    # Entrée n'écrit pas sans un choix, depuis une case non plus
        self.annuler.setFocus()

    def _dire_cadre(self):
        """Libellé de la case, résumé et copie par morceaux suivent le cadre."""
        rogne = self.c_cadre.isChecked()
        image, pose = self.image, self.choix()[0]
        vu = cadres.tourner(self.cadre, pose, image.largeur, image.hauteur)
        self.c_cadre.setText(textes.COPIE_ROGNER.format(vu.largeur, vu.hauteur))
        self.resume.setText(resume(self.pose, self.reglages, rogne))
        if self.hors:    # un cadre qui tient en mémoire se lit d'un bloc
            oblige = not (rogne and image.tient(self.cadre))
            if oblige or not self.c_rapide.isEnabled():
                self.c_rapide.blockSignals(True)
                self.c_rapide.setChecked(oblige)
                self.c_rapide.setEnabled(not oblige)
                self.c_rapide.blockSignals(False)

    def cadre_choisi(self):
        return self.cadre if self.c_cadre is not None and self.c_cadre.isChecked() else None

    def rapide(self):
        return self.sur == 'copie' and self.cle == 'tif' and self.c_rapide.isChecked()

    def choisir_format(self, cle):
        if self.sur == 'copie':    # sur l'original, le format est le sien
            self._format_choisi = cle
        self._dire()

    def choisir_destination(self, sur):
        self.sur = sur
        self._dire()

    def _lire_fichier(self):
        if getattr(self.image, 'calculee', False) or self.image.vectoriel:
            return
        # rattaché à la fenêtre : le fil peut finir après le dialogue
        lecture = Fichier(self.parent(), self.image.chemin, not original.empeche(self.image))
        lecture.lu.connect(self._recevoir_fichier, Qt.QueuedConnection)
        lecture.fini.connect(lecture.deleteLater, Qt.QueuedConnection)
        lecture.fil.start()
        lecture.fil.join(ATTENTE_LECTURE)
        self._fichier = lecture.resultat

    def _recevoir_fichier(self, resultat):
        if self._fichier != resultat:
            self._fichier = resultat
            self._dire()

    def _examen(self):
        """original.Examen, cause du refus, ou None tant que le fichier n'a pas répondu."""
        return self._fichier and self._fichier[1]

    def _refus_original(self):
        """(cause qui grise « L'original », examen en cours)."""
        refus = original.empeche(self.image)
        if refus:
            return refus, False
        image, cadre = self.image, self.cadre_choisi()
        # sur l'original, pas d'écriture par morceaux : l'image, ou son cadre, se lit d'un bloc
        if isinstance(image, zones.HorsMemoire) and (self.hors and cadre is None or not image.tient(cadre)):
            return textes.FORMAT_GRAND, False
        possibles = (self.pose != DROIT or self.cadre is not None
                     or self.c_tons.isEnabled())    # rien à enregistrer (E24.8)
        if not possibles:
            return textes.RIEN_A_ENREGISTRER, False
        examen = self._examen()
        if examen is None:
            return '', True
        return (examen, False) if isinstance(examen, str) else ('', False)

    @property
    def destination(self):
        """Le fichier qui sera écrit : la copie, ou l'original."""
        return self.image.chemin if self.sur == 'original' else self._copie

    @destination.setter
    def destination(self, chemin):
        self._copie = chemin

    def _nommer(self):
        """Le nom proposé suit le cadre et le format ; un nom choisi ne change que d'extension."""
        if self.sur == 'original':
            return
        ext = formats_copie.extension(self.cle, self.image.chemin)
        if not self._choisi:
            cle = textes.NOM_ROGNAGE if self.cadre_choisi() else None, ext
            if cle != self._propose:
                self._propose, self._copie = cle, copie.proposer(self.image.chemin, *cle)
        elif formats_copie.du_nom(self._copie) != self.cle:
            self._copie = os.path.splitext(self._copie)[0] + ext

    def _pertes(self):
        """(métadonnées que le format ne reprend pas, cause si elles sont illisibles, lecture en cours)."""
        image = self.image
        if getattr(image, 'calculee', False):
            return [], '', False
        if self._source is None:
            if self._lecture is None:
                # rattaché à la fenêtre : le fil peut finir après le dialogue
                self._lecture = Metadonnees(self.parent(), image.chemin)
                self._lecture.lues.connect(self._recevoir, Qt.QueuedConnection)
                self._lecture.lues.connect(self._lecture.deleteLater, Qt.QueuedConnection)
                self._lecture.lancer()
            return [], '', True
        if self._source is False:
            return [], textes.METADONNEES, False
        icc = self._source.icc or image.profil.octets or None
        rogne = self.cadre_choisi() is not None
        return formats_copie.pertes(self.cle, self._source, image, icc, rogne), '', False

    def _recevoir(self, source):
        self._source = source
        self._dire()

    def _dire(self):
        if self.cadre is not None:
            self._dire_cadre()
        image = self.image
        pose, reglages = self.choix()
        cadre = self.cadre_choisi()
        tons = reglages is not None and reglages != rendu.NEUTRE
        causes = {f: formats_copie.empeche(f, image, pose, cadre, tons) for f in formats_copie.FORMATS}
        refus, examen_en_cours = self._refus_original()
        sur = self.sur == 'original'
        self.ou.montrer(self.sur, {'copie': '', 'original': refus or (textes.ORIGINAL_EXAMEN if examen_en_cours
                                                                      else '')})
        self.refus_original.setText(textes.ORIGINAL_REFUS.format(refus[:1].lower() + refus[1:]) if refus else
                                    textes.ORIGINAL_EXAMEN if examen_en_cours else '')
        self.refus_original.setVisible(bool(refus) or examen_en_cours)

        origine = formats_copie.de_l_original(image)
        if sur:
            cle = origine
        else:    # celui de l'original s'il peut porter l'image ; rien n'est retenu
            cle = self._format_choisi or (origine if origine and not causes[origine] else 'tif')
        self.cle = cle
        self.formats.montrer(cle, {f: causes[f] if not sur or f == cle else textes.FORMAT_FIXE
                                   for f in formats_copie.FORMATS})
        groupes = {}
        for f, cause in causes.items():
            if cause and (not sur or f == cle):
                groupes.setdefault(cause[0].lower() + cause[1:], []).append(textes.FORMATS[f])
        self.refus.setText('\n'.join(textes.FORMAT_REFUS.format(', '.join(n), c) for c, n in groupes.items()))
        self.refus.setVisible(bool(groupes))
        self._nommer()
        self.fichier.dire(textes.COPIE_FICHIER.format(os.path.basename(self.destination)))
        self.fichier.setToolTip(bulle(self.destination))
        self.changer.setVisible(not sur)
        self.rangee_garde.setVisible(sur)
        self.nom_garde.setVisible(sur and self.c_garder.isChecked())
        if sur:
            try:
                prochain = os.path.basename(remplacement.nom_libre(image.chemin))
            except OSError:
                prochain = ''
            self.nom_garde.dire(prochain)
        self.valider.setText(textes.ORIGINAL_VALIDER if sur else textes.COPIE_VALIDER)

        recopie = formats_copie.sans_recompression(cle, image, cadre, tons)
        self.rangee_qualite.setVisible(cle == 'jpg' and not recopie)
        self.filet.setVisible(cle == 'tif' or sur)
        self.c_rapide.setVisible(cle == 'tif' and not sur)

        bits = formats_copie.profondeur(cle, image, tons)
        # les valeurs propres au fichier s'écrivent telles quelles
        profondeur = image.origine.profondeur if image.origine and cle == 'tif' else textes.BITS.format(bits)
        perte = textes.SANS_RECOMPRESSION if recopie else textes.AVEC_PERTE if cle == 'jpg' else textes.SANS_PERTE
        garde = cadre or cadres.Cadre(0, 0, image.largeur, image.hauteur)
        details = [textes.COPIE_FORMAT.format(textes.FORMATS[cle], profondeur, perte),
                   textes.COPIE_DIMENSIONS.format(*cadres.tournees(pose, garde.largeur, garde.hauteur))]
        if image.pages > 1 and not recopie:    # la recopie garde tout le fichier
            details.append(textes.COPIE_PAGE.format(image.pages))
        self.format.setText('   '.join(details))

        avis, illisible, attente, noms = [], '', False, []
        if not recopie:
            if bits == 8 and not image.origine and image.bits > 8:
                avis.append(textes.REDUITS.format(image.bits))
            if tons:
                avis.append(textes.TONS_8_BITS if bits == 8 else textes.COPIE_RECALCULEES)
            if sur and bits == 16 and image.bits < 16:
                avis.append(textes.PASSE_16.format(image.bits))
            if cle == 'jpg' and origine == 'jpg':
                avis.append(textes.RECOMPRESSE)
            if not causes[cle]:
                if cle != 'tif':
                    noms, illisible, attente = self._pertes()
                attente = attente or self._fichier is None and not getattr(image, 'calculee', False) \
                    and not image.vectoriel
                if self._fichier:
                    noms = noms + self._fichier[0]
                    if cadre is not None and self._source:
                        noms += inventaire.cadrage(self._source)
                noms = list(dict.fromkeys(noms))
                if noms:
                    avis.append(textes.NON_REPRIS.format(', '.join(noms)))
        self._noms = noms
        examen = self._examen()
        if sur and isinstance(examen, original.Examen):
            # la date de création reste à `_original` : dite seulement quand il n'est pas gardé
            avis += [m for m in examen.mentions if m != textes.CREATION]
        self.avertissements.setText('\n'.join(avis))
        self.avertissements.setVisible(bool(avis))

        cause = causes[cle] or (refus if sur else textes.NOM_PRIS if copie.existe(self.destination) else '') \
            or illisible
        if not cause and sur and pose == DROIT and not tons and cadre is None:
            cause = textes.RIEN_A_ENREGISTRER
        if not cause and self.rapide() and isinstance(image, zones.HorsMemoire):
            cause = image.empeche_copie(pose, cadre)
        attente = attente or sur and self._fichier is None
        self.erreur.setText(cause)
        self.erreur.setVisible(bool(cause))
        self.attente.setVisible(attente)
        self.valider.setEnabled(not cause and not attente)

    def garder(self):
        """None pour une copie ; sinon, vrai si l'original est gardé à côté."""
        return self.c_garder.isChecked() if self.sur == 'original' else None

    def pertes_definitives(self):
        """Ce que la confirmation nomme avant de supprimer l'original (E24.3)."""
        image, reglages, cadre = self.image, self.choix()[1], self.cadre_choisi()
        tons = reglages is not None and reglages != rendu.NEUTRE
        lignes = [textes.PERTE_NOTE.format(os.path.basename(image.chemin))]
        if cadre is not None:
            lignes.append(textes.PERTE_PIXELS)
        if tons:
            lignes.append(textes.PERTE_TONS)
        if self.cle == 'jpg' and not formats_copie.sans_recompression('jpg', image, cadre, tons):
            lignes.append(textes.PERTE_JPEG)
        if self._noms:
            lignes.append(textes.NON_REPRIS.format(', '.join(self._noms)))
        examen = self._examen()
        return lignes + (examen.mentions if isinstance(examen, original.Examen) else [])

    def accept(self):
        if self.sur == 'copie':
            super().accept()
            return
        if not self.valider.isEnabled():
            return
        if self.c_garder.isChecked():
            super().accept()
            return
        self.confirmation = Confirmation(self, textes.PERTE_TITRE, self.pertes_definitives(), textes.COPIE_ANNULER,
                                         textes.PERTE_VALIDER)
        self.confirmation.accepted.connect(lambda: QDialog.accept(self))
        self.confirmation.open()

    def demander_destination(self):
        filtres = {f: textes.FILTRE_COPIE.format(textes.FORMATS[f], ' '.join('*' + e for e in connues))
                   for f, connues in formats_copie.EXTENSIONS.items()}
        # sans confirmation de remplacement : un nom pris est refusé, jamais remplacé
        d = QFileDialog(self, textes.COPIE, os.path.dirname(self.destination), ';;'.join(filtres.values()))
        d.selectNameFilter(filtres[self.cle])
        d.setAcceptMode(QFileDialog.AcceptSave)
        d.setOption(QFileDialog.DontConfirmOverwrite)
        d.setLabelText(QFileDialog.Accept, textes.COPIE_CHOISIR)
        d.setLabelText(QFileDialog.Reject, textes.COPIE_ANNULER)
        d.selectFile(os.path.basename(self.destination))
        chemin = d.selectedFiles()[0] if d.exec() else ''
        d.deleteLater()
        return chemin

    def choisir(self):
        chemin = self.demander_destination()
        if chemin:
            self._copie, self._format_choisi = copie.nommer(os.path.abspath(chemin), self.cle)
            self._choisi = True
            self._dire()

    def choix(self):
        """(pose, réglages) à écrire."""
        return (self.pose if self.c_rotation.isChecked() else DROIT,
                self.reglages if self.c_tons.isChecked() else None)


class Ecriture(QObject):
    """Un enregistrement, hors du fil de l'interface."""

    fini = Signal(object)    # chemin écrit, Echec, ou None après annulation
    avance = Signal(int)     # part faite d'une copie à ouverture rapide, en pour cent

    def __init__(self):
        super().__init__()
        self._fil = None
        self.annule = threading.Event()
        self.destination = ''
        self.garder = None    # None : une copie ; sinon l'original est remplacé

    def occupe(self):
        return self._fil is not None

    def lancer(self, image, destination, pose, reglages, rapide=False, cadre=None, qualite=formats_copie.QUALITE,
               garder=None):
        self.annule = threading.Event()
        self.destination, self.garder = destination, garder
        # pas un fil démon : à la sortie, Python attend qu'il ait retiré son fichier provisoire
        self._fil = threading.Thread(target=self._travailler, args=(image, destination, pose, reglages, self.annule,
                                                                    rapide, cadre, qualite))
        self._fil.start()

    def _travailler(self, image, destination, pose, reglages, annule, rapide, cadre, qualite):
        dit = 0

        def avancer(part):
            nonlocal dit
            if int(part * 100) > dit:
                dit = int(part * 100)
                self.avance.emit(dit)

        try:
            if self.garder is None:
                resultat = copie.enregistrer(image, destination, pose, reglages, annule, rapide, avancer, cadre,
                                             qualite)
            else:
                resultat = original.enregistrer(image, pose, reglages, cadre, qualite, self.garder, annule)
        except Annule:
            resultat = None
        except copie.Echec as e:
            resultat = e
        self.fini.emit(resultat)

    def termine(self):
        if self._fil is not None:
            self._fil.join()
            self._fil = None

    def annuler(self):
        self.annule.set()

    def arreter(self):
        self.annuler()
        if self._fil is not None:
            self._fil.join(timeout=30)


class Avis(QWidget):
    """Sur l'image : enregistrement en cours, puis son issue."""

    def __init__(self, parent, annuler):
        super().__init__(parent)
        self.setObjectName('puce')
        flottant(self)
        self.texte = QLabel()
        self.texte.setTextFormat(Qt.PlainText)
        self.annuler = bouton(textes.COPIE_ANNULER, annuler)
        self.fermer = bouton(textes.FERMER, self.hide)
        self.terminer = bouton(textes.TERMINER, lambda: None)    # original resté à côté (E17.14)
        boite = QHBoxLayout(self)
        boite.setContentsMargins(12, 3, 4, 3)
        boite.addWidget(self.texte)
        boite.addWidget(self.annuler)
        boite.addWidget(self.terminer)
        boite.addWidget(self.fermer)
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.timeout.connect(self.hide)
        self.hide()

    def dire(self, texte, en_cours=False, bref=False, terminer=False):
        self.minuterie.stop()
        self.texte.setText(texte)
        self.annuler.setVisible(en_cours)
        self.terminer.setVisible(terminer)
        self.fermer.setVisible(not en_cours and not bref)
        self.layout().setContentsMargins(12, 3, 4 if en_cours or not bref else 12, 3 if en_cours or not bref else 8)
        self.show()
        self.raise_()
        if bref:
            self.minuterie.start(DUREE_AVIS)


class Enregistrement(QObject):
    """La commande « Enregistrer » de la fenêtre : dialogue, écriture, avis."""

    change = Signal()       # la copie devient possible, ou ne l'est plus
    ecrit = Signal(str)     # chemin de la copie faite
    remplace = Signal(object)    # original.Resultat : l'original a été remplacé

    def __init__(self, fenetre, vue, avis):
        super().__init__(fenetre)
        self.fenetre, self.vue = fenetre, vue
        self.dialogue = None
        self.autre_ecriture = lambda: False    # jamais deux écritures à la fois
        self.ecriture = Ecriture()
        self.ecriture.fini.connect(self._finie, Qt.QueuedConnection)
        self.ecriture.avance.connect(self._avancee, Qt.QueuedConnection)
        self.avis = avis
        self.avis.annuler.clicked.connect(lambda _=False: fenetre.setFocus())

    def _image(self):
        """L'image du côté actif, ou celle qui ne s'affiche pas mais peut s'enregistrer."""
        return self.vue.image or self.vue.hors[self.vue.actif]

    def possible(self):
        return not copie.empeche(self._image()) and not self.ecriture.occupe() and not self.autre_ecriture()

    def ouvrir(self):
        """Dialogue pour l'image du côté actif."""
        if not self.possible():
            return
        if self.dialogue is not None:
            self.dialogue.deleteLater()
        rognage = self.vue.rognage
        if self.vue.image is None:
            image = self._image()
            self.dialogue = Dialogue(self.fenetre, image, DROIT, rendu.NEUTRE, cadre=rognage.cadre_de(image),
                                     rogner=rognage.en_cours)
        else:
            image = self.vue.montree(self.vue.actif)    # un RTI : sous la lumière de ce moment
            outils = (self.vue.mode == DIFFERENCE or self.vue.aides[self.vue.actif].filtres != AUCUN
                      or self.vue.recalage(self.vue.actif) is not None)
            cadre = None if getattr(image, 'calculee', False) else rognage.cadre_de(image)
            self.dialogue = Dialogue(self.fenetre, image, self.vue.pose, self.vue.reglages, outils, cadre,
                                     rognage.en_cours)
        self.dialogue.accepted.connect(self._lancer)
        self.dialogue.open()

    def _lancer(self):
        d = self.dialogue
        if self.ecriture.occupe() or self.autre_ecriture():
            return
        if d.garder() is not None:
            self.vue.porter(d.choix()[0])
        self.avis.dire(textes.COPIE_EN_COURS, en_cours=True)
        self.ecriture.lancer(d.image, d.destination, *d.choix(), d.rapide(), d.cadre_choisi(), d.qualite.value(),
                             d.garder())
        self.change.emit()
        self.fenetre.setFocus()

    def _avancee(self, pour_cent):
        if self.ecriture.occupe():
            self.avis.dire(textes.COPIE_AVANCE.format(pour_cent), en_cours=True)

    def _finie(self, resultat):
        self.ecriture.termine()
        if resultat is None:
            self.avis.hide()
        elif isinstance(resultat, copie.Echec):
            if self.ecriture.garder is None:
                self.avis.dire(textes.COPIE_ECHEC.format(resultat))
            else:
                self.avis.dire(textes.ORIGINAL_ECHEC.format(resultat))
                self.ecrit.emit(self.ecriture.destination)    # un nom de garde resté est repris au listage
        elif isinstance(resultat, original.Resultat):
            texte, conserve = textes.ORIGINAL_REMPLACE.format(os.path.basename(resultat.chemin)), resultat.conserve
            reste = bool(conserve) and conserve.endswith(remplacement.GARDE)
            if conserve:
                gabarit = textes.ORIGINAL_GARDE if reste else textes.ORIGINAL_NOMME
                texte += '. ' + gabarit.format(os.path.basename(conserve))
            self.avis.dire(texte, bref=not reste)
            self.remplace.emit(resultat)
        else:
            self.avis.dire(textes.COPIE_FAITE.format(os.path.basename(resultat)), bref=True)
            self.ecrit.emit(resultat)
        self.change.emit()
