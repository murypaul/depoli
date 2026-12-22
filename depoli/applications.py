"""Applications du bureau qui ouvrent un type de fichier, et leur lancement : fichiers .desktop et mimeapps.list
(freedesktop). Lecture seule ; aucune association n'est écrite. Aucun interpréteur de commandes : la ligne Exec
est découpée ici, puis le fichier y est placé comme argument entier."""
import os
import re
import shutil
from dataclasses import dataclass

SOI = 'depoli'
_ENTIER = ('%f', '%F', '%u', '%U')
_COLLE = re.compile(r'(--?[\w.-]+=)%[fFuU]')    # --file=%f : seule forme admise à l'intérieur d'un argument
# un morceau d'argument : entre guillemets, entre apostrophes, échappé, ou nu ; puis les blancs, qui séparent
_MORCEAU = re.compile(r'"((?:\\.|[^"\\])*)"|\'([^\']*)\'|\\(.)|([^\s"\'\\]+)|(\s+)', re.DOTALL)
_ECHAPPES = {'s': ' ', 'n': '\n', 't': '\t', 'r': '\r', '\\': '\\'}


@dataclass(frozen=True)
class Application:
    identifiant: str    # 'org.exemple.Visionneuse.desktop'
    nom: str
    icone: str
    fichier: str        # chemin du .desktop
    exec: str
    dossier: str = ''   # dossier de travail demandé (Path=)


def _chemins(variable, defaut):
    return [d for d in (os.environ.get(variable) or defaut).split(':') if os.path.isabs(d)]


def _personnel(variable, defaut):
    d = os.environ.get(variable, '')
    return d if os.path.isabs(d) else os.path.expanduser(defaut)


def dossiers_donnees():
    return [_personnel('XDG_DATA_HOME', '~/.local/share'),
            *_chemins('XDG_DATA_DIRS', '/usr/local/share:/usr/share')]


def _groupes(chemin):
    """{groupe : {clé : valeur brute}} d'un fichier au format des .desktop ; {} s'il est illisible."""
    groupes, courant = {}, None
    try:
        with open(chemin, encoding='utf-8', errors='replace') as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne.startswith('[') and ligne.endswith(']'):
                    courant = groupes.setdefault(ligne[1:-1], {})
                elif courant is not None and '=' in ligne and not ligne.startswith('#'):
                    cle, valeur = ligne.split('=', 1)
                    courant.setdefault(cle.strip(), valeur.strip())
    except OSError:
        pass
    return groupes


def _texte(valeur):
    return re.sub(r'\\(.)', lambda m: _ECHAPPES.get(m[1], m[0]), valeur)


def _liste(valeur):
    return [v for v in valeur.split(';') if v]


def _fichiers():
    """{identifiant : chemin} des .desktop ; le premier dossier l'emporte."""
    trouves = {}
    for donnees in dossiers_donnees():
        racine = os.path.join(donnees, 'applications')
        for dossier, sous, noms in os.walk(racine):
            sous.sort()
            for n in sorted(noms):
                if n.endswith('.desktop'):
                    chemin = os.path.join(dossier, n)
                    trouves.setdefault(os.path.relpath(chemin, racine).replace(os.sep, '-'), chemin)
    return trouves


def _listes_mime():
    """Les mimeapps.list, du plus au moins prioritaire."""
    dossiers = [_personnel('XDG_CONFIG_HOME', '~/.config'), *_chemins('XDG_CONFIG_DIRS', '/etc/xdg'),
                *(os.path.join(d, 'applications') for d in dossiers_donnees())]
    bureaux = [b.lower() for b in os.environ.get('XDG_CURRENT_DESKTOP', '').split(':') if b]
    noms = [*(f'{b}-mimeapps.list' for b in bureaux), 'mimeapps.list']
    return [_groupes(os.path.join(d, n)) for d in dossiers for n in noms]


def _nom(entree):
    langue = os.environ.get('LC_ALL') or os.environ.get('LC_MESSAGES') or os.environ.get('LANG') or ''
    langue = langue.split('.')[0].split('@')[0]
    for cle in (f'Name[{langue}]', f'Name[{langue.split("_")[0]}]', 'Name'):
        if entree.get(cle):
            return _texte(entree[cle])
    return ''


def _application(identifiant, fichier):
    """(Application, types déclarés), ou None si l'entrée n'est pas à proposer."""
    entree = _groupes(fichier).get('Desktop Entry', {})
    bureaux = set(os.environ.get('XDG_CURRENT_DESKTOP', '').split(':'))
    seuls = _liste(entree.get('OnlyShowIn', ''))
    essai = _texte(entree.get('TryExec', ''))
    # Terminal=true : il faudrait choisir un terminal, et lui passer la commande sans interpréteur
    if (entree.get('Type') != 'Application' or not entree.get('Exec')
            or any(entree.get(cle) == 'true' for cle in ('Hidden', 'NoDisplay', 'Terminal'))
            or seuls and not bureaux & set(seuls) or bureaux & set(_liste(entree.get('NotShowIn', '')))
            or essai and not shutil.which(essai) or not _nom(entree)):
        return None
    app = Application(identifiant, _nom(entree), _texte(entree.get('Icon', '')), fichier, _texte(entree['Exec']),
                      _texte(entree.get('Path', '')))
    mots = commande(app, '/x')
    if not mots or os.path.basename(mots[0]) == SOI or identifiant == f'{SOI}.desktop':
        return None
    return app, _liste(entree.get('MimeType', ''))


def pour(types):
    """Applications pour un fichier de ces types (le sien d'abord, puis ceux dont il dérive) : l'application par
    défaut, puis les associations ajoutées, puis celles qui le déclarent, par nom."""
    fichiers, listes, faites, lues = _fichiers(), _listes_mime(), {}, {}

    def lire(identifiant):
        if identifiant not in lues:
            chemin = fichiers.get(identifiant)
            lues[identifiant] = chemin and _application(identifiant, chemin)
        return lues[identifiant]

    declarees = [a for a in map(lire, fichiers) if a]
    for type_ in types:
        retirees, ajoutees = set(), []
        for liste in listes:
            ajoutees += [i for i in _liste(liste.get('Added Associations', {}).get(type_, '')) if i not in retirees]
            retirees |= set(_liste(liste.get('Removed Associations', {}).get(type_, '')))
        defaut = next((i for liste in listes
                       for i in _liste(liste.get('Default Applications', {}).get(type_, '')) if lire(i)), None)
        siennes = sorted((a for a, types_ in declarees if type_ in types_ and a.identifiant not in retirees),
                         key=lambda a: a.nom.casefold())
        nommees = [lire(i)[0] for i in (defaut, *ajoutees) if i and lire(i)]
        for app in (*nommees, *siennes):
            faites.setdefault(app.identifiant, app)
    return list(faites.values())


def _decouper(ligne):
    """Arguments d'une ligne Exec, comme le bureau les découpe ; None si un guillemet n'est pas fermé."""
    mots, mot, lu = [], None, 0
    while lu < len(ligne):
        m = _MORCEAU.match(ligne, lu)
        if m is None:
            return None
        lu = m.end()
        doubles, simples, echappe, nu, blanc = m.groups()
        if blanc is not None:
            if mot is not None:
                mots.append(mot)
            mot = None
            continue
        if doubles is not None:
            doubles = re.sub(r'\\(["`$\\])', r'\1', doubles)
        mot = (mot or '') + next(v for v in (doubles, simples, echappe, nu) if v is not None)
    return mots if mot is None else [*mots, mot]


def commande(app, chemin):
    """Arguments à exécuter pour ouvrir `chemin`, ou [] si la ligne Exec ne le permet pas sans risque.

    Le fichier est un argument entier, en chemin absolu : ni ses espaces, ni ses guillemets, ni un tiret en
    tête ne sont interprétés."""
    chemin = os.path.abspath(chemin)
    mots = _decouper(app.exec)
    if mots is None:
        return []
    codes = {'%': '%', 'c': app.nom, 'k': app.fichier}    # les autres codes sont abandonnés
    arguments, place = [], False
    for mot in mots:
        if mot in _ENTIER:
            arguments.append(chemin)
            place = True
        elif mot == '%i':
            arguments += ['--icon', app.icone] if app.icone else []
        elif colle := _COLLE.fullmatch(mot):
            arguments.append(colle[1] + chemin)
            place = True
        else:
            if re.search(r'(?<!%)(%%)*%[fFuU]', mot):    # au milieu d'un argument : peut-être un script
                return []
            mot = re.sub(r'%(.)', lambda m: codes.get(m[1], ''), mot)
            if mot:
                arguments.append(mot)
    if arguments and not place:
        arguments.append(chemin)
    return arguments


def environnement(environ, code):
    """Environnement de l'application lancée : sans le code de Dépoli dans PYTHONPATH."""
    env = dict(environ)
    reste = [d for d in env.pop('PYTHONPATH', '').split(os.pathsep) if d and os.path.realpath(d) != code]
    if reste:
        env['PYTHONPATH'] = os.pathsep.join(reste)
    return env
