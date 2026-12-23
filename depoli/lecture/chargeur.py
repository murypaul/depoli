"""Chargements hors du fil de l'interface : priorités, abandon, préchargement, budgets en octets.

Deux réserves. Les images complètes (`_cache`) : les affichées et leurs voisines. La réserve du dossier
(`_allegees`) : les autres images, allégées au niveau que lit l'image entière à l'écran (la complète quand ce
niveau est le premier). Elle se remplit dans l'ordre demandé et garde les plus proches de l'image affichée : une
image n'est lue pour elle que si elle tient avec toutes celles qui la précèdent, donc jamais en boucle.

Un long fichier non affiché n'est jamais lu en entier : la réserve n'en prend qu'un aperçu, à son rang s'il vient
de la pyramide du fichier, après tout le reste s'il faut échantillonner ses lignes."""
import os
import threading
import time
from collections import OrderedDict

from PySide6.QtCore import Signal

from depoli.lecture import dossier, fichier, memoire
from depoli.lecture.charge import Charge, ajuster, alleger
from depoli.lecture.erreurs import Annule, Illisible
from depoli.lecture.fils import Travailleur

LECTEURS = 2    # fils de lecture : l'image affichée et une voisine
DELAI = .15     # s sans changement d'image avant de compléter une image allégée affichée et ses voisines
MARGE_MEMOIRE = 64 << 20    # octets libres en plus du seuil pour remplir la réserve : pas de va-et-vient


class Suivi(threading.Event):
    """L'abandon d'un chargement, et ce que la lecture peut demander à celui qui l'attend."""

    def __init__(self, budget, publier, liberer):
        super().__init__()
        self.budget, self.publier, self.liberer = budget, publier, liberer


class Chargeur(Travailleur):
    charge = Signal(str, object)    # chemin, Charge ou Illisible
    liste = Signal(str, list)       # chemin demandé, images de son dossier
    gardes = Signal(list)           # ce qu'un remplacement interrompu a laissé dans ce dossier

    def __init__(self, budget=None, lire=fichier.charger, reserve=None):
        super().__init__()
        self.budget = budget or memoire.budget_defaut()
        self.reserve = memoire.reserve_allegees() if reserve is None else reserve
        self._lire = lire
        self._decrire, self._apercevoir = fichier.decrire, fichier.apercevoir
        self._cache = OrderedDict()     # chemin -> Charge complète
        self._allegees = {}             # chemin -> Charge allégée, ou complète si c'est le même contenu
        self._voulus = []               # à garder complètes : courante d'abord
        self._suite = []                # à précharger ensuite, les plus utiles d'abord
        self._rang = {}                 # chemin -> place dans _voulus + _suite
        self._en_cours = {}             # chemin -> Suivi (abandon)
        self._apercus = {}              # chemin -> aperçu d'une image encore en lecture
        self._courtes = set()           # images affichées en lecture dont la voisine peut suivre
        self._faits = set()             # traités depuis la dernière demande
        self._ratees = set()            # hors préchargement : illisibles, trop grandes, ou d'un autre genre
        self._longs = set()             # fichiers longs à lire connus
        self._sortes = {}               # long fichier -> sorte d'aperçu, lue une fois dans son en-tête
        self._apercevant = set()        # lectures en cours qui ne prennent qu'un aperçu pour la réserve
        self._relus = set()             # fichiers remplacés : l'image montrée reste jusqu'à la complète
        self._gardees = 1             # en tête de _voulus : les images affichées
        self._cible = None            # Cible de l'écran ; None : pas de réserve
        self._tailles = {}            # chemin -> octets de son image allégée
        self._grossiers = set()       # dossiers qui ne tiennent pas au niveau utile
        self._serre = False           # mémoire faible : pas de préchargement avant la demande suivante
        self._change = 0.0            # heure du dernier changement d'image affichée
        self._a_lister = []           # deux au plus, une par image affichée
        self._lancer(*[self._travailler] * LECTEURS, self._parcourir)

    def demander(self, courante, voisines=(), autre=None, suite=()):
        """Ordonne les chargements ; rend ce qui est déjà en mémoire de l'image courante, ou None.

        `autre` : seconde image affichée. Aucune des deux n'est évincée. `suite` : le reste du dossier, à
        précharger dans cet ordre."""
        with self._verrou:
            affichees = [courante] if autre in (None, courante) else [courante, autre]
            if affichees != self._voulus[:self._gardees]:
                self._change = time.monotonic()
            self._gardees = len(affichees)
            self._voulus = list(dict.fromkeys([*affichees, *voisines]))
            self._suite = [c for c in dict.fromkeys(suite) if c not in self._voulus]
            self._rang = {c: k for k, c in enumerate([*self._voulus, *self._suite])}
            self._faits.clear()
            self._serre = False
            for chemin in self._voulus:    # même contenu : la voilà complète, sans relecture
                if chemin in self._allegees and not self._allegees[chemin].apercu:
                    self._cache[chemin] = self._allegees.pop(chemin)
            presente = courante in self._cache or courante in self._allegees
            for chemin, abandon in self._en_cours.items():
                if chemin in affichees:
                    if chemin in self._apercevant:    # demandée : lue pour de bon, sans attendre l'aperçu
                        abandon.set()
                    continue
                # une voisine longue n'est plus lue ; le préchargement continue s'il ne retarde pas l'affichée
                courte = chemin in self._courtes or chemin in self._apercevant
                garde = courte and (chemin in self._voulus or presente and chemin in self._rang)
                if not garde:
                    abandon.set()
            if courante in self._cache:
                self._cache.move_to_end(courante)
            image = self._cache.get(courante) or self._allegees.get(courante) or self._apercus.get(courante)
            self._reduire()
            self._verrou.notify_all()
            return image

    def oublier(self, chemin):
        """Le fichier a été remplacé : rien de ce qui en a été lu ou déduit ne sert plus."""
        with self._verrou:
            for table in (self._cache, self._allegees, self._apercus, self._sortes, self._tailles):
                table.pop(chemin, None)
            for ensemble in (self._longs, self._courtes, self._faits, self._ratees):
                ensemble.discard(chemin)
            if chemin in self._en_cours:
                self._en_cours[chemin].set()
            self._relus.add(chemin)
            self._verrou.notify_all()

    def presse(self):
        """Vrai tant qu'une image affichée ou une voisine est en cours de lecture, ou une affichée attendue."""
        with self._verrou:
            return (any(c in self._voulus and c not in self._apercevant for c in self._en_cours)
                    or any(c not in self._faits and c not in self._cache for c in self._voulus[:self._gardees]))

    def viser(self, cible):
        """Cible de l'écran, qui fixe le niveau des images allégées."""
        with self._verrou:
            if cible != self._cible:
                self._cible = cible
                self._tailles.clear()
                self._grossiers.clear()
                self._ratees.clear()
                self._verrou.notify_all()

    def lister(self, chemin):
        with self._verrou:
            autres = [c for c in self._a_lister if c != chemin]
            self._a_lister = autres[-1:] + [chemin]
            self._verrou.notify_all()

    def en_memoire(self, chemin):
        """Vrai si l'image complète est gardée."""
        with self._verrou:
            return chemin in self._cache

    def prechargee(self, chemin):
        """L'image de la réserve du dossier, ou None."""
        with self._verrou:
            return self._allegees.get(chemin)

    def image(self, chemin):
        """L'image déjà en mémoire, complète, allégée ou en aperçu, ou None."""
        with self._verrou:
            return self._cache.get(chemin) or self._allegees.get(chemin) or self._apercus.get(chemin)

    def occupe(self):
        with self._verrou:
            return bool(self._en_cours) or bool(self._a_lister) or self._suivant() != (None, None)

    def octets(self):
        with self._verrou:
            return sum(i.octets for i in self._cache.values())

    def octets_reserve(self):
        with self._verrou:
            return sum(i.octets for i in self._allegees.values())

    def _interrompre(self):
        for abandon in self._en_cours.values():
            abandon.set()

    def arreter(self):
        super().arreter()
        self._cache.clear()
        self._allegees.clear()
        self._apercus.clear()

    # sous verrou
    def _reduire(self):
        """Ne garde complètes que les images voulues, dans le budget ; les affichées restent toujours. Les autres
        passent allégées dans la réserve, rendue quand la mémoire manque."""
        aise = self._a_l_aise()
        if not aise:
            self._allegees.clear()
        for chemin in [c for c in self._cache if c not in self._voulus]:
            image = self._cache.pop(chemin)
            if aise:
                self._ranger(chemin, image)
        total = sum(i.octets for i in self._cache.values())
        budget = self.budget if aise else 0
        for chemin in [c for c in reversed(self._voulus[self._gardees:]) if c in self._cache]:
            if total <= budget:
                break
            image = self._cache.pop(chemin)
            total -= image.octets
            if aise:
                self._ranger(chemin, image)

    def _taille_entiere(self, chemin):
        """Octets de l'image complète, ou None s'ils ne sont pas connus."""
        if chemin in self._cache:
            return self._cache[chemin].octets
        i = self._allegees.get(chemin)
        if i is None or not i.niveaux and i.apercu:
            return None
        return memoire.besoin(i.largeur, i.hauteur, i.valeurs.shape[2], (i.bits + 7) // 8)

    def _a_l_aise(self, marge=0):
        """Vrai si la mémoire libre permet d'autres images que les affichées."""
        affichees = self._voulus[:self._gardees]
        tailles = [self._taille_entiere(c) for c in affichees]
        if any(t is None and c not in self._faits for c, t in zip(affichees, tailles, strict=True)):
            if not self._allegees:
                return memoire.a_l_aise()
            # le dossier dit à quoi s'attendre
            tailles += [self._taille_entiere(c) for c in self._allegees if c not in self._longs]
        return memoire.a_l_aise(max((t for t in tailles if t is not None), default=0) + marge)

    # réserve du dossier, sous verrou
    def _niveau(self, chemin, image):
        """Niveau auquel alléger cette image."""
        n = self._cible.niveau(image.largeur, image.hauteur)
        return n + (os.path.dirname(chemin) in self._grossiers)

    def _allegeable(self, image):
        # ni RTI, ni image lue par zones, ni aperçu d'un fichier long
        return self._cible is not None and type(image) is Charge and bool(image.niveaux)

    def _convient(self, chemin):
        """Vrai si la réserve a cette image, assez fine pour l'écran."""
        image = self._allegees.get(chemin)
        # d'un long fichier, ce qu'on a suffit : on ne le relit pas pour plus fin
        return image is not None and (chemin in self._longs or image.base <= self._niveau(chemin, image))

    def _noter(self, chemin, image):
        """Retient ce que pèse l'image allégée, et passe au niveau plus grossier si le dossier ne tient pas (E15.5).
        Le choix ne se défait pas tant que la cible reste : pas de va-et-vient."""
        dossier_ = os.path.dirname(chemin)
        self._tailles[chemin] = alleger(image, self._niveau(chemin, image)).octets
        if dossier_ in self._grossiers or chemin in self._longs:    # le poids moyen est celui des autres
            return
        pesees = self._pesees(dossier_)
        total = sum(c not in self._ratees and c not in self._longs for c in self._rang)
        attendu = sum(pesees) / len(pesees) * total if len(pesees) >= min(3, total) else sum(pesees)
        if attendu <= self.reserve:
            return
        self._grossiers.add(dossier_)
        for c in [c for c in self._tailles if os.path.dirname(c) == dossier_ and c not in self._longs]:
            del self._tailles[c]
        for c, i in list(self._allegees.items()):
            if os.path.dirname(c) == dossier_:
                if c not in self._voulus[:self._gardees]:
                    self._allegees[c] = alleger(i, self._niveau(c, i))
                self._tailles[c] = self._allegees[c].octets

    def _pesees(self, dossier_):
        return [t for c, t in self._tailles.items() if os.path.dirname(c) == dossier_ and c not in self._longs]

    def _quart(self):
        return self.reserve // 4    # ce qu'un long fichier peut prendre à lui seul (E16.4)

    def _ranger(self, chemin, image):
        """Met l'image dans la réserve, allégée ; en retire les plus éloignées de l'affichée au-delà du plafond."""
        if not self._allegeable(image):
            return
        self._noter(chemin, image)
        n = self._niveau(chemin, image)
        allegee = alleger(image, n)
        if chemin in self._longs:
            while allegee.octets > self._quart() and n < image.base + len(image.niveaux) - 1:
                n += 1
                allegee = alleger(image, n)
            if allegee.octets > self._quart():
                return
        self._allegees[chemin] = allegee
        self._borner()

    def _echantillonnee(self, chemin):
        """Vrai si la réserve n'a, ou n'aura, de cette image que des lignes échantillonnées."""
        image = self._allegees.get(chemin)
        return self._sortes.get(chemin) == 'echantillon' and not (image is not None and image.niveaux)

    def _borner(self):
        """Retire de la réserve, au-delà du plafond, les échantillons puis les plus éloignées de l'affichée."""
        total = sum(i.octets for i in self._allegees.values())
        loin = sorted(self._allegees, reverse=True,
                      key=lambda c: (self._echantillonnee(c), self._rang.get(c, len(self._rang))))
        for c in loin:
            if total <= self.reserve:
                break
            if c not in self._voulus[:self._gardees]:
                total -= self._allegees.pop(c).octets

    def _a_precharger(self):
        """Prochaine image à lire pour la réserve, ou None."""
        if self._cible is None or self._serre or not self._suite:
            return None
        if not self._a_l_aise():
            self._serre = True
            self._allegees.clear()
            return None
        if not self._a_l_aise(MARGE_MEMOIRE):
            return None
        longues = [c for c in self._voulus[self._gardees:] if c in self._longs]
        candidats = longues + self._suite
        pris = sum(i.octets for c, i in self._allegees.items() if c in self._voulus and c not in longues)
        for echantillons in (False, True):    # les échantillons, après tout le reste du dossier
            for chemin in candidats:
                if chemin in self._cache or chemin in self._ratees or not _prechargeable(chemin):
                    continue
                if self._echantillonnee(chemin) != echantillons:
                    continue
                if self._convient(chemin):
                    pris += self._allegees[chemin].octets
                    continue
                taille = self._tailles.get(chemin)
                if taille is None:
                    pesees = [] if chemin in self._longs else self._pesees(os.path.dirname(chemin))
                    taille = sum(pesees) // len(pesees) if pesees else 0
                if chemin in self._en_cours:
                    pris += taille
                    continue
                # les plus proches d'abord : la première qui ne tient pas arrête le préchargement
                return chemin if pris + taille <= self.reserve else None
        return None

    def _suivant(self):
        """(chemin à lire ou None, secondes avant qu'une lecture retardée soit due ou None)."""
        affichees = self._voulus[:self._gardees]
        reste = self._change + DELAI - time.monotonic()
        retard = None
        attendues = [c for c in affichees if c not in self._faits and c not in self._cache]
        # une image allégée affichée attend : un seul fil travaille, l'autre reste libre pour elle
        differe = reste > 0 and any(c in self._allegees for c in attendues)
        for rang, chemin in enumerate(self._voulus):
            if chemin in self._faits or chemin in self._en_cours:
                continue
            if rang >= self._gardees and chemin in self._longs and chemin not in self._cache:
                continue    # la réserve n'en prendra qu'un aperçu
            allegee = self._allegees.get(chemin)
            if allegee is not None and reste > 0:
                retard = reste
                continue
            if rang >= self._gardees:
                if allegee is not None and not allegee.apercu:
                    continue    # complète, mais hors du budget des images voulues
                # une voisine attend : une image affichée encore en lecture peut être longue
                if any(c in self._en_cours and c not in self._courtes for c in affichees):
                    break
                if chemin not in self._cache and not self._a_l_aise():
                    break
                if differe and self._en_cours:
                    break
            return chemin, retard
        if differe:
            if self._en_cours:
                return None, retard
        elif attendues:    # l'image demandée passe avant tout le préchargement
            return None, retard
        # une voisine en lecture a tout le débit : lue à deux, elle arriverait deux fois plus tard
        if any(c in self._voulus and c not in self._apercevant for c in self._en_cours):
            return None, retard
        return self._a_precharger(), retard

    def _publier(self, chemin, abandon, image):
        with self._verrou:
            if (abandon.is_set() or chemin not in self._voulus or chemin in self._allegees or self._arret
                    or chemin in self._relus):
                return
            self._apercus[chemin] = image
        self.charge.emit(chemin, image)

    def _liberer(self, pour):
        """La mémoire manque pour `pour` : une image affichée passe avant tout ce qui est gardé."""
        with self._verrou:
            affichees = self._voulus[:self._gardees]
            if pour not in affichees:
                return
            for chemin in [c for c in self._cache if c not in affichees]:
                del self._cache[chemin]
            self._allegees.clear()
            self._serre = True

    @staticmethod
    def _taille(chemin):
        try:
            return os.stat(chemin).st_size
        except OSError:
            return 0

    def _travailler(self):
        while True:
            with self._verrou:
                while True:
                    if self._arret:
                        return
                    chemin, retard = self._suivant()
                    if chemin is not None:
                        break
                    self._verrou.wait(retard)
                abandon = self._en_cours[chemin] = Suivi(self.budget, None, lambda c=chemin: self._liberer(c))
                abandon.publier = lambda i, c=chemin, a=abandon: self._publier(c, a, i)
                self._courtes.discard(chemin)
                connue = self._cache.get(chemin)
                voisine = chemin not in self._voulus[:self._gardees]
                if not voisine and connue is None:    # le préchargement ne partage pas la lecture demandée
                    for c, a in self._en_cours.items():
                        if c not in self._voulus:
                            a.set()
            resultat, saute = None, False
            try:
                longue = self._taille(chemin) >= fichier.LONG
                with self._verrou:
                    if longue:
                        self._longs.add(chemin)
                    else:
                        self._courtes.add(chemin)
                        self._verrou.notify_all()
                # un long fichier non affiché n'est jamais lu en entier (E16.5)
                saute = voisine and longue
                if saute and connue is None:
                    self._prendre_apercu(chemin, abandon)
                    continue
                if not saute and (connue is None or self._perimee(connue)):
                    resultat = self._lire(chemin, abandon)
            except Annule:
                pass
            except Exception as e:    # aucune erreur ne doit arrêter le fil
                resultat = e if isinstance(e, Illisible) else Illisible(str(e))
            with self._verrou:
                del self._en_cours[chemin]
                self._apercus.pop(chemin, None)
                voulue = chemin in self._voulus
                utile = chemin in self._rang and not abandon.is_set()
                utile &= not (saute and chemin in self._voulus[:self._gardees])    # devenue l'image demandée
                if utile and voulue:
                    self._faits.add(chemin)
                    self._relus.discard(chemin)
                    if isinstance(resultat, Illisible):
                        self._cache.pop(chemin, None)
                        self._allegees.pop(chemin, None)
                    elif resultat is not None:    # Charge ou Rti
                        self._cache[chemin] = resultat
                        self._allegees.pop(chemin, None)
                        if self._allegeable(resultat):
                            self._noter(chemin, resultat)
                        self._reduire()
                elif utile:    # préchargement : un échec se tait, il sera dit quand l'image sera affichée
                    if self._allegeable(resultat):
                        self._ranger(chemin, resultat)
                    else:
                        self._ratees.add(chemin)
                        self._allegees.pop(chemin, None)
                self._verrou.notify_all()
            if utile and voulue and resultat is not None and not self._arret:
                self.charge.emit(chemin, resultat)

    def _prendre_apercu(self, chemin, abandon):
        """Lit, pour la réserve seulement, l'aperçu d'un long fichier ; puis clôt la lecture en cours."""
        with self._verrou:
            connue, cible, quart = self._sortes.get(chemin), self._cible, self._quart()
            self._apercevant.add(chemin)
        sorte, image, differe = connue, None, False
        try:
            if cible is not None and _prechargeable(chemin):
                entete, sorte = self._decrire(chemin)
                # un échantillon attend que le reste du dossier soit pris : ici, seul son en-tête a été lu
                differe = sorte == 'echantillon' and connue is None
                if sorte is not None and not differe:
                    image = self._apercevoir(entete, abandon)
                    if image is not None:
                        image = ajuster(image, cible.niveau(image.largeur, image.hauteur), quart)
        except Exception:    # un échec se tait : il sera dit quand l'image sera affichée
            image = None
        with self._verrou:
            del self._en_cours[chemin]
            self._apercevant.discard(chemin)
            if not abandon.is_set() and not self._arret:
                self._sortes[chemin] = sorte
                if image is None and not differe:
                    self._ratees.add(chemin)
                elif image is not None and chemin in self._rang and chemin not in self._cache:
                    self._tailles[chemin] = image.octets
                    self._allegees[chemin] = image
                    self._borner()
            self._verrou.notify_all()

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
            gardes = []
            images = dossier.lister(chemin, gardes)
            with self._verrou:
                encore = chemin in self._a_lister
                if encore:
                    self._a_lister.remove(chemin)
            if encore and not self._arret:
                self.liste.emit(chemin, images)
                if gardes:
                    self.gardes.emit(gardes)
                longs = {c for c in images if _prechargeable(c) and self._taille(c) >= fichier.LONG}
                with self._verrou:    # le poids moyen du dossier les laisse de côté
                    self._longs |= longs


def _prechargeable(chemin):
    return not chemin.lower().endswith(dossier.EXTENSIONS_RTI) and os.path.basename(chemin).lower() != dossier.INFO
