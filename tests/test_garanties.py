"""Ce qui ne doit jamais arriver : écrire hors de copie.py, modifier un original, contacter le réseau."""
import ast
import os
import re
from pathlib import Path

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre, empreinte
from PySide6.QtCore import QPoint, Qt

from depoli import compiler, copie, noyau
from depoli.interface import menus
from outils import touche


def test_seul_module_qui_ecrit():
    """Aucune ouverture en écriture ni opération sur les fichiers hors de copie.py."""
    du_systeme = {'unlink', 'remove', 'rmdir', 'mkdir', 'makedirs', 'rename', 'renames', 'replace', 'link',
                  'symlink', 'truncate', 'rmtree', 'move', 'copy', 'copy2', 'copyfile', 'copytree', 'write'}
    partout = {'write_bytes', 'write_text', 'imwrite', 'TiffWriter', 'save', 'unlink', 'mkdir', 'mkstemp',
               'NamedTemporaryFile', 'renommer_sans_remplacer'}
    trouves = []
    for source in sorted(Path(copie.__file__).parent.rglob('*.py')):
        if source.name in ('copie.py', 'compiler.py'):    # compiler.py : produit _noyau.so à côté du code
            continue
        for n in ast.walk(ast.parse(source.read_text())):
            if isinstance(n, ast.Attribute) and n.attr.startswith(('O_WRONLY', 'O_RDWR', 'O_CREAT', 'O_APPEND')):
                trouves.append((source.name, n.attr))
            if not isinstance(n, ast.Call):
                continue
            nom = getattr(n.func, 'attr', getattr(n.func, 'id', ''))
            module = getattr(getattr(n.func, 'value', None), 'id', '')
            if nom == 'save' and not n.args:    # QPainter.save
                continue
            if nom in partout or nom in du_systeme and module in ('os', 'shutil'):
                trouves.append((source.name, nom))
            if nom in ('open', 'fdopen', 'FileHandle'):
                modes = [a.value for a in [*n.args[:2], *(k.value for k in n.keywords if k.arg == 'mode')]
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if any(set(m) <= set('rwaxbt+') and set(m) & set('wax+') for m in modes):
                    trouves.append((source.name, f'open {modes}'))
    # le renommage sans remplacement de systeme.py (branche Windows) ; seul copie.py l'appelle
    assert trouves == [('systeme.py', 'rename')]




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
    source = ''.join(f.read_text() for f in (RACINE / 'depoli').rglob('*.py'))
    assert not re.search(r'^\s*(from|import)\s+(socket|urllib|http|ftplib|smtplib|requests)\b|QtNetwork', source, re.M)


def test_compilation_et_noyau_absent(tmp_path, monkeypatch):
    assert compiler.compiler(tmp_path / 'n.so').stat().st_size > 0
    assert not {'-ffast-math', '-march=native', '-Ofast'} & set(compiler.OPTIONS)
    monkeypatch.setattr(noyau, '_lib', None)
    monkeypatch.setattr(noyau, 'BIBLIOTHEQUE', tmp_path / 'absent.so')
    with pytest.raises(noyau.NoyauAbsent, match='python -m depoli.compiler'):
        noyau.bibliotheque()
