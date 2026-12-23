"""Ce qui ne doit jamais arriver : écrire hors des modules nommés, modifier un original, contacter le réseau seul."""
import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre, empreinte
from PySide6.QtCore import QPoint, Qt

from depoli import compiler, copie, noyau
from depoli.interface import menus
from outils import touche

DEPOLI = Path(copie.__file__).parent


def sources():
    """(chemin relatif à depoli/, arbre) de chaque module."""
    return [(str(f.relative_to(DEPOLI)), ast.parse(f.read_text())) for f in sorted(DEPOLI.rglob('*.py'))]


def test_seul_module_qui_ecrit():
    """copie.py écrit les fichiers neufs de l'opérateur ; acceleration.py et remplacement.py, ceux du lot 17.
    Seule autre exception, nommée : miseajour.py (téléchargement dans un dossier privé, journal, lancement de
    installer.sh)."""
    du_systeme = {'unlink', 'remove', 'rmdir', 'mkdir', 'makedirs', 'rename', 'renames', 'replace', 'link',
                  'symlink', 'truncate', 'rmtree', 'move', 'copy', 'copy2', 'copyfile', 'copytree', 'write', 'system'}
    partout = {'write_bytes', 'write_text', 'imwrite', 'TiffWriter', 'save', 'unlink', 'mkdir', 'mkstemp', 'mkdtemp',
               'NamedTemporaryFile', 'TemporaryDirectory', 'extract', 'extractall', 'rmtree', 'Popen',
               'renommer_sans_remplacer'}
    trouves = []
    for source, arbre in sources():
        if source in ('copie.py', 'compiler.py', 'acceleration.py', 'remplacement.py'):    # écrivains nommés
            continue
        for n in ast.walk(arbre):
            if isinstance(n, ast.Attribute) and n.attr.startswith(('O_WRONLY', 'O_RDWR', 'O_CREAT', 'O_APPEND')):
                trouves.append((source, n.attr))
            if not isinstance(n, ast.Call):
                continue
            nom = getattr(n.func, 'attr', getattr(n.func, 'id', ''))
            module = getattr(getattr(n.func, 'value', None), 'id', '')
            if nom == 'save' and not n.args:    # QPainter.save
                continue
            if nom in partout or nom in du_systeme and module in ('os', 'shutil') or module == 'subprocess':
                trouves.append((source, nom))
            if nom in ('open', 'fdopen', 'FileHandle'):
                modes = [a.value for a in [*n.args[:2], *(k.value for k in n.keywords if k.arg == 'mode')]
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if any(set(m) <= set('rwaxbt+') and set(m) & set('wax+') for m in modes):
                    trouves.append((source, f'open {modes}'))
    assert sorted(trouves) == [
        ('miseajour.py', 'TemporaryDirectory'), ('miseajour.py', 'extractall'), ('miseajour.py', 'mkdir'),
        ('miseajour.py', "open ['wb']"), ('miseajour.py', "open ['xb']"), ('miseajour.py', 'run'),
        # le renommage sans remplacement de systeme.py (branche Windows)
        ('systeme.py', 'rename')]


def appels(source):
    arbre = dict(sources())[source]
    return [(getattr(n.func.value, 'id', ''), n.func.attr) for n in ast.walk(arbre)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]


def test_e17_06_rien_n_est_ecrase():
    """Nulle part de renommage qui remplace ; remplacement.py ne sait ni écrire ni tronquer un fichier, et
    acceleration.py n'ouvre en écriture que son fichier provisoire."""
    for source, _ in sources():
        if source != 'miseajour.py':
            assert not {('os', 'replace'), ('os', 'truncate'), ('os', 'ftruncate'), ('shutil', 'move')} \
                & set(appels(source)), source
    assert not {n for _, n in appels('remplacement.py')} & {'write', 'pwrite', 'write_bytes', 'rmtree'}
    ouvertures = [ast.unparse(n) for n in ast.walk(dict(sources())['acceleration.py'])
                  if isinstance(n, ast.Call) and getattr(n.func, 'attr', getattr(n.func, 'id', '')) == 'open']
    ecriture = [o for o in ouvertures if 'O_RDWR' in o or 'O_WRONLY' in o or "'w" in o or "+'" in o]
    assert ecriture == ['os.open(provisoire, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 384)']


def test_fichiers_inchanges(fenetre, qtbot, ecrire):
    chemins = [ecrire('n/a.tif', fabrique.hasard(300, 300, 3, np.uint16), orientation=6),
               ecrire('n/b.jpg', fabrique.hasard(30, 30), orientation=3),
               ecrire('n/c.png', fabrique.hasard(30, 30))]
    avant = {c: empreinte(c) for c in chemins}
    contenu = sorted(chemins[0].parent.iterdir())
    w = fenetre(chemins[0])
    for cle in (Qt.Key_Right, Qt.Key_Right, Qt.Key_1, Qt.Key_Plus, Qt.Key_Delete, Qt.Key_F, Qt.Key_Escape, Qt.Key_B):
        touche(w, cle)
        attendre(qtbot, w)
    menus.menu_image(w, QPoint(5, 5)).actions()[5].trigger()
    w.close()
    assert {c: empreinte(c) for c in chemins} == avant
    assert sorted(chemins[0].parent.iterdir()) == contenu    # aucun fichier déposé près des images


def test_aucune_connexion_reseau(fenetre, ecrire):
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


def importe(arbre):
    """Noms complets des modules importés, où que ce soit dans le module."""
    noms = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            noms |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            noms |= {n.module} | {f'{n.module}.{a.name}' for a in n.names}
    return noms


def test_e11_04_le_reseau_tient_dans_la_mise_a_jour():
    """Le réseau n'est importé que par miseajour.py, appelé que par sa fenêtre, ouverte que par le menu « ? »."""
    reseau = ('socket', 'ssl', 'urllib', 'http', 'ftplib', 'smtplib', 'requests', 'asyncio', 'xmlrpc',
              'PySide6.QtNetwork', 'PySide6.QtWebEngine', 'PySide6.QtWebSockets')
    modules = sources()
    assert {s for s, a in modules if any(m == r or m.startswith(r + '.') for m in importe(a) for r in reseau)} \
        == {'miseajour.py'}
    assert {s for s, a in modules if 'depoli.miseajour' in importe(a)} == {'interface/miseajour.py'}
    assert {s for s, a in modules if 'depoli.interface.miseajour' in importe(a)} == {'interface/fenetre.py'}
    appels = {s: sum(isinstance(n, ast.Attribute) and n.attr == 'rechercher_mise_a_jour' for n in ast.walk(a))
              for s, a in modules}
    assert {s: k for s, k in appels.items() if k} == {'interface/menus.py': 1}


def test_e11_04_rien_au_demarrage(ecrire):
    """Ouverture d'une image, menu « ? » et liste des raccourcis : le code réseau n'est même pas chargé."""
    code = """import sys
from depoli.__main__ import creer
app, w = creer(sys.argv[1:])
w.haut.b_aide.click()
w.dernier_menu.actions()[0].trigger()
for _ in range(20):
    app.processEvents()
charges = [m for m in ('urllib.request', 'http.client', 'ssl', 'depoli.miseajour', 'depoli.interface.miseajour')
           if m in sys.modules]
print(charges, w.maj, [x.windowTitle() for x in app.topLevelWidgets() if x.isVisible() and x is not w
                       and x is not w.dernier_menu])
w.arreter()
"""
    chemin = ecrire('r.png', fabrique.hasard(30, 30))
    sortie = subprocess.run([sys.executable, '-c', code, str(chemin)], cwd=RACINE, capture_output=True, text=True,
                            timeout=60, check=True)
    assert sortie.stdout.strip() == '[] None []'


def test_compilation_et_noyau_absent(tmp_path, monkeypatch):
    assert compiler.compiler(tmp_path / 'n.so').stat().st_size > 0
    assert not {'-ffast-math', '-march=native', '-Ofast'} & set(compiler.OPTIONS)
    monkeypatch.setattr(noyau, '_lib', None)
    monkeypatch.setattr(noyau, 'BIBLIOTHEQUE', tmp_path / 'absent.so')
    with pytest.raises(noyau.NoyauAbsent, match='python -m depoli.compiler'):
        noyau.bibliotheque()


def test_e10_04_seul_lancement_d_application():
    """« Ouvrir avec… » est le seul autre lancement de programme : sans interpréteur, depuis bureau.py."""
    lancements = [source for source, arbre in sources() for n in ast.walk(arbre)
                  if isinstance(n, ast.Attribute) and n.attr in ('startDetached', 'startCommand', 'popen', 'Popen')]
    assert sorted(set(lancements) - {'compiler.py'}) == ['interface/bureau.py']
