"""Mise à jour (E11.4, E11.5), sans réseau."""
import io
import random
import socket
import ssl
import tarfile
import threading
import urllib.error

import faux_github as faux
import pytest

from depoli import miseajour, textes
from depoli.lecture.erreurs import Annule


@pytest.fixture(autouse=True)
def installee_en_1_0_0(monkeypatch, tmp_path):
    monkeypatch.setattr('depoli.__version__', '1.0.0')
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'etat'))
    monkeypatch.setattr('tempfile.tempdir', str(tmp_path / 'tmp'))
    (tmp_path / 'tmp').mkdir()


@pytest.mark.parametrize(('numero', 'plus_recente'), [('1.0.0', False), ('1.0.1', True), ('1.10.0', True),
                                                      ('2.0.0', True), ('0.9.9', False)])
def test_e11_04_comparaison_des_versions(numero, plus_recente):
    o, transport = faux.ouvreur(faux.publication(numero))
    v = miseajour.rechercher(o)
    assert v.numero == numero and miseajour.plus_recente(v) == plus_recente
    requete, = transport.demandes
    assert requete.full_url == 'https://api.github.com/repos/murypaul/depoli/releases/latest'
    assert requete.get_method() == 'GET' and requete.data is None
    # rien sur la machine ni sur la version installée
    assert dict(requete.header_items()) == {'Host': 'api.github.com', 'User-agent': 'depoli',
                                            'Accept': 'application/vnd.github+json'}


def erreur(code, entetes=()):
    return (code, dict(entetes), b'{}')


@pytest.mark.parametrize(('route', 'cause'), [
    (erreur(404), textes.MAJ_AUCUNE),
    (erreur(403, {'X-RateLimit-Remaining': '0'}), textes.MAJ_LIMITE),
    (erreur(429), textes.MAJ_LIMITE),
    (erreur(500), textes.MAJ_HTTP.format(500)),
    (urllib.error.URLError(socket.gaierror(-3, 'nom')), textes.MAJ_HORS_LIGNE),
    (urllib.error.URLError(OSError(101, 'réseau')), textes.MAJ_HORS_LIGNE),
    (TimeoutError(), textes.MAJ_DELAI),
    (urllib.error.URLError(ssl.SSLCertVerificationError()), textes.MAJ_CERTIFICAT),
    ((200, {}, b'<html>'), textes.MAJ_REPONSE),
    ((200, {}, b'[]'), textes.MAJ_REPONSE),
    ((200, {}, b'{"tag_name": "nightly"}'), textes.MAJ_REPONSE),
    ((200, {}, b'[' * 200000), textes.MAJ_REPONSE),
    ((200, {}, b' ' * ((1 << 20) + 1)), textes.MAJ_REPONSE),
    ((200, {}, b'{"tag_name": "v2.0.0", "prerelease": true}'), textes.MAJ_AUCUNE),
])
def test_e11_04_causes(route, cause):
    o = miseajour.ouvreur(faux.Transport({miseajour.API: route}))
    with pytest.raises(miseajour.Echec) as e:
        miseajour.rechercher(o)
    assert str(e.value) == cause


def test_e11_04_https_verifie_seulement():
    o = miseajour.ouvreur()
    https, = o.handle_open['https']
    assert https._context.verify_mode == ssl.CERT_REQUIRED and https._context.check_hostname
    assert 'http' not in o.handle_open and 'file' not in o.handle_open and 'ftp' not in o.handle_open


def telecharger(tmp_path, octets=None, o=None, **champs):
    octets = faux.archive() if octets is None else octets
    ouvreur = o or faux.github(octets, **champs)[0]
    return miseajour.telecharger(miseajour.rechercher(ouvreur), tmp_path, o=ouvreur)


def test_e11_05_archive_controlee(tmp_path):
    octets = faux.archive()
    parts = []
    o, transport = faux.github(octets)
    chemin = miseajour.telecharger(miseajour.rechercher(o), tmp_path, parts.append, o=o)
    assert chemin.read_bytes() == octets and parts[-1] == 100
    assert [r.full_url for r in transport.demandes][-1] == faux.CDN


@pytest.mark.parametrize(('somme', 'cause'), [('', textes.MAJ_SANS_SOMME), ('md5:12', textes.MAJ_SANS_SOMME),
                                              ('sha256:' + '0' * 64, textes.MAJ_SOMME)])
def test_e11_05_somme(tmp_path, somme, cause):
    with pytest.raises(miseajour.Echec, match=cause):
        telecharger(tmp_path, somme=somme)


def test_e11_05_archive_tronquee(tmp_path):
    octets = faux.archive()
    o, transport = faux.github(octets)
    transport.routes[faux.CDN] = (200, {}, octets[:40])
    with pytest.raises(miseajour.Echec, match=textes.MAJ_INCOMPLETE):
        telecharger(tmp_path, octets, o)


def test_e11_05_archive_trop_grosse(tmp_path, monkeypatch):
    monkeypatch.setattr(miseajour, 'ARCHIVE_MAX', 100)
    with pytest.raises(miseajour.Echec, match=textes.MAJ_TROP_GROSSE):
        telecharger(tmp_path)


@pytest.mark.parametrize('ailleurs', ['https://exemple.org/a.tar.gz', 'http://github.com/a.tar.gz',
                                      'https://github.com.exemple.org/a', 'https://a@github.com/a',
                                      'https://github.com:8443/a', 'file:///etc/passwd'])
@pytest.mark.parametrize('redirection', [True, False])
def test_e11_05_hotes_de_github_seulement(tmp_path, ailleurs, redirection):
    octets = faux.archive()
    o, transport = faux.github(octets)
    if redirection:
        transport.routes[faux.ARCHIVE.format('1.1.0')] = (302, {'Location': ailleurs}, b'')
    else:
        donnees = faux.publication(archive=octets)
        donnees['assets'][0]['browser_download_url'] = ailleurs
        o, transport = faux.ouvreur(donnees)
    with pytest.raises(miseajour.Echec):
        telecharger(tmp_path, octets, o)
    assert ailleurs not in [r.full_url for r in transport.demandes]


def test_e11_05_archive_absente(tmp_path):
    o, _ = faux.ouvreur({'tag_name': 'v1.1.0', 'assets': [{'name': 'autre.tar.gz'}]})
    with pytest.raises(miseajour.Echec, match=textes.MAJ_SANS_ARCHIVE):
        miseajour.telecharger(miseajour.rechercher(o), tmp_path, o=o)


def membre(nom, genre=tarfile.REGTYPE, cible='', contenu=b'x'):
    info = tarfile.TarInfo(nom)
    info.type, info.linkname = genre, cible
    info.size = len(contenu) if genre == tarfile.REGTYPE else 0
    return info, contenu if genre == tarfile.REGTYPE else None


@pytest.mark.parametrize('piege', [
    membre('depoli-1.1.0/../dehors'), membre('../dehors'), membre('/tmp/depoli-absolu'), membre('autre/fichier'),
    membre('depoli-1.1.0/lien', tarfile.SYMTYPE, '/etc/passwd'), membre('depoli-1.1.0/lien', tarfile.SYMTYPE, 'a'),
    membre('depoli-1.1.0/dur', tarfile.LNKTYPE, 'depoli-1.1.0/installer.sh'),
    membre('depoli-1.1.0/tube', tarfile.FIFOTYPE),
])
def test_e11_05_archive_piegee(tmp_path, piege):
    (tmp_path / 'a.tar.gz').write_bytes(faux.archive(membres=[piege]))
    dossier = tmp_path / 'x' / 'y'
    dossier.mkdir(parents=True)
    with pytest.raises(miseajour.Echec, match=textes.MAJ_CONTENU):
        miseajour.deballer(tmp_path / 'a.tar.gz', dossier, '1.1.0')
    assert not list(dossier.iterdir()) and not (tmp_path / 'x' / 'dehors').exists()


@pytest.mark.parametrize('octets', [b'pas une archive', faux.archive()[:60], faux.archive('9.9.9')])
def test_e11_05_archive_illisible_ou_d_une_autre_version(tmp_path, octets):
    (tmp_path / 'a.tar.gz').write_bytes(octets)
    with pytest.raises(miseajour.Echec, match=textes.MAJ_CONTENU):
        miseajour.deballer(tmp_path / 'a.tar.gz', tmp_path / 'x', '1.1.0')


def mettre_a_jour(tmp_path, octets, **options):
    o = faux.github(octets)[0]
    miseajour.mettre_a_jour(miseajour.rechercher(o), tmp_path / 'app', o=o, **options)


def test_e11_05_installateur_lance(tmp_path, monkeypatch):
    monkeypatch.setenv('PYTHONPATH', 'ancien')
    temoin = tmp_path / 'temoin'
    suite = []
    mettre_a_jour(tmp_path, faux.archive(installateur=f'echo "$DEPOLI_APP|$PYTHONPATH" > {temoin}; echo fait'),
                  installe=lambda: suite.append(temoin.exists()))
    assert temoin.read_text() == f'{tmp_path / "app"}|\n' and suite == [False]
    assert miseajour.journal().read_text() == 'fait\n'
    assert not list((tmp_path / 'tmp').iterdir())    # téléchargement retiré


def test_e11_05_installation_qui_echoue(tmp_path):
    script = 'echo "gcc manque" >&2; echo "Version en place inchangée. Essai abandonné" >&2; exit 1'
    with pytest.raises(miseajour.Echec) as e:
        mettre_a_jour(tmp_path, faux.archive(installateur=script))
    assert str(e.value) == textes.MAJ_INSTALLATEUR.format('gcc manque', miseajour.journal())
    assert not list((tmp_path / 'tmp').iterdir())


@pytest.mark.parametrize('moment', ['avant', 'pendant'])
def test_e11_05_annulation(tmp_path, moment):
    annule = threading.Event()
    if moment == 'avant':
        annule.set()
    temoin = tmp_path / 'temoin'
    gros = faux.archive(membres=[membre('depoli-1.1.0/g', contenu=random.randbytes(300000))],
                        installateur=f'touch {temoin}')
    with pytest.raises(Annule):
        mettre_a_jour(tmp_path, gros, annule=annule, avance=lambda _: annule.set())
    assert not temoin.exists() and not list((tmp_path / 'tmp').iterdir())


class Coupe(io.BytesIO):
    def read1(self, *a):
        raise ConnectionResetError


def test_e11_05_connexion_coupee(tmp_path):
    octets = faux.archive()
    o, transport = faux.github(octets)
    transport.routes[faux.CDN] = (200, {}, Coupe())
    with pytest.raises(miseajour.Echec, match=textes.MAJ_HORS_LIGNE):
        telecharger(tmp_path, octets, o)


def test_e11_05_clone_de_developpement():
    assert miseajour.installation() is None
