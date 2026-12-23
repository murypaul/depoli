"""Durées d'affichage et de lecture, à lancer sur une machine au repos ; affichées avec pytest -s."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from depoli import filtres, noyau, rendu
from depoli.interface.vue import COTE, RIDEAU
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


@pytest.mark.parametrize('outils', ['decorrelees', 'local', 'canal', 'decorrelees+local', 'canal+local', 'difference'])
@pytest.mark.parametrize('tourne', [False, True])
def test_duree_des_outils_d_analyse(gros, outils, tourne):
    """E9.7 : fenêtre 1920 x 1080, image 16 bits ; la différence compare l'image à elle-même.

    Le seuil porte sur le rendu pendant un mouvement ; la durée du rendu exact de l'arrêt est seulement dite."""
    image, ecran = fichier.charger(gros), rendu.Ecran(fabrique.profil('ecran'))
    mesure = filtres.Mesure() if 'decorrelees' in outils else None
    f = filtres.Filtres(couleurs=mesure, local=60 if 'local' in outils else 0, canal=1 if 'canal' in outils else None)
    durees = {}
    for z in (1, 4, .51, .27):
        k = 1 / z
        a = [0, k, 3000 - k * 540, -k, 0, 2000 + k * 960] if tourne else [k, 0, 3000 - k * 960, 0, k, 2000 - k * 540]
        if outils == 'difference':
            def calcul(vite=True, a=a):
                cote = image, a, rendu.NEUTRE, filtres.AUCUN
                rendu.differer((cote, cote), ecran, 1921, 1081, 119, 8, vite)
        else:
            def calcul(vite=True, a=a):
                rendu.rendre(image, ecran, a, 1921, 1081, 119, filtres=f, vite=vite)
        calcul(False)    # les statistiques des couleurs décorrélées se mesurent sur le rendu exact
        durees[z] = _mediane(calcul)
        arret = _mediane(lambda calcul=calcul: calcul(False))
        cas = f'{outils}, zoom {z}{", tourné" if tourne else ""}'
        print(f'{cas} : {durees[z]:.1f} ms ; exact à l\'arrêt {arret:.1f} ms')
    assert max(durees.values()) < 16, durees


def test_duree_de_la_loupe(fenetre, gros):
    w = fenetre(gros, taille=(1920, 1080))
    w.vue.contraster(60)
    w.vue.decorreler(True)
    w.vue.composer()
    w.vue.pointeur = QPointF(900, 500)
    w.vue.louper(True)
    ms = _mediane(w.vue.composer_loupe)
    print(f'loupe avec contraste local et couleurs décorrélées : {ms:.1f} ms')
    assert ms < 16


@pytest.mark.parametrize(('mode', 'horizontal'), [(COTE, False), (RIDEAU, False), (RIDEAU, True)])
def test_duree_en_comparaison(fenetre, qtbot, ecrire, mode, horizontal):
    w = fenetre(ecrire('n/a.tif', fabrique.hasard(2000, 3000, 3, np.uint16), compression=None),
                taille=(1920, 1080))
    w.comparer(str(ecrire('n/b.tif', fabrique.hasard(2400, 3200, 3, np.uint16, graine=3), compression=None)))
    attendre(qtbot, w)
    w.disposer(mode)
    v = w.vue
    v.coucher(horizontal)
    for z in (1, .51, .27):
        v.zoomer(z / v.zoom())
        sens, durees = 1, []
        for _ in range(15):
            sens = -sens
            debut = time.perf_counter()
            v.deplacer(7 * sens, 5 * sens)
            v.repaint()
            durees.append((time.perf_counter() - debut) * 1000)
        ms = sorted(durees)[7]
        print(f'comparaison {mode}, zoom {z} : {ms:.1f} ms')
        assert ms < 16, (mode, z)


def test_duree_avec_la_pipette(fenetre, gros):
    """E10.1 : zone de 101 px suivie au pointeur, mesure, L*a*b* et dessin."""
    w = fenetre(gros, taille=(1920, 1080))
    touche(w, Qt.Key_A)
    w.flottants.analyse.b_pipette.click()
    v = w.vue
    v.cote_pipette = 101
    v.un_pour_un()
    k = [0]

    def pas():
        k[0] += 1
        v.pointeur = QPointF(600 + k[0] % 50, 500)
        v._suivre()
        v.repaint()

    ms = _mediane(pas)
    print(f'pipette 101 px, mesure et dessin : {ms:.1f} ms')
    assert 'L* ' in w.flottants.analyse.releve.text() and ms < 16

    def deplacer():
        k[0] += 1
        v.deplacer(7 if k[0] % 2 else -7, 0)
        v.repaint()

    ms = _mediane(deplacer)
    print(f'déplacement avec la pipette : {ms:.1f} ms')
    assert ms < 16


def test_duree_de_la_copie_de_la_vue(fenetre, gros):
    w = fenetre(gros, taille=(1920, 1080))
    for z in (1, .27):
        w.vue.zoomer(z / w.vue.zoom())
        ms = _mediane(w.copier_vue, 5)
        print(f'copie de la vue, zoom {z} : {ms:.1f} ms')
        assert ms < 500


MOUVEMENTS = '''
import json, os, sys, time
coeurs = json.loads(sys.argv[2])
if coeurs:
    os.sched_setaffinity(0, coeurs)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication([])
from depoli import noyau
from depoli.interface.fenetre import Fenetre
from depoli.lecture import rti

w = Fenetre(profil_ecran=lambda e: None)
w.resize(1920, 1080)
w.show()
w.ouvrir(sys.argv[1])
while w.navigation.chargeur.occupe() or w.vue.image is None:
    app.processEvents()
    time.sleep(.002)
app.processEvents()
v, durees, crans = w.vue, {}, []

def mesurer(nom, pas):
    for z in (1, .51, .27):
        v.tout()
        v.zoomer(z / v.zoom())
        v.repaint()
        d = []
        for k in range(30):
            debut = time.perf_counter()
            pas(k)
            v.repaint()
            d.append((time.perf_counter() - debut) * 1000)
        durees[f'{nom}, zoom {z}'] = sorted(d)[15]
        crans.extend(e.crans[e.rang] for e in v.finesse._etats.values())
        v.affiner()
        v.repaint()

deplacer = lambda k: v.deplacer(7 if k % 2 else -7, 5 if k % 2 else -5)
mesurer('deplacement', deplacer)
mesurer('exposition et contraste', lambda k: v.regler(exposition=.7 + .1 * (k % 2), contraste=30))
v.reinitialiser()
v.contraster(60)
v.decorreler(True)
v.repaint()
mesurer('contraste local et couleurs decorrelees', deplacer)
v.reinitialiser()
plans = np.random.default_rng(0).integers(0, 256, (27, 2200, 3000), np.uint8)
v.montrer(rti.Rti('synthese', plans, np.full(27, .5 / 255), np.full(27, .02), 'hsh', 'rgb', 'hsh', '', (0, 0), 0))
lumiere = lambda k: v.eclairer(.3 + .02 * (k % 7), .3)
mesurer('RTI, lumiere', lumiere)
v.choisir_rendu('reflets')
mesurer('RTI, reflets', lumiere)
print(json.dumps({'fils': noyau.FILS, 'durees': durees, 'cran': max(crans, default=0)}))
w.close()
'''


def _deux_coeurs():
    """Deux coeurs physiques distincts parmi ceux permis."""
    pris, freres = [], set()
    for c in sorted(os.sched_getaffinity(0)):
        lus = Path(f'/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list').read_text()
        if lus not in freres:
            pris.append(c)
            freres.add(lus)
    return pris[:2]


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux')
@pytest.mark.parametrize('petit', [True, False])
def test_e14_1_durees_en_mouvement(ecrire, petit):
    """À 2 coeurs, 33 ms au plus en médiane, finesse comprise ; à pleine puissance, rien n'est allégé de plus."""
    a = fabrique.lisse(3571, 3571, 3)
    chemin = ecrire('m.tif', a, compression=None)
    fait = subprocess.run([sys.executable, '-c', MOUVEMENTS, str(chemin), json.dumps(_deux_coeurs() if petit else [])],
                          env=dict(os.environ, PYTHONPATH=str(RACINE)), capture_output=True, text=True, timeout=120)
    assert fait.returncode == 0, fait.stderr
    lu = json.loads(fait.stdout.splitlines()[-1])
    print(f'{lu["fils"]} fils, cran le plus haut {lu["cran"]}')
    for cas, ms in lu['durees'].items():
        print(f'  {cas} : {ms:.1f} ms')
    if petit:
        assert lu['fils'] == 2 and max(lu['durees'].values()) <= 33, lu['durees']
    else:
        assert lu['cran'] == 0


def test_e15_11_n1_pendant_le_prechargement(fenetre, qtbot, gros, tmp_path):
    for k in range(24):
        os.link(gros, tmp_path / f'{k:02}.tif')
    w = fenetre(taille=(1920, 1080))
    w.ouvrir(str(tmp_path / '00.tif'))
    chargeur = w.navigation.chargeur
    qtbot.waitUntil(lambda: w.vue.image is not None and w.navigation.images != [], timeout=5000)
    w.vue.zoomer(.51 / w.vue.zoom())
    durees = []
    while len(durees) < 60:
        sens = 1 if len(durees) % 2 else -1
        w.vue.deplacer(7 * sens, 5 * sens)
        debut = time.perf_counter()
        w.vue.repaint()
        durees.append((time.perf_counter() - debut) * 1000)
        QApplication.processEvents()
        time.sleep(.016)
    assert chargeur.occupe(), 'le préchargement était fini : rien de mesuré'
    ms = sorted(durees)[len(durees) // 2]
    print(f'déplacement pendant le préchargement : {ms:.1f} ms')
    assert ms < 16
