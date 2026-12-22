"""Lot 14 : fils selon les coeurs permis (E14.4), préchargement et 50 Mpx sous mémoire faible (E14.5)."""
import json
import os
import subprocess
import sys

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre
from PySide6.QtCore import Qt

from depoli import noyau, systeme
from depoli.lecture import fichier
from outils import touche


@pytest.mark.parametrize(('coeurs', 'fils'), [(1, 1), (2, 2), (3, 3), (4, 4), (5, 4), (6, 4), (8, 6), (16, 12)])
def test_e14_4_nombre_de_fils(coeurs, fils):
    assert noyau.nombre_de_fils(coeurs) == fils


@pytest.mark.skipif(not hasattr(os, 'sched_setaffinity'), reason='Linux')
def test_e14_4_coeurs_permis_au_processus():
    code = ('import os\nos.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])\n'
            'from depoli import noyau\nprint(noyau.FILS)')
    lu = subprocess.run([sys.executable, '-c', code], env=dict(os.environ, PYTHONPATH=str(RACINE)), check=True,
                        capture_output=True, text=True, timeout=20).stdout
    assert int(lu) == min(len(os.sched_getaffinity(0)), 2)


def test_e14_5_memoire_faible_sans_prechargement(fenetre, qtbot, ecrire, monkeypatch):
    for k in range(4):
        chemin = ecrire(f'{k}.png', fabrique.hasard(600, 800, graine=k))
    dossier, libre = chemin.parent, [1 << 40]
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: libre[0])
    w = fenetre(dossier / '1.png')
    chargeur = w.navigation.chargeur

    def gardees():
        return [k for k in range(4) if chargeur.en_memoire(str(dossier / f'{k}.png'))]

    assert gardees() == [0, 1, 2]
    libre[0] = 600 << 20    # à peine la réserve : l'image affichée seule
    for k in (2, 3, 0):
        touche(w, Qt.Key_Right)
        attendre(qtbot, w)
        assert w.vue.image.chemin == str(dossier / f'{k}.png') and gardees() == [k]
    libre[0] = 1 << 40
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert gardees() == [0, 1, 2]


PETITE_MACHINE = '''
import json, os, sys, time
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
app = QApplication([])
from depoli import systeme
from depoli.interface.fenetre import Fenetre
from depoli.lecture import analyse

def ligne(nom):
    with open('/proc/self/status') as f:
        return next(int(l.split()[1]) * 1024 for l in f if l.startswith(nom))

depart = ligne('VmRSS')
# machine de 4 Go, bureau ouvert : 2 Go disponibles au lancement, moins ce que Dépoli prend ensuite
systeme.memoire_disponible = lambda: max((2 << 30) - (ligne('VmRSS') - depart), 0)
a, b = sys.argv[1], sys.argv[2]
w = Fenetre(profil_ecran=lambda e: None, budget=1 << 30)
w.resize(1920, 1080)
w.show()

def attendre(chemin):
    limite = time.monotonic() + 60
    while (w.navigation.chargeur.occupe() or w.navigation.analyse.occupe() or w.vue.image is None
           or w.vue.image.chemin != chemin):
        assert time.monotonic() < limite, w.vue.message
        app.processEvents()
        time.sleep(.005)
    app.processEvents()

def voir():
    v = w.vue
    for z in (1, .27):
        v.zoomer(z / v.zoom())
        v.deplacer(-9, -5)
        v.repaint()
        v.affiner()
        v.repaint()

w.ouvrir(a)
attendre(a)
v = w.vue
precharge = w.navigation.chargeur.en_memoire(b)
voir()
v.contraster(60)
v.decorreler(True)
v.ecreter(True)
analyse.analyser(v.image)
voir()
assert not v.instantane()[1]
w.comparer(a)    # l'image à côté d'elle-même
attendre(a)
voir()
v.seul()
app.sendEvent(w, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
attendre(b)
voir()
print(json.dumps({'precharge': precharge, 'pic': ligne('VmHWM'), 'taille': [v.image.largeur, v.image.hauteur]}))
w.close()
'''


@pytest.mark.skipif(sys.platform != 'linux', reason='/proc')
def test_e14_5_50_mpx_16_bits_dans_4_go(tmp_path):
    import tifffile

    y, x = np.mgrid[0:5800, 0:8700].astype(np.uint16)
    bruit = np.random.default_rng(0).integers(0, 8, x.shape, np.uint16)
    image = np.dstack([x * 7 + bruit, y * 11 + bruit, (x + y) * 4 + bruit])
    del x, y, bruit
    a, b = str(tmp_path / 'a.tif'), str(tmp_path / 'b.tif')
    tifffile.imwrite(a, image, compression='deflate', compressionargs={'level': 1}, rowsperstrip=16,
                     photometric='rgb', maxworkers=4)
    del image
    os.link(a, b)
    assert os.path.getsize(a) < fichier.LONG    # assez court pour être préchargé si la mémoire le permettait
    fait = subprocess.run([sys.executable, '-c', PETITE_MACHINE, a, b], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, PYTHONPATH=str(RACINE)))
    os.remove(a)
    os.remove(b)
    assert fait.returncode == 0, fait.stderr
    lu = json.loads(fait.stdout.splitlines()[-1])
    print(f'50 Mpx 16 bits, 2 Go disponibles : pic {lu["pic"] / 1e9:.2f} Go')
    assert lu['taille'] == [8700, 5800] and not lu['precharge']
    assert lu['pic'] < 1.6e9
