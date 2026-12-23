"""Aperçu préchargé des longs fichiers (lot 16). « Long » est abaissé à 600 ko pour des fichiers fabriqués petits."""
import os
import sys
import time

import fabrique
import numpy as np
import pytest
from conftest import attendre
from fabrique import pyramide
from PySide6.QtCore import QPointF, Qt

from depoli import copie, systeme, textes
from depoli.lecture import chargeur, fichier, memoire, segments, zones
from outils import touche

LONG = 600_000


@pytest.fixture(autouse=True)
def longs(monkeypatch):
    monkeypatch.setattr(fichier, 'LONG', LONG)
    monkeypatch.setattr(fichier, 'DIRECT', 300_000)


def bruit(h, w, graine=0):
    return np.random.default_rng(graine).integers(0, 256, (h, w, 3), np.uint8)


@pytest.fixture
def dossier(tmp_path):
    """0 à 2 et 5 : petites ; 3 : long avec pyramide ; 4 : long sans pyramide."""
    for k in (0, 1, 2, 5):
        fabrique.ecrire(tmp_path / f'{k}.tif', fabrique.coordonnees(300, 400))
    pyramide(tmp_path / '3.tif', bruit(2200, 2400), faux=False)
    fabrique.ecrire(tmp_path / '4.tif', bruit(1500, 2000), rowsperstrip=1)
    assert all((tmp_path / f'{k}.tif').stat().st_size >= LONG for k in (3, 4))
    assert all((tmp_path / f'{k}.tif').stat().st_size < LONG for k in (0, 1, 2, 5))
    avant = {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in tmp_path.iterdir()}
    yield tmp_path
    assert {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in tmp_path.iterdir()} == avant


class Journal:
    """Note, dans l'ordre, les images lues en entier et les aperçus pris."""

    def __init__(self):
        self.lus = []

    def lire(self, chemin, suivi):
        self.lus.append(os.path.basename(chemin))
        return fichier.charger(chemin, suivi)


@pytest.fixture
def journal(monkeypatch):
    j = Journal()
    vrai = fichier.apercevoir
    j.apercus = []

    def apercevoir(entete, annule=None):
        j.lus.append('apercu ' + os.path.basename(entete.chemin))
        return vrai(entete, annule)

    monkeypatch.setattr(fichier, 'apercevoir', apercevoir)
    return j


def chemin(d, k):
    return str(d / f'{k}.tif')


def pris(w, d, k):
    return w.navigation.chargeur.prechargee(chemin(d, k))


def test_e16_1_pyramide_a_son_rang(fenetre, dossier, journal, monkeypatch):
    monkeypatch.setattr(chargeur, 'LECTEURS', 1)
    w = fenetre(dossier / '0.tif', lire=journal.lire)
    a = pris(w, dossier, 3)
    assert a.apercu == (2, 2) and not a.niveaux and (a.largeur, a.hauteur) == (2400, 2200)
    rang = journal.lus.index('apercu 3.tif')
    assert journal.lus.index('2.tif') < rang < journal.lus.index('apercu 4.tif')
    assert '3.tif' not in journal.lus


def test_e16_2_echantillon_apres_tout_le_reste(fenetre, dossier, journal, monkeypatch):
    monkeypatch.setattr(chargeur, 'LECTEURS', 1)
    w = fenetre(dossier / '5.tif', lire=journal.lire)    # 4 est voisine immédiate
    assert journal.lus[-1] == 'apercu 4.tif' and journal.lus.count('apercu 4.tif') == 1
    assert {'0.tif', '1.tif', '2.tif', 'apercu 3.tif'} <= set(journal.lus[:-1])
    a = pris(w, dossier, 4)
    assert a.apercu and not a.niveaux and (a.largeur, a.hauteur) == (2000, 1500)


@pytest.mark.parametrize('k', [3, 4])
def test_e16_3_apercu_immediat_puis_image(fenetre, qtbot, dossier, journal, monkeypatch, k):
    w = fenetre(dossier / '0.tif', lire=journal.lire)
    monkeypatch.setattr(chargeur, 'DELAI', .4)
    journal.lus.clear()
    debut = time.perf_counter()
    w.navigation.aller(index=k)
    w.vue.repaint()
    assert (time.perf_counter() - debut) * 1000 < 50
    assert w.vue.image.apercu and w.vue.image.chemin == chemin(dossier, k) and textes.APERCU in w.etat.mentions.text()
    qtbot.waitUntil(lambda: f'{k}.tif' in journal.lus, timeout=5000)
    assert time.perf_counter() - debut >= .39
    qtbot.waitUntil(lambda: w.vue.image.apercu is None, timeout=5000)
    assert textes.APERCU not in w.etat.mentions.text()


def test_e16_3_lecture_abandonnee_au_changement(fenetre, qtbot, dossier, monkeypatch):
    abandons, entres = [], []
    vraie = segments.Plan.lire

    def lire(plan, fd, x0, y0, x1, y1, annule=None, fils=4):
        if plan.largeur == 2000:    # la lecture entière de 4 ne finit jamais d'elle-même
            entres.append(True)
            while not annule.wait(.01):
                pass
            abandons.append(plan.largeur)
            segments.verifier(annule)
        return vraie(plan, fd, x0, y0, x1, y1, annule, fils)

    monkeypatch.setattr(segments.Plan, 'lire', lire)
    w = fenetre(dossier / '0.tif')
    w.navigation.aller(index=4)
    qtbot.waitUntil(lambda: bool(entres), timeout=5000)
    touche(w, Qt.Key_Right)
    qtbot.waitUntil(lambda: abandons == [2000], timeout=2000)
    attendre(qtbot, w)
    assert not w.navigation.chargeur.en_memoire(chemin(dossier, 4))
    assert pris(w, dossier, 4) is not None    # l'aperçu reste pour le retour


def test_e16_3_par_zones_ensuite(fenetre, qtbot, dossier, journal):
    w = fenetre(dossier / '0.tif', lire=journal.lire, budget=8_000_000)
    assert pris(w, dossier, 3).apercu
    w.navigation.aller(index=3)
    assert w.vue.image.apercu
    qtbot.waitUntil(lambda: isinstance(w.vue.image, zones.ImageZones), timeout=5000)
    attendre(qtbot, w)


def test_e16_4_au_plus_le_quart(fenetre, dossier, monkeypatch):
    def reserve(octets):
        monkeypatch.setattr(memoire, 'reserve_allegees', lambda: octets)
        w = fenetre(dossier / '0.tif')
        c = w.navigation.chargeur
        assert c.octets_reserve() <= c.reserve
        return pris(w, dossier, 3)

    large = reserve(1 << 29)
    assert large.apercu == (2, 2)
    serre = reserve(3 * large.octets)    # plus du quart : version plus réduite
    assert serre.apercu[0] > 2 and serre.octets <= 3 * large.octets // 4
    assert reserve(1 << 20) is None    # sinon rien


def test_e16_4_quittee_et_poids_moyen(fenetre, qtbot, dossier):
    w = fenetre(dossier / '0.tif')
    c = w.navigation.chargeur
    assert not c._grossiers
    w.navigation.aller(index=4)
    qtbot.waitUntil(lambda: w.vue.image.apercu is None, timeout=5000)
    w.navigation.aller(index=0)
    attendre(qtbot, w)
    quittee = pris(w, dossier, 4)
    assert quittee.niveaux and quittee.octets <= c.reserve // 4    # la complète quittée, allégée
    assert not c._grossiers and str(dossier / '4.tif') in c._longs


def test_e16_4_memoire_faible(fenetre, dossier, journal, monkeypatch):
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: 600 << 20)
    w = fenetre(dossier / '0.tif', lire=journal.lire)
    assert journal.lus == ['0.tif'] and w.navigation.chargeur.octets_reserve() == 0


def test_e16_4_aucune_valeur(fenetre, dossier, monkeypatch):
    w = fenetre(dossier / '0.tif')
    monkeypatch.setattr(chargeur, 'DELAI', 60)
    w.navigation.aller(index=4)
    a = w.vue.image
    centre = QPointF(w.vue.width() / 2, w.vue.height() / 2)
    assert a.apercu and w.vue.lire(centre) is None and a.zone(0, 0, 2, 2) is None
    assert copie.empeche(a) == textes.COPIE_ATTENDRE and w.vue.instantane() == (None, textes.COPIE_ATTENDRE)
    assert a.bits == 8


def test_e16_4_change_et_illisible(fenetre, qtbot, tmp_path):
    for k in range(3):
        fabrique.ecrire(tmp_path / f'{k}.tif', fabrique.coordonnees(300, 400))
    fabrique.ecrire(tmp_path / '3.tif', bruit(1500, 2000), rowsperstrip=1)
    (tmp_path / '4.tif').write_bytes(b'II*\x00' + bytes(LONG))
    w = fenetre(tmp_path / '0.tif')
    c = w.navigation.chargeur
    assert w.vue.message == '' and c.prechargee(str(tmp_path / '4.tif')) is None
    assert c.prechargee(str(tmp_path / '2.tif')) is not None
    fabrique.ecrire(tmp_path / '3.tif', bruit(1200, 1000), rowsperstrip=1)
    w.navigation.aller(index=3)
    qtbot.waitUntil(lambda: (w.vue.image.largeur, w.vue.image.apercu) == (1000, None), timeout=5000)


@pytest.mark.skipif(sys.platform != 'linux', reason='/proc')
def test_e16_5_jamais_lu_en_entier(fenetre, tmp_path):
    for k in (0, 1):
        fabrique.ecrire(tmp_path / f'{k}.tif', fabrique.coordonnees(100, 100))
    pyramide(tmp_path / '2.tif', bruit(4400, 4800), faux=False)
    fabrique.ecrire(tmp_path / '3.tif', bruit(5000, 3000), rowsperstrip=1)
    fabrique.ecrire(tmp_path / '4.tif', bruit(2000, 2000), rowsperstrip=500)    # sans aperçu possible
    fabrique.ecrire(tmp_path / '5.png', bruit(800, 800))    # autre format, long
    tailles = [(tmp_path / f'{k}.tif').stat().st_size for k in (2, 3, 4)]

    def lus():
        with open('/proc/self/io') as f:
            return int(f.readline().split()[1])    # rchar : tout ce que le processus a lu

    avant = lus()
    w = fenetre(tmp_path / '0.tif')
    lu = lus() - avant
    c = w.navigation.chargeur
    assert c.prechargee(str(tmp_path / '2.tif')) and c.prechargee(str(tmp_path / '3.tif'))
    assert c.prechargee(str(tmp_path / '4.tif')) is None and c.prechargee(str(tmp_path / '5.png')) is None
    # le niveau 1/4 de la pyramide, des lignes du second ; rien des deux autres
    print(f'{lu / 1e6:.1f} Mo lus pour {sum(tailles) / 1e6:.0f} Mo de longs fichiers')
    assert lu < sum(tailles) / 4
