"""Zones écrêtées et histogramme des valeurs du fichier, hors du fil de l'interface."""
import threading

from PySide6.QtCore import QObject, Signal

from depoli import lecture, noyau, zones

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


class Analyse(QObject):
    fini = Signal(object, bool)    # image, réussite

    def __init__(self):
        super().__init__()
        self._verrou = threading.Condition()
        self._voulues, self._en_cours = [], None    # les deux dernières demandes : les images affichées
        self._abandon = threading.Event()
        self._arret = False
        self._fil = threading.Thread(target=self._travailler, daemon=True)
        self._fil.start()

    def demander(self, image):
        with self._verrou:
            if image.marques is None and not getattr(image, 'indisponible', False) and image is not self._en_cours:
                self._voulues = [i for i in self._voulues if i is not image][-1:] + [image]
                self._verrou.notify_all()

    def garder(self, images):
        """Abandonne le calcul des images qui ne sont plus montrées."""
        with self._verrou:
            self._voulues = [i for i in self._voulues if i in images]
            if self._en_cours is not None and self._en_cours not in images:
                self._abandon.set()

    def occupe(self):
        with self._verrou:
            return bool(self._voulues) or self._en_cours is not None

    def arreter(self):
        with self._verrou:
            self._arret = True
            self._abandon.set()
            self._verrou.notify_all()
        self._fil.join(timeout=10)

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
                    analyser(image, abandon)
                else:
                    analyser(image)
            except lecture.Annule:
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
