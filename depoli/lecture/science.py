"""EXR (libopenexr par imagecodecs) et FITS (lu ici). Mêmes sorties que formats.decoder.

Les valeurs hors de 8 et 16 bits non signés sont étalées pour l'écran, comme pour un TIFF."""
import math
import struct

import numpy as np

from depoli import couleur, textes
from depoli.lecture import etalement, memoire
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.lecture.origine import Origine

EXR = b'v/1\x01'
FITS = b'SIMPLE  ='


def _defectueux(cause=textes.DONNEES):
    return Illisible(textes.DEFECTUEUX.format(cause))


def etaler(a, alpha, annule):
    """(tableau à afficher, étalement ou None) : 8 et 16 bits non signés s'affichent tels quels."""
    if a.dtype in (np.uint8, np.uint16):
        return a, None
    e = etalement.etaler(a, alpha, annule)
    return e.ecran, e


def mention_etalement(e):
    mention = textes.ETALE.format(textes.nombre(e.bas), textes.nombre(e.haut))
    if e.nan:
        mention += textes.NON_NUMERIQUES.format(e.nan)
    if e.infinis:
        mention += textes.NON_FINIS.format(e.infinis)
    return mention


# EXR
def _attributs(d):
    """({nom: valeur}, drapeaux) de l'en-tête d'un EXR."""
    drapeaux = struct.unpack_from('<I', d, 4)[0]
    p, attributs = 8, {}
    while True:
        fin = d.find(b'\0', p, p + 256)
        if fin < 0:
            raise _defectueux(textes.TRONQUE)
        if fin == p:
            return attributs, drapeaux
        nom = bytes(d[p:fin])
        p = d.find(b'\0', fin + 1, fin + 258) + 1
        if not p or p + 4 > len(d):
            raise _defectueux(textes.TRONQUE)
        taille = struct.unpack_from('<i', d, p)[0]
        if not 0 <= taille <= len(d) - p - 4:
            raise _defectueux(textes.TRONQUE)
        attributs[nom] = bytes(d[p + 4:p + 4 + taille])
        p += 4 + taille


def _canaux(liste):
    """[(nom, type, pas en x, pas en y)] de l'attribut channels, dans l'ordre du fichier."""
    canaux, p = [], 0
    while p < len(liste) and liste[p]:
        fin = liste.index(b'\0', p)
        genre, sx, sy = struct.unpack_from('<i4xii', liste, fin + 1)
        canaux.append((liste[p:fin].decode('utf-8', 'replace'), genre, sx, sy))
        p = fin + 17
    return canaux


def _choisir(noms):
    """Canaux montrés : R V B (A), Y (A), la première couche, sinon un seul en gris."""
    for couche in ['', *sorted({n[:n.rfind('.') + 1] for n in noms if '.' in n})]:
        for groupe in (('R', 'G', 'B'), ('Y',)):
            pris = [couche + n for n in groupe]
            if all(n in noms for n in pris):
                return pris + ([couche + 'A'] if couche + 'A' in noms else [])
    return [next((n for n in noms if n != 'A'), noms[0])]


def _profil_exr(chromaticites, gris):
    """Profil linéaire des primaires du fichier ; sans attribut, celles de Rec. 709 (norme OpenEXR)."""
    xy = struct.unpack('<8f', chromaticites) if chromaticites and len(chromaticites) == 32 else (
        .64, .33, .30, .60, .15, .06, .3127, .3290)
    if any(not math.isfinite(v) for v in xy) or any(v <= 0 for v in xy[1::2]):
        raise _defectueux()
    return couleur.profil_lineaire(None if gris else xy)


def exr(donnees, annule):
    import imagecodecs

    attributs, drapeaux = _attributs(donnees)
    if drapeaux & 0x1800:
        raise Illisible(textes.EXR_VARIANTE)
    canaux = _canaux(attributs.get(b'channels', b''))
    fenetre = attributs.get(b'dataWindow', b'')
    if not canaux or len(fenetre) != 16:
        raise _defectueux()
    x0, y0, x1, y1 = struct.unpack('<4i', fenetre)
    largeur, hauteur = x1 - x0 + 1, y1 - y0 + 1
    if largeur <= 0 or hauteur <= 0:
        raise _defectueux()
    noms = [c[0] for c in canaux]
    montres = _choisir(noms)
    if any(sx != 1 or sy != 1 for _, _, sx, sy in canaux) or 'RY' in noms or 'BY' in noms:
        raise Illisible(textes.EXR_SOUS_ECHANTILLONNE)
    if any(genre == 0 for n, genre, _, _ in canaux if n in montres):
        raise Illisible(textes.EXR_VARIANTE)
    # le décodeur rend tous les canaux en 32 bits au plus, puis les montrés sont copiés
    memoire.exiger(memoire.besoin(largeur, hauteur, len(montres), 4) + largeur * hauteur * len(canaux) * 8, annule)
    verifier(annule)
    try:
        a = imagecodecs.exr_decode(bytes(donnees))
    except Exception as e:
        verifier(annule)
        raise _defectueux(textes.TRONQUE) from e
    a = a[:, :, None] if a.ndim == 2 else a
    if a.shape != (hauteur, largeur, len(canaux)):
        raise _defectueux()
    # ordre rendu : R V B (A) et Y A tels quels, sinon celui du fichier (tri des noms)
    ensemble = set(noms)
    ordre = next((list(g) for g in ('RGB', 'RGBA', 'YA') if ensemble == set(g)), sorted(noms, key=str.encode))
    a = np.ascontiguousarray(a[:, :, [ordre.index(n) for n in montres]])
    alpha = 1 if len(montres) in (2, 4) else 0

    mentions, copie = [], ''
    if len(montres) < len(canaux):
        mentions.append(textes.CANAUX_MONTRES.format(len(montres), len(canaux)))
        copie = textes.COPIE_EXR
    if montres[0] not in ('R', 'Y'):
        mentions.append(textes.EXR_CANAL.format(montres[0]))
    if (affichage := attributs.get(b'displayWindow')) and affichage != fenetre:
        mentions.append(textes.EXR_FENETRE)
    if alpha:
        couleurs = a[:, :, :-1]
        finis = couleurs[np.isfinite(couleurs)]
        if finis.size and (finis.min() < 0 or finis.max() > 1):
            # un alpha associé ne se démultiplie pas après étalement : l'image sur noir, sans lui
            a, alpha, copie = np.ascontiguousarray(couleurs), 0, textes.COPIE_EXR
            mentions.append(textes.ALPHA_NON_APPLIQUE)
    ecran, e = etaler(a, alpha, annule)
    profil = _profil_exr(attributs.get(b'chromaticities'), a.shape[2] <= 2)
    mentions = [textes.EXR_LINEAIRE, mention_etalement(e), *mentions]
    origine = Origine(a, textes.BITS_FLOTTANTS.format(a.dtype.itemsize * 8), ', '.join(mentions), copie=copie,
                      echelle=(e.bas, e.haut), icc=profil.octets)
    return ecran, 1, profil, 1, alpha, False, ('EXR', textes.EXR_COMPRESSIONS.get(
        attributs.get(b'compression', b'\0')[:1], '?'), None), origine


# FITS
def _entete_fits(d, debut):
    """({clé: texte de la valeur}, début des données) d'une unité."""
    cartes, p = {}, debut
    while True:
        bloc = bytes(d[p:p + 2880])
        if len(bloc) < 2880 or p - debut > 2880 * 1000:
            raise _defectueux(textes.TRONQUE)
        p += 2880
        for k in range(0, 2880, 80):
            carte = bloc[k:k + 80].decode('ascii', 'replace')
            cle = carte[:8].strip()
            if cle == 'END':
                return cartes, p
            if carte[8:10] == '= ':
                valeur = carte[10:].strip()
                if valeur.startswith("'"):
                    fin = valeur.find("'", 1)
                    valeur = valeur[1:fin].strip()
                else:
                    valeur = valeur.split('/')[0].strip()
                cartes.setdefault(cle, valeur)


def _entier(cartes, cle, defaut=None):
    try:
        return int(cartes[cle])
    except KeyError:
        if defaut is None:
            raise _defectueux() from None
        return defaut
    except ValueError:
        raise _defectueux() from None


def _reel(cartes, cle, defaut):
    try:
        return float(cartes[cle].replace('D', 'E')) if cle in cartes else defaut
    except ValueError:
        raise _defectueux() from None


def _image_fits(d):
    """(cartes, position des données, axes) de la première unité qui porte une image."""
    p = 0
    for _ in range(64):
        if p >= len(d):
            break
        cartes, donnees = _entete_fits(d, p)
        axes = [_entier(cartes, f'NAXIS{k + 1}') for k in range(min(_entier(cartes, 'NAXIS'), 8))]
        if cartes.get('ZIMAGE') == 'T':
            raise Illisible(textes.FITS_COMPRESSE)
        image = p == 0 or cartes.get('XTENSION') == 'IMAGE'
        if image and len(axes) >= 2 and all(n > 0 for n in axes):
            return cartes, donnees, axes
        taille = abs(_entier(cartes, 'BITPIX')) // 8 * _entier(cartes, 'GCOUNT', 1) * (
            _entier(cartes, 'PCOUNT', 0) + (math.prod(axes) if axes else 0))
        if taille < 0:
            raise _defectueux()
        p = donnees + (taille + 2879) // 2880 * 2880
    raise Illisible(textes.FITS_SANS_IMAGE)


def fits(donnees, annule):
    """La première ligne écrite est en bas : orientation 4, les coordonnées restant celles du fichier."""
    cartes, position, axes = _image_fits(donnees)
    bits = _entier(cartes, 'BITPIX')
    genre = {8: 'u1', 16: '>i2', 32: '>i4', 64: '>i8', -32: '>f4', -64: '>f8'}.get(bits)
    if genre is None:
        raise _defectueux()
    largeur, hauteur, plans = axes[0], axes[1], math.prod(axes[2:])
    if position + largeur * hauteur * plans * abs(bits) // 8 > len(donnees):
        raise _defectueux(textes.TRONQUE)
    memoire.exiger(memoire.besoin(largeur, hauteur, 1, abs(bits) // 8) + largeur * hauteur * 16, annule)
    brut = np.frombuffer(donnees, genre, largeur * hauteur, position).reshape(hauteur, largeur, 1)
    zero, pas = _reel(cartes, 'BZERO', 0.0), _reel(cartes, 'BSCALE', 1.0)
    blanc = _entier(cartes, 'BLANK', 0) if 'BLANK' in cartes and bits > 0 else None
    manquants = brut == blanc if blanc is not None else None
    if manquants is not None and not manquants.any():
        manquants = None
    copie = ''
    decalages = {8: (-128, 'i1'), 16: (32768, 'u2'), 32: (2147483648, 'u4'), 64: (9223372036854775808, 'u8')}
    a = None
    if pas == 1 and manquants is None:
        if zero == 0:
            a = brut.astype(brut.dtype.newbyteorder('='))
        elif bits in decalages and zero == decalages[bits][0]:    # entiers de l'autre signe : le bit de poids fort
            naturel = brut.astype(f'u{bits // 8}') ^ np.array(1 << (bits - 1), f'u{bits // 8}')
            a = naturel.view(decalages[bits][1])
    if a is None:
        a = brut.astype(np.float64) * pas + zero
        if manquants is not None:
            a[manquants] = np.nan
        copie = textes.COPIE_FITS
    verifier(annule)
    a = np.ascontiguousarray(a)
    infos = ('FITS', 'Aucune', None)
    ecran, e = etaler(a, 0, annule)
    if e is None:
        return ecran, 4, None, plans, 0, False, infos
    profondeur = (textes.BITS_FLOTTANTS.format(abs(bits)) if bits < 0 else
                  textes.BITS.format(bits) if a.dtype.kind == 'u' else textes.BITS_SIGNES.format(bits))
    mention = mention_etalement(e)
    if copie:
        mention += ', ' + textes.FITS_ECHELLE
    origine = Origine(a, profondeur, mention, copie=copie, echelle=(e.bas, e.haut))
    return ecran, 4, None, plans, 0, False, infos, origine


def decoder(famille, donnees, annule):
    try:
        return {'exr': exr, 'fits': fits}[famille](donnees, annule)
    except (Illisible, Annule, MemoryError):
        raise
    except Exception as e:
        verifier(annule)
        raise _defectueux() from e
