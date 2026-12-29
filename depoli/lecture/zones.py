"""TIFF plus grand que le budget : ses valeurs restent dans le fichier.

Tuilé ou pyramidal, seules les zones montrées sont en mémoire.
`ImageZones` remplit un tampon de la zone visible, au niveau utile, que le noyau calcule comme une image
entière. `Lecteur` lit les segments manquants. `calculer` parcourt le fichier une fois : zones écrêtées,
histogramme et, s'ils tiennent en mémoire, niveaux réduits en lumière linéaire (ceux du fichier ne le sont pas
forcément). S'ils ne tiennent pas, ce parcours n'a lieu qu'à la demande."""
import math
import os
import threading
import weakref
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import Signal

from depoli import couleur, noyau, systeme, textes
from depoli.lecture import memoire
from depoli.lecture.charge import PLUS_PETIT_NIVEAU, Charge, Source, allege, convertir, niveau_utile
from depoli.lecture.erreurs import verifier
from depoli.lecture.fils import Travailleur
from depoli.orientation import DROIT, couchee, orienter, vers_fichier

MARGE = 256                 # pixels lus autour de la zone visible
ZONE_MAXI = 48_000_000      # au-delà (fichier sans pyramide vu en entier), le niveau de fond sert
SEGMENT_MAXI = 1 << 30      # octets d'un segment décodé d'un bloc, pour une copie par morceaux
FOND_MAXI = 4096            # plus grand côté du niveau gardé en entier
CACHE_MAXI = 1 << 30
BANDE = 512                 # hauteur des bandes du calcul en fond
MARQUES_MAXI = 256 << 20    # octets des zones écrêtées d'un fichier dont les niveaux ne tiennent pas
FILS = max(1, noyau.FILS // 2)


def nombre_de_niveaux(largeur, hauteur):
    """Comme la pyramide d'une image entière : moitiés successives jusqu'à PLUS_PETIT_NIVEAU."""
    n = 0
    while max(largeur, hauteur) > PLUS_PETIT_NIVEAU:
        largeur, hauteur, n = (largeur + 1) // 2, (hauteur + 1) // 2, n + 1
    return n + 1


class HorsMemoire(Charge):
    """Charge sans pixels en mémoire : `valeurs` est vide et ne donne que le type et le nombre de canaux.

    Telle quelle, elle décrit un TIFF qui ne s'affiche pas, pour l'enregistrer en copie."""

    def __init__(self, chemin, plans, **champs):
        self.plans = plans    # {m : Plan de la page réduite 2^m fois}, 0 : pleine définition
        orientation = champs.get('orientation', 1)
        plein = plans[0]
        taille = (plein.hauteur, plein.largeur) if couchee(orientation) else (plein.largeur, plein.hauteur)
        vide = np.empty((0, 0, plein.canaux), plein.dtype)
        super().__init__(chemin, vide, taille=taille, **champs)

    def boite_fichier(self, x0, y0, x1, y1, m=0):
        """Boîte affichée du niveau m dans le repère du fichier."""
        w, h = self.dims_niveau(m)
        a = vers_fichier(self.orientation, x0, y0, w, h)
        b = vers_fichier(self.orientation, x1 - 1, y1 - 1, w, h)
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]) + 1, max(a[1], b[1]) + 1

    def dims_niveau(self, m):
        return self.largeur, self.hauteur

    def en_travers(self, pose=DROIT):
        """Vrai si les rangées écrites avec cette pose sont des colonnes du fichier."""
        return couchee(self.orientation) != (pose[0] == 0)

    def segment_trop_grand(self):
        plan = self.plans[0]
        return plan.sh * plan.sw * plan.canaux * plan.dtype.itemsize > SEGMENT_MAXI

    def besoin(self, cadre=None):
        """Octets à réunir pour lire et orienter l'image, ou son seul cadre (x, y, largeur, hauteur)."""
        plan = self.plans[0]
        largeur, hauteur = cadre[2:] if cadre else (self.largeur, self.hauteur)
        return largeur * hauteur * plan.canaux * plan.dtype.itemsize * (2 if self.orientation != 1 else 1)

    def tient(self, cadre):
        """Vrai si ce cadre se copie d'un bloc, sans la copie par morceaux."""
        return not self.segment_trop_grand() and self.besoin(cadre) <= systeme.memoire_disponible() - memoire.RESERVE

    def empeche_copie(self, pose=DROIT, cadre=None):
        """Cause qui interdit la copie par morceaux de ce fichier, ou ''."""
        plan = self.plans[0]
        if self.segment_trop_grand():
            return textes.BANDES_TROP_GRANDES
        largeur, hauteur = cadre[2:] if cadre else (self.largeur, self.hauteur)
        besoin = largeur * hauteur * plan.canaux * plan.dtype.itemsize * 2
        if self.en_travers(pose) and not plan.tuile and besoin > systeme.memoire_disponible() - memoire.RESERVE:
            return textes.ROTATION_BANDES
        return ''


class ImageZones(HorsMemoire):
    """Image affichée en lisant ses zones."""

    def __init__(self, chemin, plans, budget, annule=None, **champs):
        super().__init__(chemin, plans, **champs)
        orientation = self.orientation
        self.budget = budget
        self.fd = os.open(chemin, os.O_RDONLY)
        weakref.finalize(self, os.close, self.fd)
        self.exacts = self.histogramme = None
        self.indisponible = False
        self.complet = self._besoin_niveaux() <= min(budget, systeme.memoire_disponible())
        self.demandee = False    # parcours demandé, quand les niveaux ne tiennent pas
        self.avancement = 0      # du parcours en cours, en pour cent
        self.lecteur, self.erreur = None, None
        # (zone en cours de lecture, niveau montré approché, zones écrêtées : None exactes, 0 absentes,
        # n : marquées par blocs de n pixels)
        self.etat = (False, False, None)
        self._cache, self._octets_cache = OrderedDict(), 0
        self._verrou = threading.Lock()
        self._zone = None             # (m, boîte, pixels, marques) entièrement lue
        self.attendu = False          # quelque chose à l'écran attend un segment
        # (à l'écran, autour) des trois dernières fenêtres calculées : la même image peut être des deux côtés, et sous
        # la loupe
        self._demandes, self.pointeur = deque(maxlen=3), []
        self.sonde = []    # segments de la zone mesurée par la pipette
        petits = [m for m, p in plans.items() if max(p.largeur, p.hauteur) <= FOND_MAXI]
        self.fond_m = min(petits) if petits else max(plans)
        self._fond_fichier = self._lire_fond(annule)
        self.fond = orienter(self._fond_fichier, orientation)

    def _lire_fond(self, annule):
        plan = self.plans[self.fond_m]
        reduit = max(0, math.ceil(math.log2(max(plan.largeur, plan.hauteur) / FOND_MAXI)))
        if not reduit:
            return plan.lire(self.fd, 0, 0, plan.largeur, plan.hauteur, annule)
        # fichier tuilé sans pyramide : un pixel sur 2^reduit, lu bande par bande
        pas = 1 << reduit
        bandes = []
        for y in range(0, plan.hauteur, pas * BANDE):
            bande = plan.lire(self.fd, 0, y, plan.largeur, min(y + pas * BANDE, plan.hauteur), annule)
            bandes.append(bande[pas // 2 if len(bande) > pas // 2 else 0::pas, pas // 2::pas].copy())
        self.fond_m += reduit
        return np.concatenate(bandes)

    @property
    def reductible(self):
        """Vrai si un niveau plus grossier se prend en mémoire, sans lire le fichier."""
        return self.exacts is not None

    # géométrie
    def dims_niveau(self, m):
        """(largeur, hauteur) affichées du niveau lu à 1/2^m."""
        if m in self.plans:
            w, h = self.plans[m].largeur, self.plans[m].hauteur
        else:
            h, w = self._fond_fichier.shape[:2]
        return (h, w) if couchee(self.orientation) else (w, h)

    @property
    def octets(self):
        n = self.fond.nbytes + self._octets_cache
        for groupe in (self.exacts, self.marques):
            n += sum(a.nbytes for a in groupe or () if a is not None)
        return n

    # segments
    @property
    def visibles(self):
        return [c for vus, _ in self._demandes for c in vus]

    @property
    def voisins(self):
        return [c for _, autour in self._demandes for c in autour]

    def _prendre(self, cle):
        with self._verrou:
            bloc = self._cache.get(cle)
            if bloc is not None:
                self._cache.move_to_end(cle)
            return bloc

    def _garder(self, cle, bloc):
        limite = min(CACHE_MAXI, self.budget // 2, max(systeme.memoire_disponible() // 4, 64 << 20))
        with self._verrou:
            if cle in self._cache:
                return
            self._cache[cle] = bloc
            self._octets_cache += bloc[0].nbytes
            utiles = {*self.visibles, *self.pointeur, *self.sonde, *self.voisins}
            for vieille in [c for c in self._cache if c not in utiles]:
                if self._octets_cache <= limite:
                    break
                self._octets_cache -= self._cache.pop(vieille)[0].nbytes

    def a_lire(self):
        """Segments manquants les plus urgents : sous le pointeur et à l'écran, puis autour."""
        with self._verrou:
            for groupe in (self.pointeur + self.sonde + self.visibles, self.voisins):
                manquants = list(dict.fromkeys(c for c in groupe if c not in self._cache))
                if manquants:
                    return manquants
        return []

    def montrables(self):
        with self._verrou:
            return all(c in self._cache for c in self.pointeur + self.sonde + self.visibles)

    def lire_segment(self, cle):
        m, k = cle
        bloc, plan, x, y = self.plans[m].lire_segment(self.fd, k)
        self._garder(cle, (bloc.copy(), plan, x, y))

    def _reveiller(self):
        if self.lecteur is not None and self.a_lire():
            self.lecteur.demander(self)

    def oublier_demandes(self):
        with self._verrou:
            self._demandes.clear()
            self.pointeur, self.sonde = [], []

    def _assembler(self, m, boite):
        """Zone affichée `boite` du niveau m, et vrai si tous ses segments étaient lus."""
        fx0, fy0, fx1, fy1 = self.boite_fichier(*boite, m)
        plan = self.plans[m]
        dst = np.empty((fy1 - fy0, fx1 - fx0, plan.canaux), plan.dtype)
        complet = True
        for k in plan.segments(fx0, fy0, fx1, fy1):
            bloc = self._prendre((m, k))
            if bloc is None:
                complet = False
                self._remplir(dst, fx0, fy0, plan, k)
            else:
                plan.poser(dst, fx0, fy0, *bloc)
        return orienter(dst, self.orientation), complet

    def _remplir(self, dst, x0, y0, plan, k):
        """Segment pas encore lu : le niveau de fond, agrandi, à sa place."""
        j, i = divmod(k % (plan.colonnes * plan.rangees), plan.colonnes)
        g, t = max(i * plan.sw, x0), max(j * plan.sh, y0)
        d = min((i + 1) * plan.sw, plan.largeur, x0 + dst.shape[1])
        b = min((j + 1) * plan.sh, plan.hauteur, y0 + dst.shape[0])
        if g >= d or t >= b:
            return
        h, w = self._fond_fichier.shape[:2]
        xs = ((np.arange(g, d) + .5) * w / plan.largeur).astype(np.intp)
        ys = ((np.arange(t, b) + .5) * h / plan.hauteur).astype(np.intp)
        dst[t - y0:b - y0, g - x0:d - x0] = self._fond_fichier.take(ys, 0).take(xs, 1)

    # rendu
    def source(self, a, largeur, hauteur, marquer=False, vite=False, lourd=False):
        W, H = self.largeur, self.hauteur
        dernier = nombre_de_niveaux(W, H) - 1
        n = min(niveau_utile(a), dernier)
        k = min(n + allege(a, vite, lourd), dernier)    # le niveau lu : n, ou le suivant en mouvement
        self.approche = False
        if k and self.exacts is not None:
            self.approche = k > n
            self.etat = (False, False, None)
            self._demander([], [])
            return Source(self.exacts[k], couleur.TABLE_NIVEAUX, True, 1 << k, 1 << k,
                          marques=self.marques[k] if marquer else None)
        # en réduction sans niveaux exacts : les marques du parcours, au niveau le plus fin qu'il a gardé
        reduites, bloc, marquage = None, 0, None
        if marquer and n:
            marquage = 0
            if self.marques is not None:
                niveau = next(k for k in range(n, len(self.marques)) if self.marques[k] is not None)
                reduites, bloc = self.marques[niveau], 1 << niveau
                marquage = bloc if niveau > n else None
        m = max(p for p in self.plans if p <= k)
        self.approche = m > max(p for p in self.plans if p <= n)    # sans pyramide dans le fichier : rien à alléger
        boite = self._boite(a, largeur, hauteur, m, 2)
        if m >= self.fond_m or (boite[2] - boite[0]) * (boite[3] - boite[1]) > ZONE_MAXI:
            self.etat = (False, self.fond_m > 0, marquage)
            self._demander([], [])
            return Source(self._affichage(self.fond), self.il, self.premul, 1 << self.fond_m, 1 << self.fond_m,
                          marques=reduites, bloc=bloc)
        zone = self._zone
        if zone and zone[0] == m and zone[1][0] <= boite[0] and zone[1][1] <= boite[1] \
                and zone[1][2] >= boite[2] and zone[1][3] >= boite[3]:
            _, lue, pixels, marques = zone
            self.etat = (False, n > 0, marquage)
        else:
            lue = self._boite(a, largeur, hauteur, m, MARGE)
            plan = self.plans[m]
            visibles = [(m, k) for k in plan.segments(*self.boite_fichier(*boite, m))]
            voisins = [(m, k) for k in plan.segments(*self.boite_fichier(*lue, m))]
            self._demander(visibles, voisins)
            with self._verrou:
                attente = not all(c in self._cache for c in visibles)
                self.attendu |= attente
                if not all(c in self._cache for c in voisins):
                    lue = boite    # autour pas encore lu : n'assembler que ce qui se voit
            valeurs, complet = self._assembler(m, lue)
            pixels, marques = self._affichage(valeurs), None
            self.etat = (attente, n > 0, marquage)
            self._zone = (m, lue, pixels, None) if complet else None
            self._reveiller()
        if marquer and n == 0:
            if marques is None:
                valeurs = pixels if self.profil.exact else self._assembler(m, lue)[0]
                marques = noyau.analyse(valeurs, noyau.FILS)[0]
                if self._zone is not None:
                    self._zone = (m, lue, pixels, marques)
        else:
            marques = reduites
        w, h = self.dims_niveau(m)
        return Source(pixels, self.il, self.premul, 1 << m, 1 << m, lue[0], lue[1], marques, (w, h), bloc)

    def _demander(self, visibles, voisins):
        with self._verrou:
            self._demandes.append((visibles, voisins))

    def _boite(self, a, largeur, hauteur, m, marge):
        """Pixels affichés du niveau m que touche la fenêtre, avec `marge` autour."""
        w, h = self.dims_niveau(m)
        e = 1 << m
        bornes = []
        for p, q, r, maxi in ((a[0], a[1], a[2], w), (a[3], a[4], a[5], h)):
            bas = (r + min(0, p * largeur) + min(0, q * hauteur)) / e
            haut = (r + max(0, p * largeur) + max(0, q * hauteur)) / e
            x0 = min(max(math.floor(bas) - marge, 0), maxi - 1)
            x1 = max(min(math.ceil(haut) + marge, maxi), x0 + 1)
            bornes.append((x0, x1))
        return bornes[0][0], bornes[1][0], bornes[0][1], bornes[1][1]

    def _affichage(self, valeurs):
        return valeurs if self.profil.exact else convertir(valeurs, self.profil)

    # pointeur
    def valeur(self, i, j):
        """Valeurs du pixel affiché (i, j), ou None tant que son segment n'est pas lu."""
        x, y = self.coordonnees_fichier(i, j)
        plan = self.plans[0]
        k = y // plan.sh * plan.colonnes + x // plan.sw
        plans = range(plan.canaux) if plan.separe else (0,)
        cles = [(0, p * plan.colonnes * plan.rangees + k) for p in plans]
        blocs = [self._prendre(c) for c in cles]
        if any(b is None for b in blocs):
            with self._verrou:
                self.pointeur, self.attendu = cles, True
            self._reveiller()
            return None
        if plan.separe:
            return [int(b[y - b_y, x - b_x]) for b, _, b_x, b_y in blocs]
        bloc, _, x0, y0 = blocs[0]
        return [int(v) for v in bloc[y - y0, x - x0]]

    def zone(self, x0, y0, x1, y1):
        """Seuls les segments de la zone sont demandés."""
        plan = self.plans[0]
        cles = [(0, k) for k in plan.segments(*self.boite_fichier(x0, y0, x1, y1))]
        valeurs, complet = self._assembler(0, (x0, y0, x1, y1))
        if complet:
            return valeurs
        with self._verrou:
            self.sonde, self.attendu = cles, True
        self._reveiller()
        return None

    # calcul en fond
    def _besoin_niveaux(self):
        nc, octets = self.valeurs.shape[2], self.valeurs.dtype.itemsize
        h1, w1 = (self.hauteur + 1) // 2, (self.largeur + 1) // 2
        return h1 * w1 * (2 * nc + 1) * 4 // 3 + BANDE * self.largeur * (nc * octets + 1) * 2

    def calculer(self, annule):
        """Zones écrêtées et histogramme en un passage sur le fichier, avec les niveaux réduits exacts s'ils
        tiennent en mémoire. annule : un Event ; il peut porter `avancer(part faite)`."""
        if not self.complet:
            self._parcourir(annule)
        elif self._besoin_niveaux() > min(self.budget, systeme.memoire_disponible()):
            self.indisponible = True
        else:
            self._reduire(annule)

    def _blocs(self, largeur, hauteur, annule):
        """(x, y, valeurs affichées) du fichier, bloc par bloc de la taille donnée."""
        W, H, fait = self.largeur, self.hauteur, 0
        for y in range(0, H, hauteur):
            for x in range(0, W, largeur):
                verifier(annule)
                droite, bas = min(x + largeur, W), min(y + hauteur, H)
                boite = self.boite_fichier(x, y, droite, bas)
                yield x, y, orienter(self.plans[0].lire(self.fd, *boite, annule, FILS), self.orientation)
                fait += (droite - x) * (bas - y)
                if avancer := getattr(annule, 'avancer', None):
                    avancer(fait / (W * H))

    def _reduire(self, annule):
        W, H, nc = self.largeur, self.hauteur, self.valeurs.shape[2]
        total = nombre_de_niveaux(W, H)
        un = np.empty(((H + 1) // 2, (W + 1) // 2, nc), np.uint16)
        marques = np.empty(un.shape[:2], np.uint8)
        histogramme = 0
        for _, y, valeurs in self._blocs(W, BANDE, annule):
            d = slice(y // 2, (y + len(valeurs) + 1) // 2)
            un[d] = noyau.moitie(self._affichage(valeurs), self.il, self.premul)
            m, h = noyau.analyse(valeurs, FILS)
            marques[d] = noyau.reduire(m, FILS)
            histogramme = histogramme + h
        niveaux, reduits = [None, un], [None, marques]
        while len(niveaux) < total:
            verifier(annule)
            niveaux.append(noyau.moitie(niveaux[-1], couleur.TABLE_NIVEAUX, True))
            reduits.append(noyau.reduire(reduits[-1], FILS))
        self.histogramme, self.exacts, self.marques = histogramme, niveaux, reduits

    def _parcourir(self, annule):
        """Histogramme de toutes les valeurs ; marques réduites 2^k fois (maximum) pour tenir en mémoire."""
        W, H, nc = self.largeur, self.hauteur, self.valeurs.shape[2]
        total, k = nombre_de_niveaux(W, H), 1
        maxi = min(MARQUES_MAXI, self.budget // 8)
        while k < total - 1 and -(-W >> k) * -(-H >> k) > maxi:
            k += 1
        # blocs alignés sur 2^k : réduits un par un, ils donnent les mêmes marques que l'image entière
        pas = max(1, BANDE >> k) << k
        if self.plans[0].tuile:
            largeur, hauteur = 8 * pas, pas
        else:    # en bandes : un bloc suit les lignes du fichier, pour ne pas relire chaque bande
            largeur, hauteur = (pas, H) if couchee(self.orientation) else (W, pas)
        retenu = -(-W >> k) * -(-H >> k) * 4 // 3
        passager = min(largeur, W) * min(hauteur, H) * (nc * self.valeurs.dtype.itemsize * 2 + 2)
        if retenu + passager > systeme.memoire_disponible() - memoire.RESERVE:
            self.indisponible = True
            return
        marques = np.empty((-(-H >> k), -(-W >> k)), np.uint8)
        histogramme = 0
        for x, y, valeurs in self._blocs(largeur, hauteur, annule):
            m, h = noyau.analyse(valeurs, FILS)
            for _ in range(k):
                m = noyau.reduire(m, FILS)
            marques[y >> k:(y >> k) + m.shape[0], x >> k:(x >> k) + m.shape[1]] = m
            histogramme = histogramme + h
        niveaux = [None] * k + [marques]
        while len(niveaux) < total:
            niveaux.append(noyau.reduire(niveaux[-1], FILS))
        self.histogramme, self.marques = histogramme, niveaux


class Lecteur(Travailleur):
    """Lit les segments demandés par les images montrées, hors du fil de l'interface."""

    arrive = Signal(object)    # image dont la zone voulue est lue, ou qui a échoué

    def __init__(self):
        super().__init__()
        self._images, self._travail = [], False
        self._lancer(self._travailler)

    def demander(self, image):
        with self._verrou:
            if image not in self._images:
                self._images.append(image)
            self._verrou.notify_all()

    def garder(self, images):
        """Abandonne les demandes des images qui ne sont plus montrées."""
        with self._verrou:
            for i in self._images:
                if i not in images:
                    i.oublier_demandes()
            self._images = [i for i in self._images if i in images]

    def occupe(self):
        with self._verrou:
            return self._travail or any(i.a_lire() for i in self._images)

    def _travailler(self):
        with ThreadPoolExecutor(noyau.FILS) as ouvriers:
            while True:
                with self._verrou:
                    self._travail = False
                    image, cles = None, []
                    while not self._arret:
                        for i in self._images:
                            cles = i.a_lire()
                            if cles:
                                image = i
                                break
                        if image is not None:
                            break
                        self._verrou.wait()
                    if self._arret:
                        return
                    self._travail = True
                try:
                    list(ouvriers.map(image.lire_segment, cles[:2 * noyau.FILS]))
                except Exception as e:    # aucune erreur ne doit arrêter le fil
                    image.erreur = f'{type(e).__name__} : {e}'[:200]
                    with self._verrou:
                        self._images = [i for i in self._images if i is not image]
                if not self._arret and (image.erreur or image.attendu and image.montrables()):
                    image.attendu = False
                    self.arrive.emit(image)
                image = None    # ne pas retenir une image quittée
