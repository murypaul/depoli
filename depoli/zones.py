"""TIFF pyramidal ou tuilé plus grand que le budget : seules les zones montrées sont en mémoire.

`ImageZones` remplit un tampon de la zone visible, au niveau utile, que le noyau calcule comme une image
entière. `Lecteur` lit les segments manquants. `calculer` parcourt le fichier une fois : niveaux réduits en
lumière linéaire (les niveaux du fichier ne le sont pas forcément), zones écrêtées, histogramme."""
import math
import os
import threading
import weakref
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QObject, Signal

from depoli import couleur, lecture, noyau, segments

MARGE = 256                 # pixels lus autour de la zone visible
ZONE_MAXI = 48_000_000      # au-delà (fichier sans pyramide vu en entier), le niveau de fond sert
FOND_MAXI = 4096            # plus grand côté du niveau gardé en entier
CACHE_MAXI = 1 << 30
BANDE = 512                 # hauteur des bandes du calcul en fond
FILS = max(1, noyau.FILS // 2)


def nombre_de_niveaux(largeur, hauteur):
    """Comme lecture._pyramide : moitiés successives jusqu'à PLUS_PETIT_NIVEAU."""
    n = 0
    while max(largeur, hauteur) > lecture.PLUS_PETIT_NIVEAU:
        largeur, hauteur, n = (largeur + 1) // 2, (hauteur + 1) // 2, n + 1
    return n + 1


class ImageZones(lecture.Charge):
    """Charge sans pixels en mémoire : `valeurs` est vide et ne donne que le type et le nombre de canaux."""

    def __init__(self, chemin, plans, budget, annule=None, **champs):
        self.plans = plans    # {m : Plan de la page réduite 2^m fois}, 0 : pleine définition
        orientation = champs.get('orientation', 1)
        plein = plans[0]
        taille = (plein.largeur, plein.hauteur) if orientation < 5 else (plein.hauteur, plein.largeur)
        vide = np.empty((0, 0, plein.canaux), plein.dtype)
        super().__init__(chemin, vide, taille=taille, **champs)
        self.budget = budget
        self.fd = os.open(chemin, os.O_RDONLY)
        weakref.finalize(self, os.close, self.fd)
        self.exacts = self.histogramme = None
        self.indisponible = False
        self.lecteur, self.erreur = None, None
        self.etat = (False, False)    # (zone en cours de lecture, niveau montré approché)
        self._cache, self._octets_cache = OrderedDict(), 0
        self._verrou = threading.Lock()
        self._zone = None             # (m, boîte, pixels, marques) entièrement lue
        self.attendu = False          # quelque chose à l'écran attend un segment
        # (à l'écran, autour) des deux dernières fenêtres calculées : la même image peut être des deux côtés
        self._demandes, self.pointeur = deque(maxlen=2), []
        petits = [m for m, p in plans.items() if max(p.largeur, p.hauteur) <= FOND_MAXI]
        self.fond_m = min(petits) if petits else max(plans)
        self._fond_fichier = self._lire_fond(annule)
        self.fond = lecture.orienter(self._fond_fichier, orientation)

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

    # géométrie
    def dims_niveau(self, m):
        """(largeur, hauteur) affichées du niveau lu à 1/2^m."""
        if m in self.plans:
            w, h = self.plans[m].largeur, self.plans[m].hauteur
        else:
            h, w = self._fond_fichier.shape[:2]
        return (w, h) if self.orientation < 5 else (h, w)

    def _boite_fichier(self, m, x0, y0, x1, y1):
        w, h = self.dims_niveau(m)
        a = lecture.vers_fichier(self.orientation, x0, y0, w, h)
        b = lecture.vers_fichier(self.orientation, x1 - 1, y1 - 1, w, h)
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]) + 1, max(a[1], b[1]) + 1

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
        limite = min(CACHE_MAXI, self.budget // 2)
        with self._verrou:
            if cle in self._cache:
                return
            self._cache[cle] = bloc
            self._octets_cache += bloc[0].nbytes
            utiles = {*self.visibles, *self.pointeur, *self.voisins}
            for vieille in [c for c in self._cache if c not in utiles]:
                if self._octets_cache <= limite:
                    break
                self._octets_cache -= self._cache.pop(vieille)[0].nbytes

    def a_lire(self):
        """Segments manquants les plus urgents : sous le pointeur et à l'écran, puis autour."""
        with self._verrou:
            for groupe in (self.pointeur + self.visibles, self.voisins):
                manquants = list(dict.fromkeys(c for c in groupe if c not in self._cache))
                if manquants:
                    return manquants
        return []

    def montrables(self):
        with self._verrou:
            return all(c in self._cache for c in self.pointeur + self.visibles)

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
            self.pointeur = []

    def _assembler(self, m, boite):
        """Zone affichée `boite` du niveau m, et vrai si tous ses segments étaient lus."""
        fx0, fy0, fx1, fy1 = self._boite_fichier(m, *boite)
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
        return lecture.orienter(dst, self.orientation), complet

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
    def source(self, a, largeur, hauteur, marquer=False):
        W, H = self.largeur, self.hauteur
        n = min(lecture.niveau_utile(a), nombre_de_niveaux(W, H) - 1)
        if n and self.exacts is not None:
            self.etat = (False, False)
            self._demander([], [])
            return lecture.Source(self.exacts[n], couleur.TABLE_NIVEAUX, True, 1 << n, 1 << n,
                                  marques=self.marques[n] if marquer else None)
        m = max(k for k in self.plans if k <= n)
        boite = self._boite(a, largeur, hauteur, m, 2)
        if m >= self.fond_m or (boite[2] - boite[0]) * (boite[3] - boite[1]) > ZONE_MAXI:
            self.etat = (False, self.fond_m > 0)
            self._demander([], [])
            return lecture.Source(self._affichage(self.fond), self.il, self.premul,
                                  1 << self.fond_m, 1 << self.fond_m)
        zone = self._zone
        if zone and zone[0] == m and zone[1][0] <= boite[0] and zone[1][1] <= boite[1] \
                and zone[1][2] >= boite[2] and zone[1][3] >= boite[3]:
            _, lue, pixels, marques = zone
            self.etat = (False, n > 0)
        else:
            lue = self._boite(a, largeur, hauteur, m, MARGE)
            plan = self.plans[m]
            visibles = [(m, k) for k in plan.segments(*self._boite_fichier(m, *boite))]
            voisins = [(m, k) for k in plan.segments(*self._boite_fichier(m, *lue))]
            self._demander(visibles, voisins)
            with self._verrou:
                attente = not all(c in self._cache for c in visibles)
                self.attendu |= attente
                if not all(c in self._cache for c in voisins):
                    lue = boite    # autour pas encore lu : n'assembler que ce qui se voit
            valeurs, complet = self._assembler(m, lue)
            pixels, marques = self._affichage(valeurs), None
            self.etat = (attente, n > 0)
            self._zone = (m, lue, pixels, None) if complet else None
            self._reveiller()
        if marquer and n == 0:
            if marques is None:
                valeurs = pixels if self.profil.exact else self._assembler(m, lue)[0]
                marques = noyau.analyse(valeurs, noyau.FILS)[0]
                if self._zone is not None:
                    self._zone = (m, lue, pixels, marques)
        else:
            marques = None
        w, h = self.dims_niveau(m)
        return lecture.Source(pixels, self.il, self.premul, 1 << m, 1 << m, lue[0], lue[1], marques, (w, h))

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
        return valeurs if self.profil.exact else lecture.convertir(valeurs, self.profil)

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

    # calcul en fond
    def calculer(self, annule):
        """Niveaux réduits exacts, zones écrêtées et histogramme, en un passage sur le fichier."""
        W, H, nc = self.largeur, self.hauteur, self.valeurs.shape[2]
        total = nombre_de_niveaux(W, H)
        h1, w1 = (H + 1) // 2, (W + 1) // 2
        besoin = h1 * w1 * (2 * nc + 1) * 4 // 3 + BANDE * W * (nc * self.valeurs.dtype.itemsize + 1) * 2
        if besoin > min(self.budget, lecture.memoire_disponible()):
            self.indisponible = True
            return
        un = np.empty((h1, w1, nc), np.uint16)
        marques = np.empty((h1, w1), np.uint8)
        histogramme = 0
        for y in range(0, H, BANDE):
            fin = min(y + BANDE, H)
            boite = self._boite_fichier(0, 0, y, W, fin)
            valeurs = lecture.orienter(self.plans[0].lire(self.fd, *boite, annule, FILS), self.orientation)
            d = slice(y // 2, (fin + 1) // 2)
            un[d] = noyau.moitie(self._affichage(valeurs), self.il, self.premul)
            m, h = noyau.analyse(valeurs, FILS)
            marques[d] = noyau.reduire(m, FILS)
            histogramme = histogramme + h
        niveaux, reduits = [None, un], [None, marques]
        while len(niveaux) < total:
            segments.verifier(annule)
            niveaux.append(noyau.moitie(niveaux[-1], couleur.TABLE_NIVEAUX, True))
            reduits.append(noyau.reduire(reduits[-1], FILS))
        self.histogramme, self.exacts, self.marques = histogramme, niveaux, reduits


class Lecteur(QObject):
    """Lit les segments demandés par les images montrées, hors du fil de l'interface."""

    arrive = Signal(object)    # image dont la zone voulue est lue, ou qui a échoué

    def __init__(self):
        super().__init__()
        self._verrou = threading.Condition()
        self._images, self._travail, self._arret = [], False, False
        self._fil = threading.Thread(target=self._travailler, daemon=True)
        self._fil.start()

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

    def arreter(self):
        with self._verrou:
            self._arret = True
            self._verrou.notify_all()
        self._fil.join(timeout=10)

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
