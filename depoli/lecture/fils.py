"""Base des objets qui travaillent hors du fil de l'interface : verrou, fils démons, arrêt."""
import threading

from PySide6.QtCore import QObject


class Travailleur(QObject):
    def __init__(self):
        super().__init__()
        self._verrou = threading.Condition()
        self._arret = False
        self._fils = []

    def _lancer(self, *taches):
        for tache in taches:
            fil = threading.Thread(target=tache, daemon=True)
            fil.start()
            self._fils.append(fil)

    def _interrompre(self):
        """À l'arrêt, sous verrou : signale l'abandon aux travaux en cours."""

    def arreter(self):
        with self._verrou:
            self._arret = True
            self._interrompre()
            self._verrou.notify_all()
        for fil in self._fils:
            fil.join(timeout=10)
