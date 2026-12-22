"""installer.sh et outils/archive.sh (E11.3, E11.5), dans un dossier personnel jetable.

Python et le module venv sont les vrais ; seul pip est remplacé : ses paquets sont ceux de l'environnement
des tests, sans réseau."""
import os
import shutil
import signal
import subprocess
import sys
import time

import faux_github as faux
import pytest
from conftest import RACINE

from depoli import miseajour

PYTHON = f'''#!/bin/sh
if [ "$1" = -m ] && [ "$2" = venv ]; then mkdir -p "$3/bin"; cp "$(dirname "$0")/python-env" "$3/bin/python"; exit; fi
exec {sys.executable} "$@"
'''
PYTHON_ENV = f'''#!/bin/sh
if [ "$1" = -m ] && [ "$2" = pip ]; then eval "${{FAUX_PIP:-true}}"; exit; fi
exec {sys.executable} "$@"
'''


class Poste:
    """Un dossier personnel jetable et une copie des sources, sans git."""

    def __init__(self, racine, nom='home'):
        self.racine = racine
        self.home = racine / nom
        self.home.mkdir()
        binaires = racine / 'bin'
        binaires.mkdir(exist_ok=True)
        for fichier, texte in (('python3', PYTHON), ('python-env', PYTHON_ENV)):
            (binaires / fichier).write_text(texte)
            (binaires / fichier).chmod(0o755)
        self.env = {'HOME': str(self.home), 'PATH': f'{binaires}:/usr/bin:/bin', 'LANG': 'C.UTF-8'}
        self.app = self.home / '.local/share/depoli'
        self.commande = self.home / '.local/bin/depoli'
        self.lanceur = self.home / '.local/share/applications/depoli.desktop'

    def sources(self, nom, version='1.0.0'):
        cible = self.racine / nom
        shutil.copytree(RACINE, cible, ignore=shutil.ignore_patterns(
            '.*', 'interne', 'tests', 'build', '__pycache__', '*.so'))
        (cible / 'depoli' / '__init__.py').write_text(f"__version__ = '{version}'\n")
        return cible

    def installer(self, sources, *options, **env):
        assert str(self.home).startswith(str(self.racine))
        return subprocess.run(['bash', str(sources / 'installer.sh'), *options], env={**self.env, **env},
                              capture_output=True, text=True, timeout=120)

    def version(self):
        """Version que lance la commande."""
        texte = self.commande.read_text().replace('-m depoli "$@"',
                                                  "-c 'import depoli; print(depoli.__version__)'")
        return subprocess.run(['sh', '-c', texte], env=self.env, capture_output=True, text=True,
                              timeout=30, check=True).stdout.strip()


def reussi(resultat):
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    return resultat.stdout


def test_e11_03_installation_et_mise_a_jour(tmp_path):
    poste = Poste(tmp_path)
    mimeapps = poste.home / '.config/mimeapps.list'
    mimeapps.parent.mkdir(parents=True)
    mimeapps.write_text('[Default Applications]\nimage/tiff=autre.desktop\n')
    s1 = poste.sources('s1')
    sortie = reussi(poste.installer(s1))
    assert f'Dépoli 1.0.0 installé dans {poste.app}' in sortie and f'{poste.commande} [fichier]' in sortie
    assert poste.version() == '1.0.0'
    assert f'Exec={poste.commande} %f\n' in poste.lanceur.read_text()    # sans guillemets
    assert (poste.home / '.local/share/icons/hicolor/48x48/apps/depoli.svg').is_file()
    env, = (poste.app / 'environnements').iterdir()

    # dépendances inchangées : même environnement, pip non relancé
    sortie = reussi(poste.installer(poste.sources('s2', '1.0.1'), FAUX_PIP='exit 1'))
    assert poste.version() == '1.0.1' and list((poste.app / 'environnements').iterdir()) == [env]
    ancienne = [v for v in (poste.app / 'versions').iterdir() if v != (poste.app / 'courante').resolve()]
    assert len(ancienne) == 1 and f'  {ancienne[0]}' in sortie    # signalée, pas effacée
    assert mimeapps.read_text() == '[Default Applications]\nimage/tiff=autre.desktop\n'

    liste = reussi(poste.installer(s1, '--retirer'))
    for chemin in (poste.app, poste.commande, poste.lanceur):
        assert f'  {chemin}\n' in liste and chemin.exists()


@pytest.mark.parametrize('panne', ['pip', 'essai', 'gcc'])
def test_e11_03_echec_l_ancienne_version_reste(tmp_path, panne):
    poste = Poste(tmp_path)
    reussi(poste.installer(poste.sources('s1')))
    s2 = poste.sources('s2', '1.0.1')
    env = {}
    if panne == 'pip':
        (s2 / 'dependances.txt').write_text((s2 / 'dependances.txt').read_text() + 'autre==1\n')
        env['FAUX_PIP'] = 'exit 1'
    elif panne == 'essai':
        (s2 / 'depoli' / '__main__.py').write_text('raise ImportError("panne")\n')
    else:
        (s2 / 'depoli' / 'noyau' / 'rendu.c').write_text('erreur')
    courante = (poste.app / 'courante').resolve()
    r = poste.installer(s2, **env)
    assert r.returncode != 0 and 'Version en place inchangée' in r.stderr
    assert (poste.app / 'courante').resolve() == courante and poste.version() == '1.0.0'


def test_e11_03_interruption(tmp_path):
    poste = Poste(tmp_path)
    reussi(poste.installer(poste.sources('s1')))
    s2 = poste.sources('s2', '1.0.1')
    (s2 / 'dependances.txt').write_text('autre==1\n')
    temoin = tmp_path / 'en-cours'
    avec = {**poste.env, 'FAUX_PIP': f'touch {temoin}; sleep 30'}
    p = subprocess.Popen(['bash', str(s2 / 'installer.sh')], env=avec, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(500):
        if temoin.exists():
            break
        time.sleep(0.02)
    r = poste.installer(s2)    # une seconde installation est refusée pendant la première
    assert r.returncode != 0 and 'déjà en cours' in r.stderr
    os.killpg(p.pid, signal.SIGKILL)
    p.wait(10)
    assert temoin.exists() and poste.version() == '1.0.0'
    reussi(poste.installer(s2))
    assert poste.version() == '1.0.1'


def test_e11_03_premiere_forme_d_installation_retrouvee(tmp_path):
    """Commande posée par la première version du script, dans un dossier choisi."""
    poste = Poste(tmp_path)
    app = tmp_path / 'app' / 'DEPOLI'
    (app / 'code').mkdir(parents=True)
    (app / 'venv').mkdir()
    (app / '.installe-par-depoli').touch()
    poste.commande.parent.mkdir(parents=True)
    poste.commande.write_text(f'#!/bin/sh\nPYTHONPATH="{app}/code" exec "{app}/venv/bin/python" -m depoli "$@"\n')
    sortie = reussi(poste.installer(poste.sources('s1')))
    assert f'installé dans {app}' in sortie and poste.version() == '1.0.0' and not poste.app.exists()
    assert f'  {app}/code' in sortie and f'  {app}/venv' in sortie
    assert f'installé dans {app}' in reussi(poste.installer(tmp_path / 's1'))    # retrouvée sous sa forme nouvelle


def test_e11_03_refus(tmp_path):
    poste = Poste(tmp_path)
    s = poste.sources('s1')
    etranger = tmp_path / 'etranger'
    etranger.mkdir()
    (etranger / 'f').write_text('x')
    r = poste.installer(s, DEPOLI_APP=str(etranger))
    assert r.returncode != 0 and 'non créé par ce script' in r.stderr
    assert [f.name for f in etranger.iterdir()] == ['f']
    poste.commande.parent.mkdir(parents=True)
    poste.commande.write_text('#!/bin/sh\necho autre\n')
    r = poste.installer(s)
    assert r.returncode != 0 and 'non posée par ce script' in r.stderr
    assert poste.commande.read_text() == '#!/bin/sh\necho autre\n' and not poste.app.exists()


def test_e11_03_manques(tmp_path):
    poste = Poste(tmp_path)
    seuls = tmp_path / 'seuls'
    seuls.mkdir()
    for outil in ('bash', 'sh', 'dirname', 'sed', 'head', 'realpath', 'ls'):
        (seuls / outil).symlink_to(shutil.which(outil))
    r = poste.installer(poste.sources('s1'), PATH=str(seuls))
    assert r.returncode != 0 and 'sudo apt install python3.12 python3.12-venv gcc' in r.stderr
    assert not poste.app.exists()


def test_e11_03_chemin_avec_espace(tmp_path):
    poste = Poste(tmp_path, 'Jo et $moi')
    reussi(poste.installer(poste.sources('s1')))
    assert poste.version() == '1.0.0'
    assert f'Exec="{tmp_path}/Jo et \\\\$moi/.local/bin/depoli" %f\n' in poste.lanceur.read_text()


def test_e11_05_archive_reproductible(tmp_path):
    poste = Poste(tmp_path)
    s = poste.sources('s1')
    sommes = [subprocess.run(['bash', str(s / 'outils' / 'archive.sh'), str(tmp_path / d)], capture_output=True,
                             text=True, check=True).stdout for d in ('a', 'b')]
    assert sommes[0] == sommes[1] and 'depoli-1.0.0.tar.gz' in sommes[0] and 'v1.0.0' in sommes[0]
    source = miseajour.deballer(tmp_path / 'a' / 'depoli-1.0.0.tar.gz', tmp_path / 'x', '1.0.0')
    assert sorted(f.name for f in source.iterdir()) == [
        'CHANGELOG.md', 'LICENSE', 'README.md', 'dependances.txt', 'depoli', 'docs', 'installer.sh', 'pyproject.toml']


def test_e11_05_de_bout_en_bout(tmp_path, monkeypatch):
    """1.0.0 installée, 1.0.1 fabriquée par archive.sh, puis mise à jour par le module avec son installer.sh."""
    poste = Poste(tmp_path)
    reussi(poste.installer(poste.sources('s1')))
    s2 = poste.sources('s2', '1.0.1')
    subprocess.run(['bash', str(s2 / 'outils' / 'archive.sh'), str(tmp_path / 'pub')], check=True,
                   capture_output=True)
    octets = (tmp_path / 'pub' / 'depoli-1.0.1.tar.gz').read_bytes()
    for cle, valeur in poste.env.items():
        monkeypatch.setenv(cle, valeur)
    for cle in ('XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'DEPOLI_APP'):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setattr('depoli.__version__', '1.0.0')
    o = faux.github(octets, '1.0.1')[0]
    miseajour.mettre_a_jour(miseajour.rechercher(o), poste.app, o=o)
    assert poste.version() == '1.0.1'
    assert 'Dépoli 1.0.1 installé' in miseajour.journal().read_text()
    assert miseajour.journal().is_relative_to(poste.home)
