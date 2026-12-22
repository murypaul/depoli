"""Zones écrêtées et histogramme des valeurs du fichier, hors du fil de l'interface."""
import threading
from functools import partial

from PySide6.QtCore import Signal

from depoli import noyau
from depoli.lecture import zones
from depoli.lecture.erreurs import Annule
from depoli.lecture.fils import Travailleur

FILS = max(1, noyau.FILS // 2)    # l'affichage garde sa part des cœurs


def analyser(image, annule=None):
    """Remplit image.marques (un niveau par niveau de pyramide) et image.histogramme.

    Image lue par zones : calcule aussi ses niveaux réduits exacts."""
    if isinstance(image, zones.ImageZones):
        image.calculer(annule)
        return
    marques, histogramme = noyau.analyse(image.valeurs, FILS)
    niveaux = [marques]
    while len(niveaux) < len(image.niveaux):
        niveaux.append(noyau.reduire(niveaux[-1], FILS))
    image.histogramme, image.marques = histogramme, niveaux


class Analyse(Travailleur):
    fini = Signal(object, bool)    # image, réussite
    avance = Signal(object)        # image dont le parcours a avancé d'un pour cent

    def __init__(self):
        super().__init__()
        self._voulues, self._en_cours = [], None    # les deux dernières demandes : les images affichées
        self._abandon = threading.Event()
        self._lancer(self._travailler)

    def demander(self, image):
        with self._verrou:
            en_cours = image is self._en_cours and not self._abandon.is_set()
            if image.marques is None and not getattr(image, 'indisponible', False) and not en_cours:
                self._voulues = [i for i in self._voulues if i is not image][-1:] + [image]
                self._verrou.notify_all()

    def garder(self, images):
        """Abandonne le calcul des images qui ne sont plus montrées."""
        with self._verrou:
            for image in [*self._voulues, self._en_cours]:
                if image is not None and image not in images:
                    self._lacher(image)

    def annuler(self, image):
        with self._verrou:
            self._lacher(image)

    def _lacher(self, image):    # sous verrou
        image.demandee, image.avancement = False, 0
        self._voulues = [i for i in self._voulues if i is not image]
        if image is self._en_cours:
            self._abandon.set()

    def _avancer(self, image, abandon, part):
        pour_cent = int(part * 100)
        if pour_cent != image.avancement and not abandon.is_set():
            image.avancement = pour_cent
            self.avance.emit(image)

    def occupe(self):
        with self._verrou:
            return bool(self._voulues) or self._en_cours is not None

    def _interrompre(self):
        self._abandon.set()

    def _travailler(self):
        while True:
            with self._verrou:
                while not self._arret and not self._voulues:
                    self._verrou.wait()
                if self._arret:
                    return
                image = self._en_cours = self._voulues.pop(0)
                abandon = self._abandon = threading.Event()
            try:
                if isinstance(image, zones.ImageZones):
                    abandon.avancer = partial(self._avancer, image, abandon)
                    analyser(image, abandon)
                else:
                    analyser(image)
            except Annule:
                pass
            except MemoryError:
                image.indisponible = True
            except Exception as e:    # fichier devenu illisible : aucune erreur ne doit arrêter le fil
                image.erreur = str(e)[:200]
            with self._verrou:
                self._en_cours = None
            if not self._arret and not abandon.is_set():
                self.fini.emit(image, image.marques is not None)
            image = None
