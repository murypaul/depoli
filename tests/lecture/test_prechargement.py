"""Préchargement du dossier : images allégées, réserve, lecture complète retardée (lot 15)."""
import os
import threading
import time

import fabrique
import numpy as np
import pytest
from conftest import GRAND, attendre
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from depoli import copie, rendu, systeme, textes
from depoli.interface.analyse import releve
from depoli.lecture import chargeur, fichier, memoire, zones
from depoli.orientation import DROITE
from outils import touche

N, H, L = 8, 1200, 1800    # dans une fenêtre de 801 x 601 sur l'écran d'essai : niveau 1


def image(k):
    a = fabrique.coordonnees(H, L)
    a[:40, :40] = 30 * k % 256
    return a


@pytest.fixture
def dossier(ecrire):
    for k in range(N - 1):
        ecrire(f'd/{k}.tif', image(k))
    return ecrire(f'd/{N - 1}.tif', image(N - 1)).parent


class Lire:
    """fichier.charger, qui note les lectures et leur nombre simultané."""

    def __init__(self, avant=lambda chemin: None):
        self.lus, self.avant, self.en_cours, self.maxi = [], avant, 0, 0
        self.verrou = threading.Lock()

    def __call__(self, chemin, suivi):
        with self.verrou:
            self.lus.append(os.path.basename(chemin))
            self.en_cours += 1
            self.maxi = max(self.maxi, self.en_cours)
        try:
            self.avant(chemin)
            return fichier.charger(chemin, suivi)
        finally:
            with self.verrou:
                self.en_cours -= 1


def chemin(dossier, k):
    return str(dossier / f'{k}.tif')


def etat(w, dossier, n=N):
    """(rangs gardés complets, rangs de la réserve)."""
    c = w.navigation.chargeur
    return ([k for k in range(n) if c.en_memoire(chemin(dossier, k))],
            [k for k in range(n) if c.prechargee(chemin(dossier, k)) is not None])


def allegee(dossier, n=1):
    from depoli.lecture.charge import alleger

    return alleger(fichier.charger(chemin(dossier, 0)), n).octets


def test_e15_1_le_dossier_se_precharge(fenetre, dossier):
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    completes, reserve = etat(w, dossier)
    assert completes == [0, 1, 7] and reserve == [2, 3, 4, 5, 6]
    assert sorted(lire.lus) == [f'{k}.tif' for k in range(N)]    # chacune lue une fois
    for k in reserve:
        a = w.navigation.chargeur.prechargee(chemin(dossier, k))
        assert a.apercu == (2, 2) and (a.largeur, a.hauteur, a.bits) == (L, H, 8)
    assert w.navigation.chargeur.octets_reserve() == 5 * allegee(dossier)


def test_e15_2_ordre(fenetre, qtbot, dossier, monkeypatch):
    monkeypatch.setattr(chargeur, 'LECTEURS', 1)
    lire = Lire()
    w = fenetre(dossier / '3.tif', lire=lire)
    assert lire.lus == [f'{k}.tif' for k in (3, 4, 2, 5, 6, 7, 1, 0)]
    # vers la gauche, la suite se prend d'abord à gauche
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert w.navigation._suite()[:2] == [chemin(dossier, 1), chemin(dossier, 0)]
    assert [c for c in w.navigation.chargeur._voulus] == [chemin(dossier, k) for k in (2, 1, 3)]


def test_e15_2_l_image_demandee_passe_devant(fenetre, qtbot, dossier, monkeypatch):
    monkeypatch.setattr(chargeur, 'LECTEURS', 1)
    lire = Lire(lambda c: time.sleep(.05))
    w = fenetre(lire=lire)
    w.ouvrir(chemin(dossier, 0))
    qtbot.waitUntil(lambda: len(lire.lus) >= 3 and w.navigation.images != [])
    deja = len(lire.lus)
    w.navigation.aller(index=4)
    attendre(qtbot, w)
    assert lire.lus[deja] == '4.tif'


@pytest.mark.parametrize(('taille', 'quart'), [((801, 601), False), ((801, 601), True), ((301, 250), False)])
def test_e15_3_image_entiere_identique_et_immediate(fenetre, qtbot, dossier, monkeypatch, taille, quart):
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire, taille=taille)
    if quart:
        w.basculer_garder()
        w.vue.tourner(DROITE)
        attendre(qtbot, w)
    monkeypatch.setattr(chargeur, 'DELAI', 60)    # la complète ne viendra pas
    w.navigation.aller(index=4)
    qtbot.waitUntil(lambda: w.vue.image is not None and w.vue.image.chemin == chemin(dossier, 4))
    w.vue.repaint()
    lus = len(lire.lus)
    debut = time.perf_counter()
    touche(w, Qt.Key_Right)
    w.vue.repaint()
    assert (time.perf_counter() - debut) * 1000 < 50
    montree = w.vue.image
    assert montree.chemin == chemin(dossier, 5) and montree.apercu and lire.lus[lus:] == []
    w.vue.affiner()
    complete = fichier.charger(chemin(dossier, 5))
    (_, _, s0, s1), (r0, r1) = w.vue.volet(0), w.vue.bande(0)
    reference = rendu.rendre(complete, w.vue.ecran, w.vue.affine(), s1 - s0, r1 - r0, w.vue.fond)
    np.testing.assert_array_equal(w.vue.composer()[0], reference)


def test_e15_4_completes_et_quittees_allegees(fenetre, qtbot, dossier):
    lire = Lire()
    w = fenetre(dossier / '2.tif', lire=lire)
    assert etat(w, dossier)[0] == [1, 2, 3]
    lire.lus.clear()
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    completes, reserve = etat(w, dossier)
    assert completes == [2, 3, 4] and 1 in reserve
    assert lire.lus == ['4.tif']    # la quittée est allégée sans relecture, seule la nouvelle voisine est lue
    assert w.navigation.chargeur.prechargee(chemin(dossier, 1)).apercu == (2, 2)
    assert w.navigation.chargeur.octets() <= w.navigation.chargeur.budget


def test_e15_5_plafond(monkeypatch):
    for total, attendu in ((4 << 30, 256 << 20), (8 << 30, 512 << 20), (64 << 30, 1 << 30)):
        monkeypatch.setattr(systeme, 'memoire_totale', lambda t=total: t)
        assert memoire.reserve_allegees() == attendu


def reserve_de(monkeypatch, octets):
    monkeypatch.setattr(memoire, 'reserve_allegees', lambda: octets)


def test_e15_5_niveau_plus_grossier(fenetre, qtbot, dossier, monkeypatch):
    une = allegee(dossier)
    reserve_de(monkeypatch, 4 * une)    # huit images n'y tiennent pas au niveau 1
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    c = w.navigation.chargeur
    completes, reserve = etat(w, dossier)
    assert completes == [0, 1, 7] and reserve == [2, 3, 4, 5, 6]
    assert {c.prechargee(chemin(dossier, k)).apercu for k in reserve} == {(4, 4)}    # un niveau, pas davantage
    assert c.octets_reserve() <= c.reserve and len(lire.lus) == N


def test_e15_5_la_reserve_avance_sans_boucler(fenetre, qtbot, dossier, monkeypatch):
    une = allegee(dossier, 2)
    reserve_de(monkeypatch, int(2.5 * une))
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    c = w.navigation.chargeur
    assert etat(w, dossier)[1] == [2, 3] and c.octets_reserve() <= c.reserve
    assert len(lire.lus) <= N    # aucune image lue deux fois
    time.sleep(.3)
    assert not c.occupe() and len(lire.lus) <= N
    for k in range(1, 5):
        lire.lus.clear()
        touche(w, Qt.Key_Right)
        attendre(qtbot, w)
        assert {k + 2, k + 3} & set(etat(w, dossier)[1])    # elle suit l'image affichée
        assert c.octets_reserve() <= c.reserve and len(lire.lus) <= 3, lire.lus


def test_e15_6_memoire_faible(fenetre, qtbot, dossier, monkeypatch):
    libre = [1 << 40]
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: libre[0])
    w = fenetre(dossier / '0.tif')
    assert len(etat(w, dossier)[1]) == 5
    libre[0] = 600 << 20
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert etat(w, dossier) == ([1], []) and w.navigation.chargeur.octets_reserve() == 0
    assert w.vue.image.chemin == chemin(dossier, 1) and w.vue.image.apercu is None
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    assert lire.lus == ['0.tif']


def test_e15_7_apercu_puis_image_complete(fenetre, qtbot, dossier, monkeypatch):
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    w.basculer_garder()
    w.vue.un_pour_un()
    w.vue.deplacer(-120, 80)
    w.bas.exposition.setValue(5)
    attendre(qtbot, w)
    avant = w.vue.zoom(), w.vue.centre(), w.vue.reglages
    monkeypatch.setattr(chargeur, 'DELAI', .15)
    lire.lus.clear()
    debut = time.perf_counter()
    w.navigation.aller(index=4)
    assert w.vue.image.apercu and textes.APERCU in w.etat.mentions.text()
    qtbot.waitUntil(lambda: '4.tif' in lire.lus, timeout=3000)
    assert time.perf_counter() - debut >= .149
    qtbot.waitUntil(lambda: not w.vue.image.apercu, timeout=3000)
    assert textes.APERCU not in w.etat.mentions.text()
    assert (w.vue.zoom(), w.vue.centre(), w.vue.reglages) == avant


def test_e15_7_defiler_vite_ne_complete_pas(fenetre, qtbot, dossier, monkeypatch):
    lire = Lire()
    w = fenetre(dossier / '0.tif', lire=lire)
    monkeypatch.setattr(chargeur, 'DELAI', 1.0)    # large : la machine qui teste peut être chargée
    lire.lus.clear()
    for _ in range(5):    # 1, 2, ..., 5
        touche(w, Qt.Key_Right)
        QApplication.processEvents()
        time.sleep(.02)
        assert w.vue.image.chemin == w.navigation.courant
    attendre(qtbot, w)
    assert sorted(lire.lus) == ['4.tif', '5.tif', '6.tif']    # l'image d'arrêt et ses voisines
    assert not w.vue.image.apercu and etat(w, dossier)[0] == [4, 5, 6]


def test_e15_8_aucune_valeur_de_l_image_allegee(fenetre, qtbot, dossier, monkeypatch):
    w = fenetre(dossier / '0.tif')
    w.basculer_infos()
    monkeypatch.setattr(chargeur, 'DELAI', 60)
    w.navigation.aller(index=4)
    qtbot.waitUntil(lambda: w.vue.image is not None and w.vue.image.chemin == chemin(dossier, 4))
    a = w.vue.image
    assert a.apercu
    w.vue.pipeter(True)
    centre = QPointF(w.vue.width() / 2, w.vue.height() / 2)
    w.vue.pointeur = centre
    w.vue.actualiser()
    assert w.vue.lire(centre) is None and a.zone(0, 0, 3, 3) is None and a.valeur(0, 0) is None
    assert releve(w.vue) == (textes.LECTURE, False)
    assert w.vue.instantane() == (None, textes.COPIE_ATTENDRE)
    assert copie.empeche(a) == textes.COPIE_ATTENDRE and not w.copies.possible()
    w.ecreter()
    qtbot.waitUntil(lambda: not w.navigation.analyse.occupe())    # rien n'est demandé sur l'image allégée
    assert a.marques is None and a.histogramme is None
    assert w.infos.histogramme.attente == textes.CALCUL
    assert (a.largeur, a.hauteur, a.bits) == (L, H, 8) and f'{L} × {H}' in w.etat.dimensions.text()
    assert textes.BITS.format(8) in w.etat.dimensions.text()


def test_e15_9_non_precharges(fenetre, ecrire, ptm, monkeypatch, tmp_path):
    petit = ecrire('e/a.tif', image(0))
    ecrire('e/b.tif', image(1))
    ecrire('e/c.tif', image(2))
    long_ = ecrire('e/d.tif', fabrique.hasard(1500, 2000))    # plus long que les autres
    ecrire('e/e.tif', image(4))
    monkeypatch.setattr(fichier, 'LONG', long_.stat().st_size)
    rti_ = petit.parent / 'z.ptm'
    rti_.write_bytes(ptm[0].read_bytes())
    lire = Lire()
    w = fenetre(petit.parent / 'b.tif', lire=lire)
    assert 'd.tif' not in lire.lus and 'z.ptm' not in lire.lus
    d = w.navigation.chargeur.prechargee(str(long_))
    assert d.apercu and not d.niveaux    # un long fichier : un aperçu, jamais lui-même (E16)


def test_e15_9_lue_par_zones(fenetre, qtbot, ecrire, monkeypatch):
    for k in range(2):
        ecrire(f'f/{k}.png', fabrique.hasard(20, 30))
    ecrire('f/2.png', fabrique.hasard(20, 30))
    grande = ecrire('f/3.tif', fabrique.coordonnees(1500, 2000), tile=(128, 128))
    monkeypatch.setattr(fichier, 'DIRECT', 100_000)
    w = fenetre(grande.parent / '1.png', budget=3_000_000)
    c = w.navigation.chargeur
    assert c.prechargee(str(grande)) is None and not c.en_memoire(str(grande))
    w.navigation.aller(index=3)
    attendre(qtbot, w)
    assert isinstance(w.vue.image, zones.ImageZones)    # demandée, elle s'ouvre


def test_e15_10_rien_ecrit_deux_lectures_arret(fenetre, qtbot, dossier):
    avant = {(p.name, p.stat().st_mtime_ns) for p in dossier.parent.rglob('*')}
    lire = Lire(lambda c: time.sleep(.03))
    w = fenetre(dossier / '3.tif', lire=lire)
    assert lire.maxi == 2 and {(p.name, p.stat().st_mtime_ns) for p in dossier.parent.rglob('*')} == avant
    lire = Lire(lambda c: time.sleep(.1))
    w = fenetre(lire=lire)
    w.ouvrir(chemin(dossier, 0))
    qtbot.waitUntil(lambda: len(lire.lus) >= 3)
    debut = time.perf_counter()
    w.close()
    assert time.perf_counter() - debut < .5
    assert not any(f.is_alive() for f in w.navigation.chargeur._fils)
    assert w.navigation.chargeur.octets() == w.navigation.chargeur.octets_reserve() == 0
    assert len(lire.lus) < N


def test_e15_11_fichier_change_et_illisible(fenetre, qtbot, tmp_path):
    dossier = tmp_path    # ses fichiers changent : hors de la fixture qui les protège
    for k in range(N):
        fabrique.ecrire(dossier / f'{k}.tif', image(k))
    (dossier / '4.tif').write_bytes(b'II*\x00 pas une image')
    w = fenetre(dossier / '0.tif')
    assert w.vue.message == '' and etat(w, dossier)[1] == [2, 3, 5, 6]    # silence, et le reste est là
    fabrique.ecrire(dossier / '5.tif', fabrique.coordonnees(900, 1300))
    w.navigation.aller(index=5)
    qtbot.waitUntil(lambda: w.vue.image is not None and (w.vue.image.largeur, w.vue.image.apercu) == (1300, None),
                    timeout=3000)
    attendre(qtbot, w)
    w.navigation.aller(index=4)
    attendre(qtbot, w)
    assert w.vue.image is None and '4.tif' in w.vue.message


def test_e15_12_comparaison(fenetre, qtbot, dossier, ecrire):
    autre = ecrire('g/x.tif', image(9))
    w = fenetre(dossier / '0.tif')
    w.comparer(str(autre))
    attendre(qtbot, w)
    w.vue.activer(0)
    attendre(qtbot, w)
    touche(w, Qt.Key_End)
    attendre(qtbot, w)
    completes, reserve = etat(w, dossier)
    assert all(w.navigation.chargeur.en_memoire(c) for c in w.navigation.chemins)
    assert not any(i.apercu for i in w.vue.images)
    assert sorted(set(completes) | set(reserve)) == list(range(N))


def test_e15_3_petite_image_sans_relecture_ni_apercu(fenetre, qtbot, ecrire):
    for k in range(6):
        ecrire(f'p/{k}.png', fabrique.hasard(300, 400, graine=k))
    lire = Lire()
    w = fenetre(ecrire('p/6.png', fabrique.hasard(300, 400)).parent / '0.png', lire=lire, budget=GRAND)
    lire.lus.clear()
    w.navigation.aller(index=3)
    assert w.vue.image is not None and not w.vue.image.apercu and textes.APERCU not in w.etat.mentions.text()
    attendre(qtbot, w)
    assert lire.lus == []
