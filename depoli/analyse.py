"""Zones écrêtées et histogramme des valeurs du fichier, hors du fil de l'interface."""
import threading

from PySide6.QtCore import QObject, Signal

from depoli import noyau

FILS = max(1, noyau.FILS // 2)    # l'affichage garde sa part des cœurs


def analyser(image):
    """Remplit image.marques (un niveau par niveau de pyramide) et image.histogramme."""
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
        self._voulue = self._en_cours = None    # seule la dernière demande compte
        self._arret = False
        self._fil = threading.Thread(target=self._travailler, daemon=True)
        self._fil.start()

    def demander(self, image):
        with self._verrou:
            if image.marques is None and image is not self._en_cours:
                self._voulue = image
                self._verrou.notify_all()

    def occupe(self):
        with self._verrou:
            return self._voulue is not None or self._en_cours is not None

    def arreter(self):
        with self._verrou:
            self._arret = True
            self._verrou.notify_all()
        self._fil.join(timeout=10)

    def _travailler(self):
        while True:
            with self._verrou:
                while not self._arret and self._voulue is None:
                    self._verrou.wait()
                if self._arret:
                    return
                image = self._en_cours = self._voulue
                self._voulue = None
            try:
                analyser(image)
            except MemoryError:
                pass
            with self._verrou:
                self._en_cours = None
            if not self._arret:
                self.fini.emit(image, image.marques is not None)
