"""EXR, FITS, PSD et PSB écrits sans les bibliothèques qui les lisent."""
import struct
import zlib

import numpy as np

_EXR = {np.dtype('<u4'): 0, np.dtype('<f2'): 1, np.dtype('<f4'): 2}


def exr(chemin, canaux, largeur=None, fenetre=None, affichage=None, chromaticites=None, drapeaux=0):
    """canaux : {nom: tableau (h, w)} ; non compressé, une ligne par bloc."""
    h, w = next(iter(canaux.values())).shape
    noms = sorted(canaux)

    def attribut(nom, genre, valeur):
        return nom.encode() + b'\0' + genre.encode() + b'\0' + struct.pack('<I', len(valeur)) + valeur

    liste = b''.join(n.encode() + b'\0' + struct.pack('<iB3xii', _EXR[canaux[n].dtype.newbyteorder('<')], 0, 1, 1)
                     for n in noms) + b'\0'
    x0, y0 = (fenetre or (0, 0))
    boite = struct.pack('<4i', x0, y0, x0 + w - 1, y0 + h - 1)
    tete = b'v/1\x01' + struct.pack('<I', 2 | drapeaux)
    tete += attribut('channels', 'chlist', liste) + attribut('compression', 'compression', b'\0')
    tete += attribut('dataWindow', 'box2i', boite)
    tete += attribut('displayWindow', 'box2i', struct.pack('<4i', 0, 0, *(v - 1 for v in affichage)) if affichage
                     else boite)
    tete += attribut('lineOrder', 'lineOrder', b'\0') + attribut('pixelAspectRatio', 'float', struct.pack('<f', 1))
    tete += attribut('screenWindowCenter', 'v2f', bytes(8)) + attribut('screenWindowWidth', 'float',
                                                                      struct.pack('<f', 1))
    if chromaticites:
        tete += attribut('chromaticities', 'chromaticities', struct.pack('<8f', *chromaticites))
    tete += b'\0'
    lignes = [b''.join(canaux[n][y].astype(canaux[n].dtype.newbyteorder('<')).tobytes() for n in noms)
              for y in range(h)]
    position = len(tete) + 8 * h
    table = b''
    for ligne in lignes:
        table += struct.pack('<Q', position)
        position += 8 + len(ligne)
    corps = b''.join(struct.pack('<iI', y0 + y, len(ligne)) + ligne for y, ligne in enumerate(lignes))
    chemin.write_bytes(tete + table + corps)
    return chemin


def _carte(cle, valeur=None):
    if valeur is None:
        return f'{cle:<80}'
    if isinstance(valeur, bool):
        texte = f'{"T" if valeur else "F":>20}'
    elif isinstance(valeur, str):
        texte = "'" + f'{valeur:<8}' + "'"
    else:
        texte = f'{valeur:>20}'
    return f'{cle:<8}= {texte}'.ljust(80)


def _blocs(octets, remplir=b'\0'):
    return octets + remplir * (-len(octets) % 2880)


def hdu(a=None, cartes=(), premier=True):
    """Une unité FITS : en-tête puis données, gros-boutistes. a : tableau dans l'ordre du fichier, ou None."""
    bits = 8 if a is None else a.dtype.itemsize * 8 * (-1 if a.dtype.kind == 'f' else 1)
    tete = [_carte('SIMPLE', True) if premier else _carte('XTENSION', 'IMAGE'), _carte('BITPIX', bits),
            _carte('NAXIS', 0 if a is None else a.ndim)]
    if a is not None:
        tete += [_carte(f'NAXIS{k + 1}', n) for k, n in enumerate(a.shape[::-1])]
    if not premier:
        tete += [_carte('PCOUNT', 0), _carte('GCOUNT', 1)]
    tete += [_carte(c, v) for c, v in cartes] + [_carte('END')]
    donnees = b'' if a is None else a.astype(a.dtype.newbyteorder('>')).tobytes()
    return _blocs(''.join(tete).encode(), b' ') + _blocs(donnees)


def fits(chemin, a, *cartes):
    chemin.write_bytes(hdu(a, cartes))
    return chemin


def _paquets(ligne):
    """PackBits : répétitions de 3 octets et plus, le reste tel quel."""
    sortie, k = b'', 0
    while k < len(ligne):
        n = 1
        while k + n < len(ligne) and n < 128 and ligne[k + n] == ligne[k]:
            n += 1
        if n >= 3:
            sortie += bytes([257 - n, ligne[k]])
        else:
            n = 1
            while k + n < len(ligne) and n < 128 and not (k + n + 2 < len(ligne) and
                                                          ligne[k + n] == ligne[k + n + 1] == ligne[k + n + 2]):
                n += 1
            sortie += bytes([n - 1]) + ligne[k:k + n]
        k += n
    return sortie


def psd(chemin, plans, mode=3, profondeur=8, compression=0, gros=False, icc=None, fusionnee=True, transparence=False,
        palette=b'', ressources=()):
    """plans : (canaux, h, w) tels qu'écrits dans le fichier ; une profondeur 1 : octets (canaux, h, (w + 7) // 8)
    avec `plans` = (tableau, largeur)."""
    if profondeur == 1:
        plans, w = plans
        c, h, _ = plans.shape
        lignes = [plans[k, y].tobytes() for k in range(c) for y in range(h)]
    else:
        c, h, w = plans.shape
        gros_boutiste = plans.astype(plans.dtype.newbyteorder('>'))
        lignes = [gros_boutiste[k, y].tobytes() for k in range(c) for y in range(h)]
    tete = b'8BPS' + struct.pack('>H6xHIIHH', 2 if gros else 1, c, h, w, profondeur, mode)
    liste = list(ressources)
    if icc:
        liste.append((1039, icc))
    liste.append((1057, struct.pack('>IBII', 1, int(fusionnee), 0, 0)))
    res = b''.join(b'8BIM' + struct.pack('>H', n) + b'\0\0' + struct.pack('>I', len(v)) + v + bytes(len(v) % 2)
                   for n, v in liste)
    grand = '>Q' if gros else '>I'
    calques = b''
    if transparence:    # un calque : nombre négatif, l'alpha fusionné est la transparence
        info = struct.pack('>h', -1) + bytes(40)
        calques = struct.pack(grand, len(info)) + info + bytes(4)
    donnees = struct.pack('>H', compression)
    if compression == 0:
        donnees += b''.join(lignes)
    elif compression == 1:
        paquets = [_paquets(ligne) for ligne in lignes]
        donnees += b''.join(struct.pack('>I' if gros else '>H', len(p)) for p in paquets) + b''.join(paquets)
    else:
        brut = b''.join(lignes)
        if compression == 3:
            octets = []
            for ligne in lignes:
                if profondeur == 32:    # octets rangés par poids, puis différences d'octet en octet
                    v = np.frombuffer(ligne, np.uint8).reshape(-1, 4).T.reshape(-1)
                    octets.append(np.diff(v, prepend=np.uint8(0)).tobytes())
                else:
                    v = np.frombuffer(ligne, '>u2' if profondeur == 16 else 'u1')
                    octets.append(np.diff(v, prepend=v.dtype.type(0)).astype(v.dtype).tobytes())
            brut = b''.join(octets)
        donnees += zlib.compress(brut)
    chemin.write_bytes(tete + struct.pack('>I', len(palette)) + palette + struct.pack('>I', len(res)) + res
                       + struct.pack(grand, len(calques)) + calques + donnees)
    return chemin
