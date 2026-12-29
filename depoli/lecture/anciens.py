"""TGA, PCX, PNM (PBM, PGM, PPM) et ICO. Mêmes sorties que formats.decoder."""
import io
import os
import struct

import numpy as np
from PIL import Image

from depoli import textes
from depoli.lecture import memoire
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.lecture.origine import Origine

_PIED_TGA = b'TRUEVISION-XFILE.\0'
_BLANCS = b' \t\r\n\x0b\x0c'


def reconnaitre(donnees, chemin):
    tete = bytes(donnees[:4])
    if tete[:1] == b'P' and tete[1:2] in (b'1', b'2', b'3', b'4', b'5', b'6') and tete[2:3] in (b' ', b'\t',
                                                                                              b'\r', b'\n'):
        return 'pnm'
    if tete == b'\0\0\1\0':
        return 'ico'
    if tete[:1] == b'\x0a' and tete[1:2] in (b'\0', b'\2', b'\3', b'\4', b'\5') and tete[2:3] == b'\1':
        return 'pcx'
    if bytes(donnees[-18:]) == _PIED_TGA or os.path.splitext(chemin)[1].lower() == '.tga':
        return 'tga'
    return None


def _defectueux(cause=textes.DONNEES):
    return Illisible(textes.DEFECTUEUX.format(cause))


def _tableau(a):
    return np.ascontiguousarray(a[:, :, None] if a.ndim == 2 else a)


def _mot(donnees, i):
    """(mot suivant d'un en-tête PNM, position après lui) ; les commentaires sont passés."""
    while i < len(donnees) and (donnees[i] in _BLANCS or donnees[i] == 35):
        if donnees[i] == 35:
            while i < len(donnees) and donnees[i] not in b'\r\n':
                i += 1
        else:
            i += 1
    j = i
    while j < len(donnees) and donnees[j] not in _BLANCS and donnees[j] != 35:
        j += 1
    return bytes(donnees[i:j]), j


def _pnm(donnees, annule):
    genre = int(chr(donnees[1]))
    texte, bit, canaux = genre <= 3, genre in (1, 4), 3 if genre in (3, 6) else 1
    nombres, i = [], 2
    for _ in range(2 if bit else 3):
        mot, i = _mot(donnees, i)
        if not mot.isdigit() or len(mot) > 9:
            raise _defectueux('en-tête')
        nombres.append(int(mot))
    largeur, hauteur, maxi = nombres if not bit else (*nombres, 1)
    if not largeur or not hauteur or not 0 < maxi < 65536:
        raise _defectueux('en-tête')
    total, octets = largeur * hauteur * canaux, 2 if maxi > 255 else 1
    i += 1    # un seul blanc avant les valeurs binaires
    minimum = total if texte else (largeur + 7) // 8 * hauteur if bit else total * octets
    if len(donnees) - i < (minimum if not texte or bit else 2 * minimum - 1):
        raise _defectueux(textes.TRONQUE)
    # en texte, chaque valeur passe par un objet Python
    memoire.exiger(memoire.besoin(largeur, hauteur, canaux, octets) + total * (48 if texte else 2 * octets), annule)
    verifier(annule)
    dtype = np.uint16 if octets == 2 else np.uint8
    if genre == 1:    # chiffres 0 et 1, avec ou sans blancs
        brut = np.frombuffer(b''.join(bytes(donnees[i - 1:]).split()), np.uint8)
        if len(brut) < total or not np.isin(brut[:total], (48, 49)).all():
            raise _defectueux(textes.TRONQUE if len(brut) < total else textes.DONNEES)
        a = brut[:total] - 48
    elif texte:
        mots = bytes(donnees[i - 1:]).split()
        if len(mots) < total:
            raise _defectueux(textes.TRONQUE)
        # un texte coupé au milieu du dernier nombre ne se voit qu'à l'absence de fin de ligne
        if len(mots) == total and donnees[-1] not in _BLANCS and len(mots[-1]) < len(str(maxi)):
            raise _defectueux(textes.TRONQUE)
        try:
            a = np.array(mots[:total], dtype=np.int64)
        except (ValueError, OverflowError) as e:
            raise _defectueux() from e
        if a.min() < 0 or a.max() > maxi:
            raise _defectueux()
        a = a.astype(dtype)
    elif bit:
        lignes = np.frombuffer(donnees, np.uint8, minimum, i).reshape(hauteur, -1)
        a = np.unpackbits(lignes, axis=1)[:, :largeur]
    else:
        a = np.frombuffer(donnees, '>u2' if octets == 2 else np.uint8, total, i).astype(dtype)
        if a.max() > maxi:
            raise _defectueux()
    a = np.ascontiguousarray(a.reshape(hauteur, largeur, canaux))
    nom = ('PBM', 'PGM', 'PPM')[(genre - 1) % 3]
    genre_ = (nom, 'Aucune', None)
    if bit:    # 1 est le noir : rendu en niveaux, noir à 0
        return (1 - a) * np.uint8(255), 1, None, 1, 0, False, (*genre_, 1), None
    plein = np.iinfo(dtype).max
    if maxi == plein:
        return a, 1, None, 1, 0, False, genre_
    bits = maxi.bit_length()
    if maxi == (1 << bits) - 1:    # portés au plein du tableau par répétition des bits, comme un HEIF
        largeur_ = 8 * octets
        porte = np.zeros_like(a)
        for decalage in range(largeur_ - bits, -bits, -bits):
            porte |= a << decalage if decalage >= 0 else a >> -decalage
        return porte, 1, None, 1, 0, False, (*genre_, bits)
    ecran = ((a.astype(np.uint32) * plein + maxi // 2) // maxi).astype(dtype)
    origine = Origine(a, textes.MAXIMUM.format(maxi), textes.ETALE.format(0, maxi), copie=textes.COPIE_MAXIMUM,
                      echelle=(0.0, float(maxi)))
    return ecran, 1, None, 1, 0, False, genre_, origine


def _pillow(donnees, format_, annule):
    """Image ouverte par Pillow, mémoire vérifiée avant ses pixels."""
    im = Image.open(io.BytesIO(donnees), formats=[format_])
    memoire.exiger(memoire.besoin(*im.size, 4, 1) + 4 * im.size[0] * im.size[1], annule)
    verifier(annule)
    im.load()
    return im


def _tga(donnees, annule):
    if len(donnees) < 18:
        raise _defectueux(textes.TRONQUE)
    entete = bytes(donnees[:18])
    genre, profondeur, description = entete[2], entete[16], entete[17]
    if genre not in (1, 2, 3, 9, 10, 11) or profondeur not in (8, 15, 16, 24, 32):
        raise Illisible(textes.FORMAT)
    im = _pillow(donnees, 'TGA', annule)
    alpha_dit = description & 15
    if im.mode == 'P':
        im = im.convert('RGBA' if im.palette.mode == 'RGBA' else 'RGB')
    elif im.mode == '1':
        im = im.convert('L')
    if im.mode not in ('L', 'LA', 'RGB', 'RGBA'):
        raise Illisible(textes.FORMAT)
    a = _tableau(np.array(im))
    # sans bit d'alpha déclaré, le quatrième octet est souvent nul : il rendrait l'image invisible
    if a.shape[2] in (2, 4) and not alpha_dit:
        a = np.ascontiguousarray(a[:, :, :-1])
    alpha = 2 if a.shape[2] in (2, 4) else 0
    return a, 1, None, 1, alpha, False, ('TGA', 'RLE' if genre > 8 else 'Aucune', None)


def _pcx(donnees, annule):
    if len(donnees) < 128:
        raise _defectueux(textes.TRONQUE)
    bits, plans = donnees[3], donnees[65]
    # sa palette est en fin de fichier : tronqué, il passerait pour une image grise
    if bits == 8 and plans == 1 and (len(donnees) < 897 or donnees[-769] != 12):
        raise _defectueux(textes.TRONQUE)
    im = _pillow(donnees, 'PCX', annule)
    if im.mode in ('P', '1'):
        im = im.convert('RGB' if im.mode == 'P' else 'L')
    if im.mode not in ('L', 'RGB'):
        raise Illisible(textes.FORMAT)
    return _tableau(np.array(im)), 1, None, 1, 0, False, ('PCX', 'RLE', None)


def _ico(donnees, annule, png):
    """La plus grande image, la plus profonde à taille égale."""
    if len(donnees) < 6:
        raise _defectueux(textes.TRONQUE)
    nombre = struct.unpack_from('<H', donnees, 4)[0]
    if not nombre or len(donnees) < 6 + 16 * nombre:
        raise _defectueux('en-tête')
    entrees = []
    for k in range(nombre):
        largeur, hauteur, _, _, _, bits, taille, position = struct.unpack_from('<BBBBHHII', donnees, 6 + 16 * k)
        if position + taille > len(donnees):
            raise _defectueux(textes.TRONQUE)
        largeur, hauteur = largeur or 256, hauteur or 256
        contenu = bytes(donnees[position:position + min(taille, 32)])
        if contenu[:8] == b'\x89PNG\r\n\x1a\n' and len(contenu) >= 24:
            largeur, hauteur = struct.unpack_from('>II', contenu, 16)
        entrees.append((largeur * hauteur, bits, k, position, taille))
    _, _, k, position, taille = max(entrees, key=lambda e: (e[0], e[1], -e[2]))
    octets = bytes(donnees[position:position + taille])
    if octets[:8] == b'\x89PNG\r\n\x1a\n':
        a, _, profil, _, alpha, _, (_, compression, *_) = png(octets, io.BytesIO(octets), annule)
        return a, 1, profil, nombre, alpha, False, ('ICO', compression, None)
    # une icône réduite à cette seule entrée : Pillow applique son masque de transparence
    seule = (b'\0\0\1\0\1\0' + bytes(donnees[6 + 16 * k:6 + 16 * k + 8]) + struct.pack('<II', taille, 22) + octets)
    a = _tableau(np.array(_pillow(seule, 'ICO', annule).convert('RGBA')))
    return a, 1, None, nombre, 2, False, ('ICO', 'Aucune', None)


def decoder(famille, donnees, annule, png):
    try:
        if famille == 'pnm':
            return _pnm(donnees, annule)
        if famille == 'ico':
            return _ico(donnees, annule, png)
        return (_tga if famille == 'tga' else _pcx)(donnees, annule)
    except (Illisible, Annule, MemoryError):
        raise
    except Exception as e:
        verifier(annule)
        raise _defectueux() from e
