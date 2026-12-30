"""Quelles images sont à l'écran : chemins des deux côtés, dossier parcouru, lectures et calculs en fond."""
import os

from PySide6.QtCore import QObject, Qt, Signal

from depoli import textes
from depoli.lecture import analyse, chargeur, dossier, prise, zones
from depoli.lecture.erreurs import Illisible
from depoli.orientation import DROIT


class Navigation(QObject):
    """Donne à la vue l'image de chaque côté. Le second ne sert qu'en comparaison."""

    change = Signal()            # le nom ou la place de l'image active
    liste_recue = Signal()       # le dossier de l'image active est parcouru
    a_renseigner = Signal()      # ce que la vue montre a changé sans qu'elle le signale
    comparaison_ouverte = Signal()

    def __init__(self, parent, vue, budget, lire):
        super().__init__(parent)
        self.vue = vue
        self.chemins = [None, None]
        self._montre = [None, None]    # chemin dont chaque côté montre l'image ou l'erreur
        self.dossiers = {}             # dossier -> images, pour les côtés affichés
        self.garder = False            # zoom, position et réglages conservés d'une image à l'autre
        self.au_repos = {}             # fichier réécrit -> original.Resultat, jusqu'à ce qu'il soit relu
        self.sens = 1                  # du dernier défilement : le préchargement va d'abord par là
        self.chargeur = chargeur.Chargeur(budget, lire=lire)
        self.chargeur.charge.connect(self._recu, Qt.QueuedConnection)
        self.chargeur.liste.connect(self._liste, Qt.QueuedConnection)
        self.analyse = analyse.Analyse()
        self.prises = prise.Prises()
        self.prises.lue.connect(self.a_renseigner, Qt.QueuedConnection)
        self.lecteur = zones.Lecteur()
        self.lecteur.arrive.connect(self.zone_lue, Qt.QueuedConnection)
        vue.lecteur = self.lecteur

    @property
    def courant(self):
        return self.chemins[self.vue.actif]

    @property
    def images(self):
        """Images du dossier du côté actif."""
        return self.dossiers.get(os.path.dirname(self.courant or ''), [])

    @staticmethod
    def _absolu(chemin):
        """Chemin absolu ; un dossier Relight s'ouvre par son info.json."""
        chemin = os.path.abspath(chemin)
        return (dossier.info_dans(chemin) or chemin) if os.path.isdir(chemin) else chemin

    def ouvrir(self, chemin):
        """`chemin` seul à l'écran ; la comparaison en cours doit être fermée."""
        self._choisir(self._absolu(chemin))

    def comparer(self, chemin):
        """Hors comparaison, `chemin` arrive à droite ; en comparaison, il remplace le côté actif."""
        chemin = self._absolu(chemin)
        if not self.vue.mode:
            self._montre[1] = None
            self.chemins[1] = chemin
            self.vue.comparer()
            self.comparaison_ouverte.emit()
        self._choisir(chemin)

    def _choisir(self, chemin):
        """Change l'image du côté actif."""
        if os.path.dirname(chemin) != os.path.dirname(self.courant or ''):
            self.sens = 1
        if chemin != self.courant and not self.garder and not self.vue.mode:
            self.vue.reinitialiser()
        self.chemins[self.vue.actif] = chemin
        self.change.emit()
        self.demander()
        self.chargeur.lister(chemin)

    def quitter_comparaison(self):
        """L'image du côté actif reste."""
        a = self.vue.actif
        self.chemins = [self.chemins[a], None]
        self._montre = [self._montre[a], None]
        self.vue.seul()

    def voisine(self, k, pas):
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

    def aller(self, pas=0, index=None):
        """Fait défiler le côté actif dans son dossier."""
        images = self.images
        if self.courant not in images:
            return
        self.sens = (1 if pas > 0 else -1) if index is None else (-1 if index < 0 else 1)
        if index is None:
            chemin = self.voisine(self.vue.actif, pas)
        else:
            chemin = images[index % len(images)]
            if self.vue.mode and chemin == self.chemins[1 - self.vue.actif]:
                chemin = images[(index + (1 if index >= 0 else -1)) % len(images)]
        if chemin and chemin != self.courant:
            self._choisir(chemin)

    def viser(self):
        """Dit au chargeur la taille à laquelle les prochaines images se verront en entier (E15.3)."""
        gardee = self.garder or self.vue.mode    # sinon, la suivante arrive sans rotation
        self.chargeur.viser(self.vue.cible(self.vue.pose if gardee else DROIT))

    def _suite(self):
        """Le reste du dossier : d'abord dans le sens du défilement, puis l'autre côté (E15.2)."""
        images = self.images
        if self.courant not in images:
            return []
        i = images.index(self.courant)
        avant, apres = images[:i][::-1], images[i + 1:]
        return apres + avant if self.sens > 0 else avant + apres

    def demander(self):
        """Demande les images à montrer, leurs voisines puis le dossier ; montre celles qui sont déjà là."""
        a = self.vue.actif
        voisines = [c for c in (self.voisine(a, self.sens), self.voisine(a, -self.sens)) if c]
        self.viser()
        image = self.chargeur.demander(self.courant, voisines, self.chemins[1 - a] if self.vue.mode else None,
                                       self._suite())
        for k in self.vue.cotes():
            chemin = self.chemins[k]
            trouvee = image if k == a else self.chargeur.image(chemin)
            if trouvee is not None:
                self._montre[k] = chemin
                if trouvee is not self.vue.images[k]:
                    self._afficher(trouvee, k)
            elif self._montre[k] != chemin:
                self.vue.vider(textes.LECTURE, k)
                self.a_renseigner.emit()

    def _recu(self, chemin, resultat):
        for k in self.vue.cotes():
            if chemin != self.chemins[k]:
                continue    # chargement périmé, ou de l'autre côté
            self._montre[k] = chemin
            if isinstance(resultat, Illisible):
                self._mettre_au_repos(getattr(resultat, 'image', None))
                self.vue.vider(textes.ILLISIBLE.format(dossier.nom(chemin), resultat), k,
                               getattr(resultat, 'image', None))
                self.a_renseigner.emit()
            elif resultat is not self.vue.images[k]:
                self._afficher(resultat, k)

    def _afficher(self, image, k):
        self._mettre_au_repos(image)
        self.vue.montrer(image, k)
        self.a_renseigner.emit()

    def zone_lue(self, image):
        for k in self.vue.cotes():
            if self.vue.images[k] is image and image.erreur:
                self.vue.vider(textes.ILLISIBLE.format(os.path.basename(image.chemin),
                                                       textes.DEFECTUEUX.format(image.erreur)), k)
                self.a_renseigner.emit()
            elif self.vue.images[k] is image:
                self.vue.actualiser()

    def _liste(self, chemin, images):
        utiles = {os.path.dirname(c) for c in self.chemins if c}
        parent_ = os.path.dirname(chemin)
        if parent_ not in utiles or chemin not in images:
            return
        self.dossiers = {d: v for d, v in self.dossiers.items() if d in utiles}
        self.dossiers[parent_] = images
        self.liste_recue.emit()

    def relister(self, fichier):
        """Un fichier vient d'être créé : relit le dossier s'il est affiché."""
        for chemin in self.chemins:
            if chemin and os.path.dirname(chemin) == os.path.dirname(fichier):
                self.chargeur.lister(chemin)
                break

    def relire(self, fichier):
        """Le fichier a été remplacé : s'il est affiché, il est relu, zoom, position et réglages gardés."""
        self.chargeur.oublier(fichier)
        if fichier in [self.chemins[k] for k in self.vue.cotes()]:
            self.demander()
        self.relister(fichier)

    def remplace(self, resultat):
        """L'image modifiée a pris la place de son original (E24.9) : relue, et ce qui y a été écrit revient au
        repos quand elle arrive, pas avant."""
        self.au_repos[resultat.chemin] = resultat
        self.vue.rognage.remplace(resultat)
        self.relire(resultat.chemin)

    def _mettre_au_repos(self, image):
        resultat = self.au_repos.get(getattr(image, 'chemin', None))
        if resultat is None or image.signature == resultat.avant:
            return
        del self.au_repos[image.chemin]
        cotes = [k for k in self.vue.cotes() if self.chemins[k] == image.chemin]
        self.vue.au_repos(cotes, resultat.pose, resultat.reglages)

    def abandonner(self):
        """Arrête les lectures et calculs des images qui ne sont plus à l'écran."""
        montrees = [i for i in self.vue.images if i is not None]
        self.lecteur.garder(montrees)
        self.analyse.garder(montrees)

    def analyser(self, infos_ouvertes):
        """Demande l'histogramme et les zones écrêtées quand ils sont à montrer.

        Image lue par zones : toujours si ses niveaux réduits exacts tiennent en mémoire, sinon seulement à la
        demande. Aperçu : rien, l'image complète suit."""
        a = self.vue.actif
        voulues = [self.vue.images[k] for k in (a, 1 - a)
                   if self.vue.aides[k].ecretage or k == a and infos_ouvertes]
        voulues += [i for i in self.vue.images if isinstance(i, zones.ImageZones)]
        for i in voulues:
            if isinstance(i, zones.ImageZones) and not (i.complet or i.demandee):
                continue
            if i is not None and not i.apercu and not i.origine and not i.vectoriel and i.marques is None:
                self.analyse.demander(i)

    def arreter(self):
        self.chargeur.arreter()
        self.analyse.arreter()
        self.prises.arreter()
        self.lecteur.arreter()
