"""Chargements hors du fil de l'interface : priorités, abandon, préchargement, budget en octets."""
import os
import threading
from collections import OrderedDict

from PySide6.QtCore import QObject, Signal

from depoli import dossier, lecture

PLAFOND = 8 << 30


def budget_defaut():
    total = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') if hasattr(os, 'sysconf') else 16 << 30
    return min(total // 4, PLAFOND)


class Chargeur(QObject):
    charge = Signal(str, object)    # chemin, Charge ou Illisible
    liste = Signal(str, list)       # chemin demandé, images de son dossier

    def __init__(self, budget=None, fils=2, lire=lecture.charger):
        super().__init__()
        self.budget = budget or budget_defaut()
        self._lire = lire
        self._verrou = threading.Condition()
        self._cache = OrderedDict()     # chemin -> Charge
        self._voulus = []               # courante d'abord
        self._en_cours = {}             # chemin -> Event d'abandon
        self._faits = set()             # traités depuis la dernière demande
        self._gardees = 1             # en tête de _voulus : les images affichées
        self._a_lister = []           # deux au plus, une par image affichée
        self._arret = False
        self._fils = [threading.Thread(target=self._travailler, daemon=True) for _ in range(fils)]
        self._fils.append(threading.Thread(target=self._parcourir, daemon=True))
        for f in self._fils:
            f.start()

    def demander(self, courante, voisines=(), autre=None):
        """Ordonne les chargements ; rend l'image courante si elle est déjà en mémoire.

        `autre` : seconde image affichée. Aucune des deux n'est évincée."""
        with self._verrou:
            affichees = [courante] if autre in (None, courante) else [courante, autre]
            self._gardees = len(affichees)
            self._voulus = list(dict.fromkeys([*affichees, *voisines]))
            self._faits.clear()
            for chemin, abandon in self._en_cours.items():
                if chemin not in self._voulus:
                    abandon.set()
            image = self._cache.get(courante)
            if image is not None:
                self._cache.move_to_end(courante)
            self._reduire()
            self._verrou.notify_all()
            return image

    def lister(self, chemin):
        with self._verrou:
            autres = [c for c in self._a_lister if c != chemin]
            self._a_lister = autres[-1:] + [chemin]
            self._verrou.notify_all()

    def en_memoire(self, chemin):
        with self._verrou:
            return chemin in self._cache

    def image(self, chemin):
        """L'image déjà en mémoire, ou None."""
        with self._verrou:
            return self._cache.get(chemin)

    def occupe(self):
        with self._verrou:
            return bool(self._en_cours) or bool(self._a_lister) or self._suivant() is not None

    def octets(self):
        with self._verrou:
            return sum(i.octets for i in self._cache.values())

    def arreter(self):
        with self._verrou:
            self._arret = True
            for abandon in self._en_cours.values():
                abandon.set()
            self._verrou.notify_all()
        for f in self._fils:
            f.join(timeout=10)
        self._cache.clear()

    # sous verrou
    def _reduire(self):
        """Retire les images les moins utiles jusqu'au budget ; les images affichées restent toujours."""
        total = sum(i.octets for i in self._cache.values())
        autres = [c for c in self._cache if c not in self._voulus]
        for chemin in autres + [c for c in reversed(self._voulus[self._gardees:]) if c in self._cache]:
            if total <= self.budget:
                break
            total -= self._cache.pop(chemin).octets

    def _suivant(self):
        for chemin in self._voulus:
            if chemin not in self._faits and chemin not in self._en_cours:
                return chemin
        return None

    def _travailler(self):
        while True:
            with self._verrou:
                while not self._arret and self._suivant() is None:
                    self._verrou.wait()
                if self._arret:
                    return
                chemin = self._suivant()
                abandon = self._en_cours[chemin] = threading.Event()
                connue = self._cache.get(chemin)
            resultat = None
            try:
                if connue is None or self._perimee(connue):
                    resultat = self._lire(chemin, abandon)
            except lecture.Annule:
                pass
            except Exception as e:    # aucune erreur ne doit arrêter le fil
                resultat = e if isinstance(e, lecture.Illisible) else lecture.Illisible(str(e))
            with self._verrou:
                del self._en_cours[chemin]
                utile = chemin in self._voulus and not abandon.is_set()
                if utile:
                    self._faits.add(chemin)
                    if isinstance(resultat, lecture.Charge):
                        self._cache[chemin] = resultat
                        self._reduire()
                    elif resultat is not None:
                        self._cache.pop(chemin, None)
                self._verrou.notify_all()
            if utile and resultat is not None and not self._arret:
                self.charge.emit(chemin, resultat)

    @staticmethod
    def _perimee(image):
        try:
            etat = os.stat(image.chemin)
        except OSError:
            return True
        return (etat.st_mtime_ns, etat.st_size) != image.signature

    def _parcourir(self):
        while True:
            with self._verrou:
                while not self._arret and not self._a_lister:
                    self._verrou.wait()
                if self._arret:
                    return
                chemin = self._a_lister[0]
            images = dossier.lister(chemin)
            with self._verrou:
                encore = chemin in self._a_lister
                if encore:
                    self._a_lister.remove(chemin)
            if encore and not self._arret:
                self.liste.emit(chemin, images)
