"""Fichier long à lire : aperçu, puis image."""
import threading
import time

import fabrique
import numpy as np
import pytest
from conftest import GRAND, attendre, pret
from fabrique import lisse, pyramide
from PySide6.QtCore import QPointF, Qt

from depoli import textes
from depoli.lecture import chargeur, fichier, segments
from depoli.orientation import DROITE
from outils import touche


@pytest.fixture
def long_(monkeypatch):
    """Tout fichier de plus de 200 ko compte comme long à lire."""
    monkeypatch.setattr(fichier, 'LONG', 200_000)
    monkeypatch.setattr(fichier, 'DIRECT', 100_000)








@pytest.fixture
def long_tiff(tmp_path):
    a = lisse(1500, 1100)
    chemin = tmp_path / 'long.tif'
    fabrique.ecrire(chemin, a, fabrique.profil('adobe'), compression='lzw', predictor=True, rowsperstrip=1)
    return chemin, a


def retenir(monkeypatch):
    """Retient l'image complète après l'aperçu, jusqu'à ce que l'événement soit posé."""
    ouvrir, vraie = threading.Event(), segments.Plan.lire

    def lire(plan, fd, x0, y0, x1, y1, annule=None, fils=4):
        while not ouvrir.wait(.01):
            segments.verifier(annule)
        return vraie(plan, fd, x0, y0, x1, y1, annule, fils)

    monkeypatch.setattr(segments.Plan, 'lire', lire)
    return ouvrir


def test_apercu_puis_image(fenetre, qtbot, long_, long_tiff, monkeypatch):
    chemin, a = long_tiff
    ouvrir = retenir(monkeypatch)
    w = fenetre()
    w.basculer_infos()
    w.ouvrir(str(chemin))
    qtbot.waitUntil(lambda: w.vue.image is not None, timeout=5000)
    apercu = w.vue.image
    ex, ey = apercu.apercu
    assert (apercu.largeur, apercu.hauteur) == (1100, 1500)
    assert textes.APERCU in w.etat.mentions.text()
    # géométrie et couleur exactes : chaque pixel de l'aperçu est un pixel du fichier, au milieu de son bloc
    ys = np.minimum(np.arange(apercu.valeurs.shape[0]) * ey + ey // 2, 1499)
    xs = np.minimum(np.arange(apercu.valeurs.shape[1]) * ex + ex // 2, 1099)
    np.testing.assert_array_equal(apercu.valeurs, a[ys[:, None], xs[None, :]])
    w.vue.un_pour_un()
    w.vue.deplacer(-130, 90)
    w.vue.tourner(DROITE)
    w.bas.exposition.setValue(5)
    etat = w.vue.zoom(), w.vue.centre(), w.vue.pose, w.vue.reglages
    assert w.vue.lire(QPointF(300, 300)) is None
    assert apercu.marques is None and not w.navigation.analyse.occupe()
    assert w.infos.histogramme.attente == textes.CALCUL
    ouvrir.set()
    qtbot.waitUntil(lambda: w.vue.image.apercu is None, timeout=5000)
    pret(qtbot, w)
    assert (w.vue.zoom(), w.vue.centre(), w.vue.pose, w.vue.reglages) == etat
    np.testing.assert_array_equal(w.vue.image.valeurs, a)
    assert textes.APERCU not in w.etat.mentions.text()
    assert w.vue.lire(QPointF(300, 300))['valeurs'] and w.vue.image.histogramme is not None


@pytest.mark.parametrize('orientation', range(1, 9))
def test_apercu_oriente(long_, tmp_path, orientation):
    a = lisse(700, 500)
    chemin = tmp_path / 'o.tif'
    fabrique.ecrire(chemin, a, orientation=orientation, rowsperstrip=1)
    recus = []
    suivi = chargeur.Suivi(None, recus.append, None)
    image = fichier.charger(chemin, suivi)
    (p,) = recus
    ex, ey = p.apercu
    ys = np.minimum(np.arange(p.valeurs.shape[0]) * ey + ey // 2, image.hauteur - 1)
    xs = np.minimum(np.arange(p.valeurs.shape[1]) * ex + ex // 2, image.largeur - 1)
    np.testing.assert_array_equal(p.valeurs, image.valeurs[ys[:, None], xs[None, :]])


def test_apercu_d_une_pyramide(long_, tmp_path):
    chemin = pyramide(tmp_path / 'p.tif', lisse(2400, 2200), faux=False)
    recus = []
    image = fichier.charger(chemin, chargeur.Suivi(None, recus.append, None))
    (p,) = recus
    assert p.apercu == (2, 2)
    np.testing.assert_array_equal(p.valeurs, image.valeurs[::2, ::2])


def test_lecture_directe_identique(long_, tmp_path):
    """La lecture au fil de l'eau rend les mêmes pixels que tifffile."""
    import tifffile

    for k, options in enumerate((dict(compression='deflate', rowsperstrip=1), dict(compression='zstd', tile=(64, 64)),
                                 dict(planarconfig='separate', rowsperstrip=7), dict(byteorder='>'))):
        a = lisse(333, 251)
        chemin = tmp_path / f'{k}.tif'
        fabrique.ecrire(chemin, a, **options)
        np.testing.assert_array_equal(fichier.charger(chemin).valeurs, a, err_msg=str(options))
        with tifffile.TiffFile(chemin) as t:
            assert t.pages.first.shape in (a.shape, (3, 333, 251))


def test_interface_libre_et_abandon(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    chemin = long_tiff[0]
    autre = ecrire('z.png', fabrique.hasard(30, 30))
    retenir(monkeypatch)    # la lecture complète ne finit jamais d'elle-même
    w = fenetre()
    debut = time.perf_counter()
    w.ouvrir(str(chemin))
    assert time.perf_counter() - debut < .1
    qtbot.waitUntil(lambda: w.vue.image is not None, timeout=5000)
    debut = time.perf_counter()
    w.ouvrir(str(autre))
    qtbot.waitUntil(lambda: str(chemin) not in w.navigation.chargeur._en_cours, timeout=2000)
    assert time.perf_counter() - debut < .5


def test_voisine_longue_non_prechargee(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    chemin = long_tiff[0]
    courte = ecrire('a.png', fabrique.hasard(30, 30))
    lus = []
    w = fenetre(courte, lire=lambda c, s: lus.append(c) or fichier.charger(c, s))
    assert str(chemin) not in lus and not w.navigation.chargeur.en_memoire(str(chemin))
    touche(w, Qt.Key_Right)    # demandée : elle est lue
    qtbot.waitUntil(lambda: w.vue.image is not None and w.vue.image.apercu is None
                    and w.vue.image.chemin == str(chemin), timeout=5000)
    assert str(chemin) in lus


def test_quittee_elle_cesse_d_etre_lue(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    """Devenue simple voisine, l'image longue n'est plus lue."""
    chemin = long_tiff[0]
    autre = ecrire('z.png', fabrique.hasard(30, 30))
    retenir(monkeypatch)
    w = fenetre(chemin.parent / 'z.png')
    w.ouvrir(str(chemin))
    qtbot.waitUntil(lambda: w.vue.image is not None and bool(w.vue.image.apercu), timeout=5000)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(autre) and not w.navigation.chargeur.en_memoire(str(chemin))


@pytest.mark.parametrize('options', [dict(compression='jpeg'), dict(photometric='miniswhite')])
def test_lecture_directe_comme_tifffile(long_, tmp_path, options):
    a = lisse(512, 512, dtype=np.uint8)
    if options.get('photometric'):
        a = a[:, :, 0]
    else:
        options['tile'] = (128, 128)
    chemin = tmp_path / 'j.tif'
    fabrique.ecrire(chemin, a, **options)
    direct = fichier.charger(chemin).valeurs
    fichier.LONG = fichier.DIRECT = GRAND    # rétabli par la fixture
    np.testing.assert_array_equal(direct, fichier.charger(chemin).valeurs)
