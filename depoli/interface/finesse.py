"""Finesse des rendus en mouvement, réglée sur leur durée sur cette machine. Sans Qt ; le rendu à l'arrêt n'en
dépend jamais.

Cran 0 : les règles fixes. Cran 1 : un niveau de pyramide plus grossier pour tout rendu réduit. Cran 2 : demi-définition
d'écran. À 100 % et plus, la pyramide n'allège rien : seuls 0 et 2 servent, à partir d'un seuil plus haut.

On descend quand deux des trois derniers rendus dépassent le seuil : un rendu isolé lent ne suffit pas. On ne remonte
qu'après un délai, quand la durée prévue au cran plus fin tient sous le seuil avec une marge ; la prévision vient de ce
que la descente a fait gagner. Une remontée qui ne tient pas double le délai.
"""
import statistics
import time
from collections import deque

SEUIL = 22                  # ms, en réduction : 16 visés, et la transparence en demande 20 sur une machine rapide
SEUIL_AGRANDI = 33          # ms, à 100 % et plus
MARGE = .8                  # part du seuil que la durée prévue ne doit pas dépasser pour remonter
ATTENTE, ATTENTE_MAXI = 1.0, 60.0    # s avant de remonter
SONDE = 30.0                # s : essai d'un cran plus fin malgré la prévision, si la durée est sous le demi-seuil
GAIN_MINI, GAIN_MAXI = 1.2, 4.0
CLES_MAXI = 32


class _Etat:
    def __init__(self, crans, seuil):
        self.crans, self.seuil = crans, seuil
        self.rang = 0
        self.durees = deque(maxlen=3)
        self.change = self.remonte = -ATTENTE_MAXI
        self.attente = ATTENTE
        self.gains = {}       # rang -> durée au rang plus fin / durée à ce rang
        self.avant = None     # durée avant la dernière descente, tant que son gain n'est pas mesuré


class Finesse:
    """`cle` : (agrandi, ...), ce qui fait la durée d'un rendu ; chaque clé garde son réglage."""

    def __init__(self, horloge=time.perf_counter):
        self.horloge = horloge    # secondes
        self._etats = {}

    def _etat(self, cle):
        e = self._etats.get(cle)
        if e is None:
            if len(self._etats) >= CLES_MAXI:
                self._etats.clear()
            e = self._etats[cle] = _Etat((0, 2), SEUIL_AGRANDI) if cle[0] else _Etat((0, 1, 2), SEUIL)
        return e

    def cran(self, cle):
        e = self._etat(cle)
        return e.crans[e.rang]

    def noter(self, cle, ms):
        """Durée d'un rendu en mouvement au cran courant."""
        e, maintenant = self._etat(cle), self.horloge()
        e.durees.append(ms)
        if e.avant is not None and len(e.durees) >= 2:
            gain = e.avant / max(statistics.median(e.durees), .1)
            e.gains[e.rang], e.avant = min(max(gain, GAIN_MINI), GAIN_MAXI), None
        if sum(d > e.seuil for d in e.durees) >= 2:
            if e.rang < len(e.crans) - 1:
                tenue = maintenant - e.remonte >= 5 * ATTENTE
                e.attente = ATTENTE if tenue else min(2 * e.attente, ATTENTE_MAXI)
                e.avant = statistics.median(e.durees)
                e.rang, e.change = e.rang + 1, maintenant
                e.durees.clear()
        elif e.rang and len(e.durees) == e.durees.maxlen and maintenant - e.change >= e.attente:
            pire = max(e.durees)
            prevue = pire * e.gains.get(e.rang, GAIN_MAXI) < MARGE * e.seuil
            if prevue or maintenant - e.change >= max(SONDE, e.attente) and pire < e.seuil / 2:
                e.rang, e.change, e.remonte, e.avant = e.rang - 1, maintenant, maintenant, None
                e.durees.clear()
