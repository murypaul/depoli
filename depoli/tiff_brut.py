"""Répertoires TIFF octet par octet : lire sans rien interpréter, composer un répertoire. Aucune écriture."""
import os
import struct
from dataclasses import dataclass

from depoli.lecture.balises import TAILLES

SUBIFD = 330
SOUS_REPERTOIRES = (34665, 34853, 40965)    # EXIF, GPS, interopérabilité


class Inattendue(Exception):
    """Structure que Dépoli ne sait pas prolonger sans risque."""


@dataclass
class Structure:
    ordre: str          # '<' ou '>'
    gros: bool          # BigTIFF
    entete: bytes       # 8 octets, 16 en BigTIFF
    position: int       # du premier répertoire
    entrees: dict       # {balise: entrée brute de 12 ou 20 octets}, dans l'ordre du fichier
    suite: bytes        # position de la page suivante, telle quelle

    @property
    def champ(self):
        """Format et place, dans l'en-tête, de la position du premier répertoire."""
        return ('Q', 8) if self.gros else ('I', 4)

    def nouvel_entete(self, position):
        forme, place = self.champ
        return self.entete[:place] + struct.pack(self.ordre + forme, position)

    def valeur(self, balise):
        """(type, nombre, champ de valeur) d'une entrée."""
        forme = 'HHQ8s' if self.gros else 'HHI4s'
        return struct.unpack(self.ordre + forme, self.entrees[balise])[1:]


def _lire(fd, position, n, taille):
    if position < 0 or n < 0 or position + n > taille:
        raise Inattendue
    morceaux = []
    while n:
        lu = os.pread(fd, n, position)
        if not lu:
            raise Inattendue
        morceaux.append(lu)
        position, n = position + len(lu), n - len(lu)
    return b''.join(morceaux)


def _repertoire(fd, ordre, gros, position, taille):
    """(entrées, page suivante) du répertoire à `position`, toutes ses valeurs étant dans le fichier."""
    largeur, pas, place = (8, 20, 8) if gros else (2, 12, 4)
    total = struct.unpack(ordre + ('Q' if gros else 'H'), _lire(fd, position, largeur, taille))[0]
    if not 0 < total <= 4096:
        raise Inattendue
    table = _lire(fd, position + largeur, total * pas + place, taille)
    entrees = {}
    for k in range(total):
        brut = table[k * pas:(k + 1) * pas]
        balise, genre, nombre, valeur = struct.unpack(ordre + ('HHQ8s' if gros else 'HHI4s'), brut)
        if balise in entrees:
            raise Inattendue
        entrees[balise] = brut
        octets = TAILLES.get(genre, 0) * nombre    # type inconnu : entrée recopiée sans être comprise
        if octets > place:
            debut = struct.unpack(ordre + ('Q' if gros else 'I'), valeur)[0]
            if debut + octets > taille:    # elle désignerait ce qui va être ajouté
                raise Inattendue
    return entrees, table[total * pas:]


def lire(fd, taille):
    """Structure du fichier ouvert `fd`. Lève Inattendue."""
    tete = _lire(fd, 0, 8, taille)
    ordre = {b'II': '<', b'MM': '>'}.get(tete[:2])
    magie = ordre and struct.unpack_from(ordre + 'H', tete, 2)[0]
    if magie == 42:
        gros, entete = False, tete
        position = struct.unpack_from(ordre + 'I', tete, 4)[0]
    elif magie == 43:
        gros, entete = True, _lire(fd, 0, 16, taille)
        large, zero, position = struct.unpack_from(ordre + 'HHQ', entete, 4)
        if (large, zero) != (8, 0):
            raise Inattendue
    else:
        raise Inattendue
    if position < len(entete):
        raise Inattendue
    entrees, suite = _repertoire(fd, ordre, gros, position, taille)
    s = Structure(ordre, gros, entete, position, entrees, suite)
    a_voir, vus = [(s.entrees, b) for b in SOUS_REPERTOIRES], set()
    while a_voir:    # les valeurs d'EXIF et de GPS doivent aussi être dans le fichier
        source, balise = a_voir.pop()
        if balise not in source:
            continue
        genre, _, valeur = struct.unpack(ordre + ('HHQ8s' if gros else 'HHI4s'), source[balise])[1:]
        if genre not in (3, 4, 13, 16, 18):
            raise Inattendue
        debut = int.from_bytes(valeur[:TAILLES[genre]], 'little' if ordre == '<' else 'big')
        if debut in vus:
            continue
        vus.add(debut)
        sous, _ = _repertoire(fd, ordre, gros, debut, taille)
        a_voir += [(sous, b) for b in SOUS_REPERTOIRES]
    return s


def repertoire(ordre, gros, entrees, suite):
    """Octets d'un répertoire : entrées brutes triées par balise, puis la page suivante."""
    tete = struct.pack(ordre + ('Q' if gros else 'H'), len(entrees))
    return tete + b''.join(entrees[b] for b in sorted(entrees)) + suite


def entree(ordre, gros, balise, genre, valeurs, deposer):
    """Entrée brute d'entiers ; deposer(octets) -> position reçoit les valeurs qui n'y tiennent pas."""
    lettre = {3: 'H', 4: 'I', 16: 'Q'}[genre]
    octets = struct.pack(f'{ordre}{len(valeurs)}{lettre}', *valeurs)
    place = 8 if gros else 4
    if len(octets) > place:
        octets = struct.pack(ordre + ('Q' if gros else 'I'), deposer(octets))
    return struct.pack(ordre + ('HHQ' if gros else 'HHI'), balise, genre, len(valeurs)) + octets.ljust(place, b'\0')
