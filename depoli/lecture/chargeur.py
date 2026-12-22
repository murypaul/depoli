"""Chargements hors du fil de l'interface : priorités, abandon, préchargement, budget en octets."""
import os
import threading
from collections import OrderedDict

from PySide6.QtCore import Signal

from depoli.lecture import dossier, fichier, memoire
from depoli.lecture.erreurs import Annule, Illisible
from depoli.lecture.fils import Travailleur

LECTEURS = 2    # fils de lecture : l'image affichée et une voisine


class Suivi(threading.Event):
    """L'abandon d'un chargement, et ce que la lecture peut demander à celui qui l'attend."""

    def __init__(self, budget, publier, liberer):
        super().__init__()
        self.budget, self.publier, self.liberer = budget, publier, liberer


class Chargeur(Travailleur):
    charge = Signal(str, object)    # chemin, Charge ou Illisible
    liste = Signal(str, list)       # chemin demandé, images de son dossier

    def __init__(self, budget=None, lire=fichier.charger):
        super().__init__()
        self.budget = budget or memoire.budget_defaut()
        self._lire = lire
        self._cache = OrderedDict()     # chemin -> Charge
        self._voulus = []               # courante d'abord
        self._en_cours = {}             # chemin -> Suivi (abandon)
        self._apercus = {}              # chemin -> aperçu d'une image encore en lecture
        self._courtes = set()           # images affichées en lecture dont la voisine peut suivre
        self._faits = set()             # traités depuis la dernière demande
        self._gardees = 1             # en tête de _voulus : les images affichées
        self._a_lister = []           # deux au plus, une par image affichée
        self._lancer(*[self._travailler] * LECTEURS, self._parcourir)

    def demander(self, courante, voisines=(), autre=None):
        """Ordonne les chargements ; rend l'image courante si elle est déjà en mémoire.

        `autre` : seconde image affichée. Aucune des deux n'est évincée."""
        with self._verrou:
            affichees = [courante] if autre in (None, courante) else [courante, autre]
            self._gardees = len(affichees)
            self._voulus = list(dict.fromkeys([*affichees, *voisines]))
            self._faits.clear()
            for chemin, abandon in self._en_cours.items():
                # une lecture longue ne continue que pour une image affichée
                if chemin not in self._voulus or chemin not in affichees and chemin not in self._courtes:
                    abandon.set()
            image = self._cache.get(courante)
            if image is not None:
                self._cache.move_to_end(courante)
            else:
                image = self._apercus.get(courante)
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
        """L'image déjà en mémoire, ou son aperçu, ou None."""
        with self._verrou:
            return self._cache.get(chemin) or self._apercus.get(chemin)

    def occupe(self):
        with self._verrou:
            return bool(self._en_cours) or bool(self._a_lister) or self._suivant() is not None

    def octets(self):
        with self._verrou:
            return sum(i.octets for i in self._cache.values())

    def _interrompre(self):
        for abandon in self._en_cours.values():
            abandon.set()

    def arreter(self):
        super().arreter()
        self._cache.clear()
        self._apercus.clear()

    # sous verrou
    def _reduire(self):
        """Retire les images les moins utiles jusqu'au budget ; les images affichées restent toujours."""
        total = sum(i.octets for i in self._cache.values())
        budget = self.budget if self._a_l_aise() else 0
        autres = [c for c in self._cache if c not in self._voulus]
        for chemin in autres + [c for c in reversed(self._voulus[self._gardees:]) if c in self._cache]:
            if total <= budget:
                break
            total -= self._cache.pop(chemin).octets

    def _a_l_aise(self):
        """Vrai si la mémoire libre permet d'autres images que les affichées."""
        affichees = self._voulus[:self._gardees]
        if any(c not in self._cache and c not in self._faits for c in affichees):
            return memoire.a_l_aise()
        return memoire.a_l_aise(max((self._cache[c].octets for c in affichees if c in self._cache), default=0))

    def _suivant(self):
        for rang, chemin in enumerate(self._voulus):
            if chemin not in self._faits and chemin not in self._en_cours:
                # une voisine attend : une image affichée encore en lecture peut être longue
                if rang >= self._gardees and any(c in self._en_cours and c not in self._courtes
                                                 for c in self._voulus[:self._gardees]):
                    return None
                if rang >= self._gardees and chemin not in self._cache and not self._a_l_aise():
                    return None
                return chemin
        return None

    def _publier(self, chemin, abandon, image):
        with self._verrou:
            if abandon.is_set() or chemin not in self._voulus or self._arret:
                return
            self._apercus[chemin] = image
        self.charge.emit(chemin, image)

    def _liberer(self):
        with self._verrou:
            for chemin in [c for c in self._cache if c not in self._voulus[:self._gardees]]:
                del self._cache[chemin]

    @staticmethod
    def _taille(chemin):
        try:
            return os.stat(chemin).st_size
        except OSError:
            return 0

    def _travailler(self):
        while True:
            with self._verrou:
                while not self._arret and self._suivant() is None:
                    self._verrou.wait()
                if self._arret:
                    return
                chemin = self._suivant()
                abandon = self._en_cours[chemin] = Suivi(self.budget, None, self._liberer)
                abandon.publier = lambda i, c=chemin, a=abandon: self._publier(c, a, i)
                self._courtes.discard(chemin)
                connue = self._cache.get(chemin)
                voisine = chemin not in self._voulus[:self._gardees]
            resultat, saute = None, False
            try:
                longue = self._taille(chemin) >= fichier.LONG
                if not longue:
                    with self._verrou:
                        self._courtes.add(chemin)
                        self._verrou.notify_all()
                # une voisine longue à lire n'est pas préchargée : elle occuperait le réseau
                saute = voisine and longue
                if not saute and (connue is None or self._perimee(connue)):
                    resultat = self._lire(chemin, abandon)
            except Annule:
                pass
            except Exception as e:    # aucune erreur ne doit arrêter le fil
                resultat = e if isinstance(e, Illisible) else Illisible(str(e))
            with self._verrou:
                del self._en_cours[chemin]
                self._apercus.pop(chemin, None)
                utile = chemin in self._voulus and not abandon.is_set()
                utile &= not (saute and chemin in self._voulus[:self._gardees])    # devenue l'image demandée
                if utile:
                    self._faits.add(chemin)
                    if isinstance(resultat, Illisible):
                        self._cache.pop(chemin, None)
                    elif resultat is not None:    # Charge ou Rti
                        self._cache[chemin] = resultat
                        self._reduire()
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
