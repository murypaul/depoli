"""Mise à jour : le seul module qui contacte le réseau.

Appelé seulement par « Rechercher une mise à jour… ». Interroge la dernière version publiée sur GitHub,
télécharge son archive, la contrôle et lance son installer.sh."""
import hashlib
import json
import os
import re
import socket
import ssl
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import depoli
from depoli import textes
from depoli.lecture.erreurs import Annule

PAGE = 'https://github.com/murypaul/depoli'
API = 'https://api.github.com/repos/murypaul/depoli/releases/latest'
HOTES = frozenset({'api.github.com', 'github.com', 'objects.githubusercontent.com',
                   'release-assets.githubusercontent.com'})
ARCHIVE = 'depoli-{}.tar.gz'
DELAI, DELAI_ARCHIVE = 10, 30    # s
REPONSE_MAX = 1 << 20
ARCHIVE_MAX = 20 << 20
DEPLIE_MAX = 100 << 20
FICHIERS_MAX = 2000
NOTES_MAX = 20000
BLOC = 1 << 16


class Echec(Exception):
    """Cause courte, affichable."""


@dataclass(frozen=True)
class Version:
    numero: str
    notes: str
    archive: str = ''    # adresse de l'archive jointe, ou '' si elle manque
    somme: str = ''      # SHA-256 donné par GitHub, ou ''
    taille: int = 0

    @property
    def page(self):
        return f'{PAGE}/releases/tag/v{self.numero}'


def nombres(numero):
    """'1.10.0' ou 'v1.10.0' vers (1, 10, 0), ou None."""
    m = re.fullmatch(r'v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})', numero)
    return tuple(map(int, m.groups())) if m else None


def plus_recente(version):
    return nombres(version.numero) > nombres(depoli.__version__)


def installation():
    """Dossier de l'installation d'où Dépoli est lancé, ou None (clone de développement)."""
    try:
        return Path((Path(depoli.__file__).resolve().parent.parent / 'INSTALLATION').read_text().rstrip('\n'))
    except OSError:
        return None


def journal():
    etat = os.environ.get('XDG_STATE_HOME') or os.path.expanduser('~/.local/state')
    return Path(etat) / 'depoli' / 'mise-a-jour.log'


def _exiger(adresse):
    a = urlsplit(adresse)
    if a.scheme != 'https' or a.hostname not in HOTES or a.netloc.lower() != a.hostname:
        raise Echec(textes.MAJ_ADRESSE.format(a.hostname or a.scheme))


class _Redirections(urllib.request.HTTPRedirectHandler):
    """Chaque saut reste en HTTPS, sur un hôte de GitHub."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _exiger(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ouvreur(https=None):
    """HTTPS seulement, certificats vérifiés. https : transport injecté par les tests."""
    o = urllib.request.OpenerDirector()
    o.addheaders = []
    for gestionnaire in (urllib.request.ProxyHandler(),
                         https or urllib.request.HTTPSHandler(context=ssl.create_default_context()),
                         _Redirections(), urllib.request.HTTPDefaultErrorHandler(),
                         urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        o.add_handler(gestionnaire)
    return o


def _cause(e):
    """Cause courte d'une erreur de réseau."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 429 or (e.code == 403 and e.headers.get('X-RateLimit-Remaining') == '0'):
            return textes.MAJ_LIMITE
        return textes.MAJ_HTTP.format(e.code)
    raison = e.reason if isinstance(e, urllib.error.URLError) else e
    if isinstance(raison, TimeoutError):
        return textes.MAJ_DELAI
    if isinstance(raison, ssl.SSLCertVerificationError):
        return textes.MAJ_CERTIFICAT
    if isinstance(raison, socket.gaierror | ConnectionError) or getattr(raison, 'errno', None) in (101, 113):
        return textes.MAJ_HORS_LIGNE
    return textes.MAJ_INJOIGNABLE


def _demander(o, adresse, accepte, delai):
    _exiger(adresse)
    requete = urllib.request.Request(adresse, headers={'User-Agent': 'depoli', 'Accept': accepte})
    return (o or ouvreur()).open(requete, timeout=delai)


def rechercher(o=None):
    """Dernière version publiée. Lève Echec."""
    try:
        with _demander(o, API, 'application/vnd.github+json', DELAI) as reponse:
            fin, octets = time.monotonic() + DELAI, bytearray()
            while bloc := reponse.read1(BLOC):
                octets += bloc
                if len(octets) > REPONSE_MAX:
                    raise Echec(textes.MAJ_REPONSE)
                if time.monotonic() > fin:
                    raise Echec(textes.MAJ_DELAI)
    except urllib.error.HTTPError as e:
        raise Echec(textes.MAJ_AUCUNE if e.code == 404 else _cause(e)) from e
    except (OSError, HTTPException, ValueError) as e:
        raise Echec(_cause(e)) from e
    try:
        donnees = json.loads(bytes(octets))
        if donnees.get('draft') or donnees.get('prerelease'):
            raise Echec(textes.MAJ_AUCUNE)
        etiquette = donnees['tag_name']
        if not nombres(etiquette):
            raise Echec(textes.MAJ_REPONSE)
        numero = etiquette.removeprefix('v')
        notes = str(donnees.get('body') or '')[:NOTES_MAX]
        for piece in donnees.get('assets') or ():
            if piece.get('name') == ARCHIVE.format(numero):
                empreinte = re.fullmatch(r'sha256:([0-9a-fA-F]{64})', str(piece.get('digest') or ''))
                return Version(numero, notes, str(piece['browser_download_url']),
                               empreinte[1].lower() if empreinte else '', int(piece.get('size') or 0))
        return Version(numero, notes)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        raise Echec(textes.MAJ_REPONSE) from e


def _verifier(annule):
    if annule is not None and annule.is_set():
        raise Annule


def telecharger(version, dossier, avance=None, annule=None, o=None):
    """Archive de la version dans `dossier`, somme contrôlée. Lève Echec ou Annule."""
    if not version.archive:
        raise Echec(textes.MAJ_SANS_ARCHIVE)
    if not version.somme:
        raise Echec(textes.MAJ_SANS_SOMME)
    if version.taille > ARCHIVE_MAX:
        raise Echec(textes.MAJ_TROP_GROSSE)
    chemin = Path(dossier) / ARCHIVE.format(version.numero)
    somme, recu = hashlib.sha256(), 0
    try:
        _verifier(annule)
        with _demander(o, version.archive, 'application/octet-stream', DELAI_ARCHIVE) as reponse, \
                open(chemin, 'xb') as f:
            total = version.taille or int(reponse.headers.get('Content-Length') or 0)
            while bloc := reponse.read1(BLOC):
                _verifier(annule)
                recu += len(bloc)
                if recu > ARCHIVE_MAX:
                    raise Echec(textes.MAJ_TROP_GROSSE)
                somme.update(bloc)
                f.write(bloc)
                if avance and total:
                    avance(min(recu * 100 // total, 100))
    except (OSError, HTTPException, ValueError) as e:
        _verifier(annule)
        raise Echec(_cause(e)) from e
    if version.taille and recu != version.taille:
        raise Echec(textes.MAJ_INCOMPLETE)
    if somme.hexdigest() != version.somme:
        raise Echec(textes.MAJ_SOMME)
    return chemin


def deballer(archive, dossier, numero):
    """Extrait l'archive dans `dossier`, neuf ; rend le dossier des sources."""
    racine = f'depoli-{numero}'
    try:
        with tarfile.open(archive, 'r:gz') as tar:
            membres, taille = [], 0
            for m in tar:
                chemin = PurePosixPath(m.name)
                if (not (m.isfile() or m.isdir()) or chemin.is_absolute() or '..' in chemin.parts
                        or chemin.parts[:1] != (racine,)):
                    raise Echec(textes.MAJ_CONTENU)
                membres.append(m)
                taille += m.size
                if len(membres) > FICHIERS_MAX or taille > DEPLIE_MAX:
                    raise Echec(textes.MAJ_CONTENU)
            tar.extractall(dossier, members=membres, filter='data')
        source = Path(dossier) / racine
        annonce = f"__version__ = '{numero}'"
        if annonce not in (source / 'depoli' / '__init__.py').read_text() or not (source / 'installer.sh').is_file():
            raise Echec(textes.MAJ_CONTENU)
    except (tarfile.TarError, OSError, EOFError, ValueError) as e:
        raise Echec(textes.MAJ_CONTENU) from e
    return source


def installer(source, app):
    """Lance l'installer.sh de l'archive sur `app` ; sa sortie va dans le journal."""
    env = {cle: v for cle, v in os.environ.items() if cle not in ('PYTHONPATH', 'PYTHONHOME', 'QT_QPA_PLATFORM')}
    env['DEPOLI_APP'] = str(app)
    sortie = journal()
    try:
        sortie.parent.mkdir(parents=True, exist_ok=True)
        with open(sortie, 'wb') as f:
            code = subprocess.run(['bash', str(source / 'installer.sh')], cwd=source, env=env, stdin=subprocess.DEVNULL,
                                  stdout=f, stderr=subprocess.STDOUT, start_new_session=True).returncode
        lignes = [x for x in sortie.read_text(errors='replace').splitlines() if x.strip()]
    except OSError as e:
        raise Echec(e.strerror or str(e)) from e
    if code:
        # la dernière ligne signale l'essai abandonné ; la cause est juste avant
        utiles = [x for x in lignes if not x.startswith('Version en place')] or [f'code {code}']
        raise Echec(textes.MAJ_INSTALLATEUR.format(utiles[-1][:200], sortie))


def mettre_a_jour(version, app, avance=None, installe=None, annule=None, o=None):
    """Télécharge, contrôle, installe. `installe` est appelé quand l'annulation n'est plus possible."""
    try:
        with tempfile.TemporaryDirectory(prefix='depoli-maj-', ignore_cleanup_errors=True) as dossier:
            archive = telecharger(version, dossier, avance, annule, o)
            source = deballer(archive, dossier, version.numero)
            _verifier(annule)
            if installe:
                installe()
            installer(source, app)
    except OSError as e:
        raise Echec(e.strerror or str(e)) from e
