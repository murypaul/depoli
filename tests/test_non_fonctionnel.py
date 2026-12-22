"""N1 à N4, N6, N7, N9. Durées mesurées sur cette machine (i7-10700), affichées avec pytest -s."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import fabrique
import numpy as np
import pytest
from conftest import attendre, empreinte
from outils import touche
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from depoli import analyse, compiler, lecture, noyau, rendu, rti
from depoli.vue import DROITE

RACINE = Path(__file__).parent.parent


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


def test_n01_calcul_d_une_fenetre(gros):
    image, ecran = lecture.charger(gros), rendu.Ecran(fabrique.profil('ecran'))
    for z in (1, 4, .9, .51, .27, .1):
        k = 1 / z
        a = [k, 0, 3000 - k * 960, 0, k, 2000 - k * 540]
        ms = _mediane(lambda a=a: rendu.rendre(image, ecran, a, 1921, 1081, 119))
        print(f'N1 zoom {z} : {ms:.1f} ms ({noyau.FILS} fils)')
        assert ms < 16, z


def test_n01_deplacement_a_l_ecran(fenetre, gros):
    w = fenetre(gros, taille=(1920, 1080))
    w.vue.zoomer(.51 / w.vue.zoom())
    sens = [1]

    def pas():
        sens[0] = -sens[0]
        w.vue.deplacer(7 * sens[0], 5 * sens[0])
        w.vue.repaint()

    ms = _mediane(pas)
    print(f'N1 déplacement et dessin : {ms:.1f} ms')
    assert ms < 16
    w.vue.tourner(DROITE)
    w.exposition.setValue(7)
    w.basculer_negatif()
    w.contraste.setValue(30)
    ms = _mediane(pas)
    print(f'N1 déplacement réglé et tourné : {ms:.1f} ms')
    assert ms < 16

    def curseur():
        sens[0] = -sens[0]
        w.exposition.setValue(7 + sens[0])
        w.vue.repaint()

    ms = _mediane(curseur)
    print(f'N1 curseur d\'exposition : {ms:.1f} ms')
    assert ms < 16


@pytest.mark.parametrize('tourne', [False, True])
@pytest.mark.parametrize('contraste', [0, 45])
def test_n01_avec_reglages(gros, contraste, tourne):
    """Négatif, gris, exposition et zones écrêtées ; la table de contraste est refaite à chaque image."""
    image, ecran = lecture.charger(gros), rendu.Ecran(fabrique.profil('ecran'))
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
            print(f'N1 zoom {z}, {nom}, contraste {contraste}{", tourné" if tourne else ""} : {ms:.1f} ms')
            assert ms < 16, (z, nom)


def test_n02_image_prechargee(fenetre, qtbot, gros, tmp_path):
    for nom in ('a.tif', 'b.tif'):
        os.link(gros, tmp_path / nom)
    w = fenetre(tmp_path / 'a.tif', taille=(1920, 1080))
    assert w.chargeur.en_memoire(str(tmp_path / 'b.tif'))
    debut = time.perf_counter()
    touche(w, Qt.Key_Right)
    w.vue.repaint()
    ms = (time.perf_counter() - debut) * 1000
    print(f'N2 : {ms:.1f} ms')
    assert w.vue.image.chemin == str(tmp_path / 'b.tif') and ms < 50


def test_n03_non_prechargee_en_local(fenetre, qtbot, gros, tmp_path):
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
    print(f'N3 local : {sorted(durees)[1]:.3f} s')
    assert sorted(durees)[1] < .5


def test_n04_fenetre_depuis_la_commande(ecrire):
    chemin = ecrire('p.jpg', fabrique.hasard(600, 800))
    code = ('import sys\n'
            'from depoli.__main__ import creer\n'
            'app, w = creer(sys.argv[1:])\n'
            'while w.vue.image is None:\n'
            '    app.processEvents()\n'
            'w.vue.repaint()\n'
            'w.chargeur.arreter()\n')
    env = dict(os.environ, PYTHONPATH=str(RACINE))
    durees = []
    for _ in range(3):
        debut = time.perf_counter()
        subprocess.run([sys.executable, '-c', code, str(chemin)], env=env, check=True, timeout=20,
                       capture_output=True)
        durees.append(time.perf_counter() - debut)
    print(f'N4 : {sorted(durees)[1]:.3f} s, interpréteur compris, fermeture comprise')
    assert sorted(durees)[1] < 1


def test_n06_fichiers_inchanges(fenetre, qtbot, ecrire):
    chemins = [ecrire('n/a.tif', fabrique.hasard(300, 300, 3, np.uint16), orientation=6),
               ecrire('n/b.jpg', fabrique.hasard(30, 30), orientation=3),
               ecrire('n/c.png', fabrique.hasard(30, 30))]
    avant = {c: empreinte(c) for c in chemins}
    contenu = sorted(chemins[0].parent.iterdir())
    w = fenetre(chemins[0])
    for cle in (Qt.Key_Right, Qt.Key_Right, Qt.Key_1, Qt.Key_Plus, Qt.Key_Delete, Qt.Key_F, Qt.Key_Escape, Qt.Key_B):
        touche(w, cle)
        attendre(qtbot, w)
    w.menu_image(QPoint(5, 5)).actions()[5].trigger()
    w.close()
    assert {c: empreinte(c) for c in chemins} == avant
    assert sorted(chemins[0].parent.iterdir()) == contenu    # aucun fichier déposé près des images


def test_n07_aucune_connexion_reseau(fenetre, ecrire):
    fenetre(ecrire('r.png', fabrique.hasard(30, 30)))
    inodes = set()
    for descripteur in Path('/proc/self/fd').iterdir():
        try:
            trouve = re.match(r'socket:\[(\d+)\]', os.readlink(descripteur))
        except OSError:
            continue
        if trouve:
            inodes.add(trouve[1])
    for table in ('tcp', 'tcp6', 'udp', 'udp6', 'raw'):
        lignes = Path(f'/proc/self/net/{table}').read_text().splitlines()[1:]
        assert not inodes & {ligne.split()[9] for ligne in lignes}, table
    source = ''.join(f.read_text() for f in (RACINE / 'depoli').glob('*.py'))
    assert not re.search(r'^\s*(from|import)\s+(socket|urllib|http|ftplib|smtplib|requests)\b|QtNetwork', source, re.M)


def test_n09_compilation_et_noyau_absent(tmp_path, monkeypatch):
    assert compiler.compiler(tmp_path / 'n.so').stat().st_size > 0
    assert not {'-ffast-math', '-march=native', '-Ofast'} & set(compiler.OPTIONS)
    monkeypatch.setattr(noyau, '_lib', None)
    monkeypatch.setattr(noyau, 'BIBLIOTHEQUE', tmp_path / 'absent.so')
    with pytest.raises(noyau.NoyauAbsent, match='python -m depoli.compiler'):
        noyau.bibliotheque()


@pytest.mark.parametrize('genre', ['ptm', 'hsh'])
def test_e8_05_n01_lumiere_tiree(fenetre, genre):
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
            print(f'N1 RTI {genre} {mode} zoom {z or "entière"} : {ms:.1f} ms')
            assert ms < 16, (mode, z)
