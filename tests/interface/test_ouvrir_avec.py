"""E10.4 : « Ouvrir avec… ». Applications et programme fictifs, dans des dossiers XDG jetables."""
import os
import sys

import fabrique
import pytest
from conftest import empreinte

from depoli import applications, textes
from depoli.interface import bureau, menus

PIEGES = ['-rf.png', 'a b.png', 'guillemet " et \' .png', '$(touch PIEGE) ; `id`.png', 'x%f %U.png', 'é&|>.png']


@pytest.fixture
def xdg(tmp_path, monkeypatch):
    """Fabrique des .desktop ; rien du système n'est lu."""
    donnees, config = tmp_path / 'donnees', tmp_path / 'config'
    (donnees / 'applications').mkdir(parents=True)
    config.mkdir()
    (tmp_path / 'systeme').mkdir()
    (tmp_path / 'systeme' / 'mime').symlink_to('/usr/share/mime')    # la base des types, sans les applications
    for variable, valeur in (('XDG_DATA_HOME', donnees), ('XDG_DATA_DIRS', tmp_path / 'systeme'),
                             ('XDG_CONFIG_HOME', config), ('XDG_CONFIG_DIRS', tmp_path / 'vide'),
                             ('XDG_CURRENT_DESKTOP', 'X-Essai'), ('LANG', 'fr_FR.UTF-8')):
        monkeypatch.setenv(variable, str(valeur))

    def poser(identifiant, **champs):
        entree = {'Type': 'Application', 'Name': identifiant, 'Exec': 'prog %f', 'MimeType': 'image/png;'} | champs
        (donnees / 'applications' / f'{identifiant}.desktop').write_text(
            '[Desktop Entry]\n' + ''.join(f'{k}={v}\n' for k, v in entree.items() if v is not None)
            + '[Desktop Action x]\nExec=autre\n', encoding='utf-8')

    poser.config, poser.donnees = config, donnees
    return poser


def noms(types=('image/png',)):
    return [a.nom for a in applications.pour(types)]


def test_e10_04_applications_declarees_pour_le_type(xdg):
    xdg('b', Name='Beta', **{'Name[fr]': 'Bêta'})
    xdg('a', Name='Alpha')
    xdg('autre', MimeType='text/plain;')
    xdg('cachee', Hidden='true')
    xdg('discrete', NoDisplay='true')
    xdg('console', Terminal='true')
    xdg('ailleurs', OnlyShowIn='KDE;')
    xdg('exclue', NotShowIn='X-Essai;')
    xdg('absente', TryExec='/nulle/part')
    xdg('lien', Type='Link')
    xdg('depoli')
    xdg('relais', Exec='/quelque/part/depoli %f')
    assert noms() == ['Alpha', 'Bêta']


def test_e10_04_mimeapps_defaut_puis_ajouts_et_retraits(xdg):
    for nom in ('a', 'b', 'c', 'd'):
        xdg(nom)
    xdg('texte', MimeType='text/plain;')
    (xdg.config / 'mimeapps.list').write_text(
        '[Default Applications]\nimage/png=manque.desktop;c.desktop\n'
        '[Added Associations]\nimage/png=texte.desktop;\n[Removed Associations]\nimage/png=b.desktop;\n')
    avant = empreinte(xdg.config / 'mimeapps.list')
    assert noms() == ['c', 'texte', 'a', 'd']
    assert empreinte(xdg.config / 'mimeapps.list') == avant    # aucune association écrite
    assert os.listdir(xdg.config) == ['mimeapps.list']


def test_e10_04_types_parents(fenetre, xdg):
    xdg('brut', MimeType='image/x-nikon-nef;')
    xdg('tiff', MimeType='image/tiff;')
    trouvees = [a.nom for a in bureau.applications_pour('/nulle/part/a.nef')]
    assert trouvees[0] == 'brut' and 'tiff' in trouvees    # NEF dérive de TIFF pour shared-mime-info
    assert bureau.applications_pour('/nulle/part/sans_extension_connue.zzz') == []


@pytest.mark.parametrize('ligne,attendu', [
    ('prog %f', ['prog', 'F']), ('prog %U', ['prog', 'F']), ('prog', ['prog', 'F']),
    ('prog --file=%f', ['prog', '--file=F']),
    ('"/opt/a b/prog" -x "un \\\\$ deux" %F', ['/opt/a b/prog', '-x', 'un $ deux', 'F']),
    ('prog %i %c %k 100%% %f', ['prog', '--icon', 'ico', 'Nom', 'K', '100%', 'F']),
    ('flatpak run --file-forwarding org.x @@u %U @@',
     ['flatpak', 'run', '--file-forwarding', 'org.x', '@@u', 'F', '@@']),
    ('prog %d %m %f', ['prog', 'F']),
    ('sh -c "prog %f"', []),    # le nom du fichier entrerait dans un script
    ('sh -c \'prog "%f"\'', []), ('prog "non fermé', []),
])
def test_e10_04_codes_de_la_ligne_exec(xdg, ligne, attendu):
    xdg('p', Name='Nom', Icon='ico', Exec=ligne)
    entree = applications._groupes(xdg.donnees / 'applications' / 'p.desktop')['Desktop Entry']
    app = applications.Application('p.desktop', 'Nom', 'ico', 'K', applications._texte(entree['Exec']))
    mots = applications.commande(app, '/d/-n.png')
    assert mots == [m.replace('F', '/d/-n.png') if m in ('F', '--file=F') else m for m in attendu]


@pytest.mark.parametrize('nom', PIEGES)
def test_e10_04_l_original_est_transmis_tel_quel(fenetre, qtbot, ecrire, xdg, tmp_path, monkeypatch, nom):
    sortie = tmp_path / 'recu'
    programme = tmp_path / 'un programme'
    programme.write_text(f'#!{sys.executable}\nimport os, sys\n'
                         f'open({str(sortie)!r} + ".part", "w").write(repr((sys.argv[1:], '
                         f'os.environ.get("PYTHONPATH"))))\nos.rename({str(sortie)!r} + ".part", {str(sortie)!r})\n')
    programme.chmod(0o755)
    xdg('essai', Name='Essai & co', Exec=f'"{programme}" %f')
    chemin = ecrire(f'm/{nom}', fabrique.hasard(10, 10))
    monkeypatch.chdir(tmp_path / 'm')
    racine = os.path.dirname(os.path.dirname(applications.__file__))
    monkeypatch.setenv('PYTHONPATH', racine)
    w = fenetre(chemin)
    action = menus.menu_applications(w, str(chemin)).actions()[0]
    assert action.text() == 'Essai && co'
    action.trigger()
    qtbot.waitUntil(sortie.exists, timeout=5000)
    assert sortie.read_text() == repr(([str(chemin)], None))
    assert not (tmp_path / 'm' / 'PIEGE').exists()


def test_e10_04_menu_application_absente_et_liste_vide(fenetre, ecrire, xdg):
    chemin = ecrire('a.png', fabrique.hasard(10, 10))
    w = fenetre(chemin)
    entrees = [x.text() for x in menus.menu_image(w, w.vue.rect().center()).actions()]
    assert textes.OUVRIR_AVEC in entrees
    vide = menus.menu_applications(w, str(chemin)).actions()
    assert [(a.text(), a.isEnabled()) for a in vide] == [(textes.AUCUNE_APPLICATION, False)]
    xdg('fantome', Name='Fantôme', Exec='/nulle/part/fantome %f')
    menus.menu_applications(w, str(chemin)).actions()[0].trigger()
    assert w.flottants.avis.isVisible()
    assert w.flottants.avis.texte.text() == textes.APPLICATION_ECHEC.format('Fantôme')
