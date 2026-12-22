"""Durées d'affichage et de lecture, à lancer sur une machine au repos ; affichées avec pytest -s."""
import os
import subprocess
import sys
import time

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from depoli import noyau, rendu
from depoli.lecture import analyse, fichier, rti
from depoli.orientation import DROITE
from outils import touche


@pytest.fixture(scope='module')
def gros(tmp_path_factory):
    """TIFF 24 Mpx 16 bits comme les maîtres : deflate, une ligne par bande."""
    import tifffile

    y, x = np.mgrid[0:4000, 0:6000]
    bruit = np.random.default_rng(0).integers(0, 300, (4000, 6000), np.uint16)
    a = np.dstack([(x * 10).astype(np.uint16) + bruit, (y * 16).astype(np.uint16) + bruit,
                   ((x + y) * 6).astype(np.uint16) + bruit])
    chemin = tmp_path_factory.mktemp('gros') / 'gros.tif'
    tifffile.imwrite(chemin, a, compression='deflate', rowsperstrip=1, photometric='rgb', maxworkers=8,
                     iccprofile=fabrique.profil('adobe'))
    return chemin


def _mediane(f, n=15):
    durees = []
    for _ in range(n):
        debut = time.perf_counter()
        f()
        durees.append((time.perf_counter() - debut) * 1000)
    return sorted(durees)[n // 2]


def test_duree_de_calcul_d_une_fenetre(gros):
    image, ecran = fichier.charger(gros), rendu.Ecran(fabrique.profil('ecran'))
    for z in (1, 4, .9, .51, .27, .1):
        k = 1 / z
        a = [k, 0, 3000 - k * 960, 0, k, 2000 - k * 540]
        ms = _mediane(lambda a=a: rendu.rendre(image, ecran, a, 1921, 1081, 119))
        print(f'rendu, zoom {z} : {ms:.1f} ms ({noyau.FILS} fils)')
        assert ms < 16, z


def test_duree_d_un_deplacement_a_l_ecran(fenetre, gros):
    w = fenetre(gros, taille=(1920, 1080))
    w.vue.zoomer(.51 / w.vue.zoom())
    sens = [1]

    def pas():
        sens[0] = -sens[0]
        w.vue.deplacer(7 * sens[0], 5 * sens[0])
        w.vue.repaint()

    ms = _mediane(pas)
    print(f'déplacement et dessin : {ms:.1f} ms')
    assert ms < 16
    w.vue.tourner(DROITE)
    w.bas.exposition.setValue(7)
    w.basculer_negatif()
    w.bas.contraste.setValue(30)
    ms = _mediane(pas)
    print(f'déplacement réglé et tourné : {ms:.1f} ms')
    assert ms < 16

    def curseur():
        sens[0] = -sens[0]
        w.bas.exposition.setValue(7 + sens[0])
        w.vue.repaint()

    ms = _mediane(curseur)
    print(f'curseur d\'exposition : {ms:.1f} ms')
    assert ms < 16


@pytest.mark.parametrize('tourne', [False, True])
@pytest.mark.parametrize('contraste', [0, 45])
def test_duree_avec_reglages(gros, contraste, tourne):
    """Négatif, gris, exposition et zones écrêtées ; la table de contraste est refaite à chaque image."""
    image, ecran = fichier.charger(gros), rendu.Ecran(fabrique.profil('ecran'))
    analyse.analyser(image)
    for z in (1, 4, .9, .51, .27, .1):
        k, tour = 1 / z, [0]
        a = [0, k, 3000 - k * 540, -k, 0, 2000 + k * 960] if tourne else [k, 0, 3000 - k * 960, 0, k, 2000 - k * 540]
        for nom, r, marques in (('tons', (.7, contraste, True, False), None),
                                ('tous', (.7, contraste, True, True), image.marques)):
            def calcul(a=a, r=r, marques=marques, tour=tour):
                tour[0] += 1
                reglages = rendu.Reglages(r[0], r[1] and r[1] + 5 * (tour[0] % 2), r[2], r[3])
                rendu.rendre(image, ecran, a, 1921, 1081, 119, reglages, marques)

            ms = _mediane(calcul)
            print(f'rendu réglé, zoom {z}, {nom}, contraste {contraste}{", tourné" if tourne else ""} : {ms:.1f} ms')
            assert ms < 16, (z, nom)


def test_duree_d_une_image_prechargee(fenetre, qtbot, gros, tmp_path):
    for nom in ('a.tif', 'b.tif'):
        os.link(gros, tmp_path / nom)
    w = fenetre(tmp_path / 'a.tif', taille=(1920, 1080))
    assert w.navigation.chargeur.en_memoire(str(tmp_path / 'b.tif'))
    debut = time.perf_counter()
    touche(w, Qt.Key_Right)
    w.vue.repaint()
    ms = (time.perf_counter() - debut) * 1000
    print(f'image préchargée : {ms:.1f} ms')
    assert w.vue.image.chemin == str(tmp_path / 'b.tif') and ms < 50


def test_duree_d_une_image_non_prechargee(fenetre, qtbot, gros, tmp_path):
    w = fenetre(taille=(1920, 1080))
    durees = []
    for k in range(3):
        chemin = tmp_path / f'{k}' / 'g.tif'
        chemin.parent.mkdir()
        os.link(gros, chemin)
        debut = time.perf_counter()
        w.ouvrir(str(chemin))
        while w.vue.image is None or w.vue.image.chemin != str(chemin):
            QApplication.processEvents()
            time.sleep(.001)
        w.vue.repaint()
        durees.append(time.perf_counter() - debut)
        attendre(qtbot, w)
    print(f'image non préchargée, disque local : {sorted(durees)[1]:.3f} s')
    assert sorted(durees)[1] < .5


def test_duree_d_ouverture_depuis_la_commande(ecrire):
    chemin = ecrire('p.jpg', fabrique.hasard(600, 800))
    code = ('import sys\n'
            'from depoli.__main__ import creer\n'
            'app, w = creer(sys.argv[1:])\n'
            'while w.vue.image is None:\n'
            '    app.processEvents()\n'
            'w.vue.repaint()\n'
            'w.navigation.chargeur.arreter()\n')
    env = dict(os.environ, PYTHONPATH=str(RACINE))
    durees = []
    for _ in range(3):
        debut = time.perf_counter()
        subprocess.run([sys.executable, '-c', code, str(chemin)], env=env, check=True, timeout=20,
                       capture_output=True)
        durees.append(time.perf_counter() - debut)
    print(f'ouverture depuis la commande : {sorted(durees)[1]:.3f} s, interpréteur compris, fermeture comprise')
    assert sorted(durees)[1] < 1


@pytest.mark.parametrize('genre', ['ptm', 'hsh'])
def test_duree_d_une_lumiere_tiree(fenetre, genre):
    """RTI de 19,6 Mpx, fenêtre 1920 x 1080 : chaque pas de lumière est rendu et dessiné."""
    n = 9 if genre == 'ptm' else 27
    plans = np.random.default_rng(0).integers(0, 256, (n, 3739, 5229), np.uint8)
    espace = 'lrgb' if genre == 'ptm' else 'rgb'
    image = rti.Rti('synthese', plans, np.full(n, .5 / 255), np.full(n, .02), genre, espace, genre, '', (0, 0), 0)
    w = fenetre(taille=(1920, 1080))
    w._vide(False)
    w.vue.montrer(image)
    QApplication.processEvents()
    assert w.vue.isVisible() and w.vue.width() > 1800
    k = [0]

    def pas():
        k[0] += 1
        w.vue.eclairer(.01 * k[0], .3)
        w.vue.repaint()
        assert w.vue._tampon is not None    # le dessin a bien calculé

    for mode in rti.RENDUS:
        w.vue.choisir_rendu(mode)
        for z in (None, .51, 1.0):
            w.vue.tout()
            if z:
                w.vue.zoomer(z / w.vue.zoom())
            ms = _mediane(pas)
            print(f'RTI {genre} {mode} zoom {z or "entière"} : {ms:.1f} ms')
            assert ms < 16, (mode, z)
