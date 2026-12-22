import os
import subprocess
import sys
from pathlib import Path

import fabrique

ICI = Path(__file__).parent


def test_e1_09_e3_03_un_pour_un_aux_quatre_echelles(ecrire):
    chemin = ecrire('c.tif', fabrique.coordonnees(1700, 2100))
    second = ecrire('d.tif', fabrique.coordonnees(1201, 1601))    # autre taille, largeur impaire
    essais = {}
    for facteur in ('1', '1.25', '1.5', '2'):
        env = dict(os.environ, QT_SCALE_FACTOR=facteur, PYTHONPATH=f'{ICI.parent}{os.pathsep}{ICI}')
        essais[facteur] = subprocess.Popen([sys.executable, str(ICI / 'echelle.py'), str(chemin), str(second)], env=env,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for facteur, p in essais.items():
        sortie = p.communicate(timeout=60)[0]
        assert p.returncode == 0, f'facteur {facteur} :\n{sortie}'
        assert f'ok {float(facteur)} ' in sortie, sortie
