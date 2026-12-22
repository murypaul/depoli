"""Transport qui remplace HTTPS dans les tests : aucune connexion."""
import email.message
import hashlib
import io
import json
import tarfile
import urllib.request
import urllib.response

from depoli import miseajour

ARCHIVE = 'https://github.com/murypaul/depoli/releases/download/v{0}/depoli-{0}.tar.gz'
CDN = 'https://release-assets.githubusercontent.com/piece'


class Transport(urllib.request.HTTPSHandler):
    """routes : adresse vers (code, en-têtes, corps) ou exception à lever."""

    def __init__(self, routes):
        super().__init__()
        self.routes, self.demandes = routes, []

    def https_open(self, requete):
        self.demandes.append(requete)
        route = self.routes[requete.full_url]
        if isinstance(route, Exception):
            raise route
        code, entetes, corps = route
        m = email.message.Message()
        for cle, valeur in entetes.items():
            m[cle] = valeur
        flux = corps if hasattr(corps, 'read1') else io.BytesIO(corps)
        reponse = urllib.response.addinfourl(flux, m, requete.full_url, code)
        reponse.msg = ''
        return reponse


def publication(numero='1.1.0', archive=b'', notes='Notes', somme=None, **champs):
    """Réponse de releases/latest pour une version dont l'archive jointe est `archive`."""
    piece = {'name': f'depoli-{numero}.tar.gz', 'browser_download_url': ARCHIVE.format(numero), 'size': len(archive),
             'digest': 'sha256:' + hashlib.sha256(archive).hexdigest() if somme is None else somme}
    return {'tag_name': f'v{numero}', 'body': notes, 'assets': [piece], **champs}


def ouvreur(donnees, routes=None):
    """(ouvreur de miseajour, transport) : la publication `donnees`, puis les `routes`."""
    corps = donnees if isinstance(donnees, bytes) else json.dumps(donnees).encode()
    transport = Transport({miseajour.API: (200, {}, corps), **(routes or {})})
    return miseajour.ouvreur(transport), transport


def github(archive, numero='1.1.0', **champs):
    """Publication complète : l'archive est servie après la redirection de GitHub."""
    routes = {ARCHIVE.format(numero): (302, {'Location': CDN}, b''), CDN: (200, {}, archive)}
    return ouvreur(publication(numero, archive, **champs), routes)


def archive(numero='1.1.0', installateur='exit 0', membres=()):
    """Archive minimale d'une version ; `membres` : (TarInfo, contenu) ajoutés."""
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode='w:gz') as tar:
        for nom, texte in (('depoli/__init__.py', f"__version__ = '{numero}'\n"), ('installer.sh', installateur)):
            info = tarfile.TarInfo(f'depoli-{numero}/{nom}')
            info.size = len(texte.encode())
            tar.addfile(info, io.BytesIO(texte.encode()))
        for info, contenu in membres:
            tar.addfile(info, io.BytesIO(contenu) if contenu is not None else None)
    return tampon.getvalue()
