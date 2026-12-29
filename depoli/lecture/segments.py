"""Lecture d'un TIFF segment par segment (bandes ou tuiles) : tout au fil de l'eau, une zone, des lignes."""
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from depoli import noyau
from depoli.lecture.erreurs import verifier

TRANCHE = 4 << 20   # octets d'un fichier lu en entier ; l'abandon est vu entre deux tranches
PAQUET = 4 << 20    # octets lus d'un coup ; l'abandon est vu entre deux paquets
ECHANTILLON = 1.7   # secondes accordées à l'aperçu, mesure de la première ligne comprise
LIGNES_MINI, LIGNES_MAXI = 128, 900
PAS_COLONNES = 8
BANDE_HAUTE = 1024    # lignes : au-delà, une bande non compressée se lit ligne par ligne


def lire_a(fd, position, taille):
    morceaux = []
    while taille > 0:
        lu = os.pread(fd, taille, position)
        if not lu:
            raise OSError('données manquantes')
        morceaux.append(lu)
        position, taille = position + len(lu), taille - len(lu)
    return morceaux[0] if len(morceaux) == 1 else b''.join(morceaux)


class Plan:
    """Découpage d'une page TIFF ; reste utilisable après la fermeture du TiffFile."""

    def __init__(self, page, canaux):
        self.largeur, self.hauteur, self.canaux = page.imagewidth, page.imagelength, canaux
        self.dtype = np.dtype(page.dtype).newbyteorder('=')
        self.echantillons = page.samplesperpixel
        self.separe = page.planarconfig == 2 and page.samplesperpixel > 1
        self.tuile = bool(page.is_tiled)
        self.sh = page.tilelength if self.tuile else min(page.rowsperstrip, page.imagelength)
        self.sw = page.tilewidth if self.tuile else page.imagewidth
        self.colonnes, self.rangees = math.ceil(self.largeur / self.sw), math.ceil(self.hauteur / self.sh)
        self.positions, self.tailles = page.dataoffsets, page.databytecounts
        self._decoder = page.decode
        tables = getattr(page, 'jpegtables', None)
        self._options = {'jpegtables': tables} if page.compression.name in ('JPEG', 'OJPEG') else {}
        if entete := getattr(page, 'jpegheader', None):    # NDPI : chaque intervalle de reprise sous cet en-tête
            self._options['jpegheader'] = entete
        if (not self.tuile and not self.separe and self.sh > BANDE_HAUTE and page.compression.name == 'NONE'
                and page.predictor == 1 and page.fillorder == 1):
            self._par_lignes(page)

    def _par_lignes(self, page):
        """Grandes bandes non compressées : chaque ligne est à une place connue, elle sert de segment."""
        ligne = self.largeur * self.echantillons * self.dtype.itemsize
        forme = (1, 1, self.largeur, self.echantillons)
        fichier = self.dtype.newbyteorder(page.parent.byteorder)
        positions = [p + r * ligne for p, n in zip(self.positions, self.tailles, strict=True)
                     for r in range(n // ligne)]
        self.sh, self.rangees = 1, self.hauteur
        self.positions, self.tailles = positions[:self.hauteur], [ligne] * self.hauteur
        self._decoder = lambda octets, k: (np.frombuffer(octets, fichier).astype(self.dtype).reshape(forme),)

    def __len__(self):
        return self.colonnes * self.rangees * (self.echantillons if self.separe else 1)

    def segments(self, x0, y0, x1, y1):
        """Indices des segments qui touchent la zone."""
        plans = range(min(self.canaux, self.echantillons)) if self.separe else (0,)
        return [(p * self.rangees + j) * self.colonnes + i for p in plans
                for j in range(y0 // self.sh, (y1 - 1) // self.sh + 1)
                for i in range(x0 // self.sw, (x1 - 1) // self.sw + 1)]

    def decoder(self, octets, k):
        """(pixels (h, w, c) rognés à l'image, plan ou None, x, y)."""
        plan, reste = divmod(k, self.colonnes * self.rangees)
        j, i = divmod(reste, self.colonnes)
        x, y = i * self.sw, j * self.sh
        a = self._decoder(octets, k, **self._options)[0]
        h, w = min(self.sh, self.hauteur - y), min(self.sw, self.largeur - x)
        a = a[0, :h, :w]
        if a.shape[:2] != (h, w):
            raise OSError('segment incomplet')
        if self.separe:
            return a[:, :, 0], plan, x, y
        return a[:, :, :self.canaux], None, x, y

    def poser(self, dst, x0, y0, bloc, plan, x, y):
        """Écrit un segment décodé dans `dst`, dont le coin est le pixel (x0, y0) de la page."""
        h, w = bloc.shape[:2]
        g, d = max(x, x0), min(x + w, x0 + dst.shape[1])
        t, b = max(y, y0), min(y + h, y0 + dst.shape[0])
        if g >= d or t >= b:
            return
        source = bloc[t - y:b - y, g - x:d - x]
        if plan is None:
            dst[t - y0:b - y0, g - x0:d - x0] = source
        else:
            dst[t - y0:b - y0, g - x0:d - x0, plan] = source

    def lire_segment(self, fd, k):
        return self.decoder(lire_a(fd, self.positions[k], self.tailles[k]), k)

    def lire(self, fd, x0, y0, x1, y1, annule=None, fils=noyau.FILS):
        """Zone (y1 - y0, x1 - x0, canaux) de la page, lue dans l'ordre du fichier.

        La lecture et le décodage vont de pair : le décodage n'ajoute pas sa durée à celle du disque.
        """
        dst = np.empty((y1 - y0, x1 - x0, self.canaux), self.dtype)
        ordre = sorted(self.segments(x0, y0, x1, y1), key=lambda k: self.positions[k])
        attente = threading.Semaphore(4 * fils)    # ne pas lire très en avance sur le décodage
        erreurs = []

        def traiter(octets, debut, groupe):
            try:
                if erreurs or (annule is not None and annule.is_set()):
                    return
                vue = memoryview(octets)
                for k in groupe:
                    p = self.positions[k] - debut
                    self.poser(dst, x0, y0, *self.decoder(vue[p:p + self.tailles[k]].tobytes(), k))
            except Exception as e:
                erreurs.append(e)
            finally:
                attente.release()

        with ThreadPoolExecutor(fils) as ouvriers:
            i = 0
            while i < len(ordre) and not erreurs:
                verifier(annule)
                debut = self.positions[ordre[i]]
                fin, j = debut + self.tailles[ordre[i]], i + 1
                while j < len(ordre):
                    p, n = self.positions[ordre[j]], self.tailles[ordre[j]]
                    if p < fin or p - fin > 1 << 16 or p + n - debut > PAQUET:
                        break
                    fin, j = p + n, j + 1
                octets, groupe = lire_a(fd, debut, fin - debut), ordre[i:j]
                # plusieurs tâches par paquet : un paquet entier sur un seul fil laisserait les autres attendre
                part = max(1, len(groupe) // fils)
                for d in range(0, len(groupe), part):
                    attente.acquire()
                    ouvriers.submit(traiter, octets, debut, groupe[d:d + part])
                i = j
        verifier(annule)
        if erreurs:
            raise erreurs[0]
        return dst

    def echantillonner(self, fd, renverser_l, renverser_c, annule=None):
        """(pixels, pas des lignes, pas des colonnes) : une ligne sur n, autant que ECHANTILLON secondes le permettent.

        Les lignes prises sont au milieu de leur bloc, compté depuis le bord qui sera en haut ou à
        gauche à l'écran (renverser).
        """
        def places(taille, pas, renverser):
            p = np.minimum(np.arange(math.ceil(taille / pas)) * pas + pas // 2, taille - 1)
            return np.sort(taille - 1 - p) if renverser else p

        debut = time.monotonic()
        for k in range(1, 5):    # quelques lignes écartées donnent le prix d'une lecture isolée
            self.lire_segment(fd, k * (len(self) // 5))
        prix = max((time.monotonic() - debut) / 4, 1e-5)
        nombre = int((ECHANTILLON - (time.monotonic() - debut)) / prix)
        pas = math.ceil(self.hauteur / min(max(nombre, LIGNES_MINI), LIGNES_MAXI))
        pas_c = min(PAS_COLONNES, pas)
        lignes, colonnes = places(self.hauteur, pas, renverser_l), places(self.largeur, pas_c, renverser_c)
        dst = np.empty((len(lignes), len(colonnes), self.canaux), self.dtype)
        dernier, bloc = None, None
        for r, y in enumerate(lignes):
            verifier(annule)
            k = int(y) // self.sh
            if k != dernier:
                dernier, bloc = k, self.lire_segment(fd, k)[0]
            dst[r] = bloc[int(y) - k * self.sh, colonnes]
        return dst, pas, pas_c
