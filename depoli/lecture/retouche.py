"""PSD et PSB : l'image aplatie que le logiciel a enregistrée, sans recomposer les calques. XCF : calques en mode
normal, composés ici comme le fait GIMP. Mêmes sorties que formats.decoder."""
import struct
import zlib

import numpy as np

from depoli import couleur, textes
from depoli.lecture import conversion, etalement, memoire, science
from depoli.lecture.erreurs import Annule, Illisible, verifier
from depoli.lecture.origine import Origine

PSD = b'8BPS'
BITMAP, GRIS, INDEXE, RVB, CMJN, BICHROMIE, LAB = 0, 1, 2, 3, 4, 8, 9
_CANAUX = {BITMAP: 1, GRIS: 1, INDEXE: 1, RVB: 3, CMJN: 4, BICHROMIE: 1, LAB: 3}
_COMPRESSIONS = ('Aucune', 'PackBits', 'Deflate', 'Deflate')


def _defectueux(cause=textes.DONNEES):
    return Illisible(textes.DEFECTUEUX.format(cause))


class _Curseur:
    def __init__(self, d, p=0):
        self.d, self.p = d, p

    def octets(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise _defectueux(textes.TRONQUE)
        self.p += n
        return self.d[self.p - n:self.p]

    def nombre(self, taille=4):
        return int.from_bytes(self.octets(taille), 'big')

    def bloc(self, taille=4):
        """Section précédée de sa longueur."""
        return bytes(self.octets(self.nombre(taille)))


def ressources(octets):
    """{numéro: contenu} des ressources d'image."""
    c, sortie = _Curseur(octets), {}
    while c.p + 12 <= len(octets):
        if bytes(c.octets(4)) not in (b'8BIM', b'MeSa', b'AgHg', b'PHUT', b'DCSR'):
            break
        numero = c.nombre(2)
        nom = c.nombre(1)
        c.octets(nom + (nom + 1) % 2)
        taille = c.nombre()
        sortie[numero] = bytes(c.octets(taille))
        c.p += taille % 2
    return sortie


def _transparence(calques, gros):
    """Vrai si le premier canal supplémentaire est la transparence de l'image fusionnée (nombre de calques
    négatif)."""
    taille = 8 if gros else 4
    if len(calques) < taille:
        return False
    c = _Curseur(calques)
    info = c.bloc(taille)
    if len(info) < 2:    # 16 et 32 bits : les calques sont dans un bloc à part
        k = max(calques.find(b'8BIMLr16'), calques.find(b'8BIMLr32'))
        if k < 0:
            return False
        info = calques[k + 8 + taille:k + 10 + taille]
    return int.from_bytes(info[:2], 'big', signed=True) < 0


def _donnees(c, canaux, voulus, hauteur, ligne, profondeur, gros, annule):
    """(voulus, hauteur, ligne) octets des `voulus` premiers canaux ; compression lue en tête."""
    import imagecodecs

    compression = c.nombre(2)
    total = voulus * hauteur * ligne
    verifier(annule)
    if compression == 0:
        octets = c.octets(canaux * hauteur * ligne)[:total]
    elif compression == 1:
        large = 4 if gros else 2
        tailles = np.frombuffer(c.octets(canaux * hauteur * large), f'>u{large}')
        paquets = c.octets(int(tailles.sum(dtype=np.int64)))
        utiles = int(tailles[:voulus * hauteur].sum(dtype=np.int64))
        octets = imagecodecs.packbits_decode(bytes(paquets[:utiles]))
    elif compression in (2, 3):
        octets = zlib.decompressobj().decompress(bytes(c.d[c.p:]), total)
    else:
        raise Illisible(textes.FORMAT)
    if len(octets) != total:
        raise _defectueux(textes.TRONQUE)
    a = np.frombuffer(octets, np.uint8).reshape(voulus, hauteur, ligne)
    if compression != 3:
        return a, compression
    if profondeur == 16:    # différences entre valeurs voisines d'une ligne
        v = np.cumsum(a.view('>u2').astype(np.uint16), axis=2, dtype=np.uint16)
        return v.astype('>u2').view(np.uint8), compression
    a = np.cumsum(a, axis=2, dtype=np.uint8)
    if profondeur == 32:    # octets rangés par poids sur toute la ligne
        a = a.reshape(voulus, hauteur, 4, ligne // 4).swapaxes(2, 3).reshape(voulus, hauteur, ligne)
    return np.ascontiguousarray(a), compression


def lire(donnees, annule):
    c = _Curseur(memoryview(donnees))
    signature, version, _, canaux, hauteur, largeur, profondeur, mode = struct.unpack('>4sH6sHIIHH', c.octets(26))
    gros = version == 2
    nom = 'PSB' if gros else 'PSD'
    if version not in (1, 2) or not 0 < canaux <= 56 or not largeur or not hauteur or max(largeur, hauteur) > 300_000:
        raise _defectueux('en-tête')
    if mode not in _CANAUX or profondeur not in (1, 8, 16, 32) or (profondeur == 1) != (mode == BITMAP) \
            or mode in (INDEXE, CMJN, LAB) and profondeur == 32 or mode == INDEXE and profondeur != 8:
        raise Illisible(textes.FORMAT)
    couleurs = _CANAUX[mode]
    if canaux < couleurs:
        raise _defectueux('en-tête')
    palette = c.bloc()
    liste = ressources(c.bloc())
    calques = c.bloc(8 if gros else 4)
    version_info = liste.get(1057)
    if version_info and len(version_info) > 4 and not version_info[4] or len(c.d) - c.p < 2:
        raise Illisible(textes.PSD_SANS_APLATIE.format(nom))
    transparence = canaux > couleurs and _transparence(calques, gros)
    octets_valeur = max(profondeur // 8, 1)
    memoire.exiger(memoire.besoin(largeur, hauteur, couleurs, octets_valeur)
                   + largeur * hauteur * couleurs * octets_valeur * 3, annule)
    ligne = (largeur + 7) // 8 if profondeur == 1 else largeur * octets_valeur
    plans, compression = _donnees(c, canaux, couleurs, hauteur, ligne, profondeur, gros, annule)
    if profondeur == 1:    # 1 : noir
        plans = ((1 - np.unpackbits(plans, axis=2)[:, :, :largeur]) * np.uint8(255))
    elif profondeur > 8:
        plans = plans.view({16: '>u2', 32: '>f4'}[profondeur]).astype({16: np.uint16, 32: np.float32}[profondeur])
    a = np.ascontiguousarray(np.moveaxis(plans, 0, -1))
    verifier(annule)

    icc = liste.get(1039)
    resolution = None
    if len(r := liste.get(1005, b'')) >= 16:    # points par pouce en virgule fixe
        x, y = (int.from_bytes(r[k:k + 4], 'big') / 65536 for k in (0, 8))
        resolution = (x, y) if x > 0 and y > 0 else None
    mentions, copie = [], ''
    if transparence:    # les couleurs enregistrées sont déjà fondues sur du blanc
        mentions.append(textes.PSD_TRANSPARENCE)
        copie = textes.COPIE_TRANSPARENCE.format(nom)
    supplementaires = canaux - couleurs - transparence
    if supplementaires:
        mentions.append(textes.CANAUX_MONTRES.format(couleurs, canaux - transparence))
    if mode == BICHROMIE:
        mentions.append(textes.BICHROMIE)
        icc = None

    bits_dits = textes.BIT if profondeur == 1 else textes.BITS.format(profondeur)
    nom_icc = _nom(icc)
    origine, ecran, profil = None, a, icc
    if mode == INDEXE:
        if len(palette) != 768:
            raise _defectueux()
        ecran = np.ascontiguousarray(np.frombuffer(palette, np.uint8).reshape(3, 256).T[a[:, :, 0]])
        mentions.insert(0, textes.PALETTE)
        origine = Origine(a, bits_dits, '', nom_icc, (textes.INDICE,), textes.COPIE_PALETTE, mesure=False,
                          converti=True)
    elif mode == CMJN:    # écrit à l'envers : 0 pour toute l'encre
        encres = np.iinfo(a.dtype).max - a
        ecran, mention, _ = conversion.cmjn(encres, icc, annule)
        profil = couleur.SRGB
        mentions.insert(0, mention)
        origine = Origine(encres, bits_dits, '', nom_icc, textes.NOMS_CMJN, textes.COPIE_CMJN, converti=True,
                          echelle=None)
    elif mode == LAB:
        ecran = conversion.lab(a, True, annule)
        profil = couleur.SRGB
        mentions.insert(0, textes.LAB_CONVERTI)
        origine = Origine(a, bits_dits, '', nom_icc, textes.NOMS_LAB, textes.COPIE_LAB, converti=True, echelle=None,
                          lire=lambda v: conversion.lab_reel(v, True))
    elif profondeur == 32:    # lumière linéaire
        e = etalement.etaler(a, 0, annule)
        ecran = e.ecran
        lineaire = couleur.profil_lineaire(None if couleurs == 1 else (.64, .33, .30, .60, .15, .06, .3127, .3290))
        profil = icc or lineaire
        mentions.insert(0, science.mention_etalement(e))
        origine = Origine(a, textes.BITS_FLOTTANTS.format(32), '', nom_icc, copie=copie, echelle=(e.bas, e.haut),
                          icc=icc or lineaire.octets)
    mention = ', '.join(mentions)
    genre = (nom, _COMPRESSIONS[compression], resolution, *((1,) if profondeur == 1 else ()))
    if origine:
        from dataclasses import replace

        origine = replace(origine, mention=mention, copie=origine.copie or copie)
        return ecran, 1, profil, 1, 0, False, genre, origine
    if copie:    # valeurs telles quelles, mais une copie ne serait pas l'image
        origine = Origine(a, bits_dits, mention, nom_icc, copie=copie)
        return ecran, 1, profil, 1, 0, False, genre, origine
    return ecran, 1, profil, 1, 0, False, (*genre, *((mention,) if mention else ()))


def _nom(icc):
    if not icc:
        return ''
    try:
        return couleur.lire_profil(icc).nom
    except couleur.ProfilIllisible:
        return textes.PROFIL_ILLISIBLE


# XCF
XCF = b'gimp xcf '
TUILE = 64
NORMAL_ANCIEN, NORMAL = 0, 28    # composés en codes, et en lumière linéaire
_PRECISIONS = {150: 1, 175: 1, 250: 2, 275: 2}    # codes perceptuels de 8 et 16 bits


def _proprietes(c):
    proprietes = {}
    for _ in range(1000):
        genre, taille = c.nombre(), c.nombre()
        if not genre:
            return proprietes
        proprietes[genre] = bytes(c.octets(taille))
    raise _defectueux()


def _entier(proprietes, genre, defaut, signe=False):
    v = proprietes.get(genre)
    return int.from_bytes(v[:4], 'big', signed=signe) if v else defaut


def _pointeurs(c, large):
    sortie = []
    while p := c.nombre(large):
        sortie.append(p)
        if len(sortie) > 1_000_000:
            raise _defectueux()
    return sortie


def _rle(c, n, taille):
    """`n` pixels de `taille` octets : chaque rang d'octet est codé à la suite."""
    sortie = np.empty((n, taille), np.uint8)
    d, p = c.d, c.p
    for k in range(taille):
        plan, ecrit = bytearray(), 0
        while ecrit < n:
            if p >= len(d):
                raise _defectueux(textes.TRONQUE)
            code = d[p]
            p += 1
            if code in (127, 128):
                longueur = d[p] << 8 | d[p + 1]
                p += 2
            else:
                longueur = code + 1 if code < 127 else 256 - code
            if code <= 127:
                plan += bytes([d[p]]) * longueur
                p += 1
            else:
                plan += d[p:p + longueur]
                p += longueur
            ecrit += longueur
        if len(plan) != n:
            raise _defectueux()
        sortie[:, k] = np.frombuffer(plan, np.uint8)
    return sortie


def _plan(donnees, position, large, compression, octets_valeur, annule):
    """(h, w, canaux) d'une hiérarchie de tuiles."""
    c = _Curseur(donnees, position)
    largeur, hauteur, bpp = c.nombre(), c.nombre(), c.nombre()
    niveau = _Curseur(donnees, c.nombre(large))
    if (niveau.nombre(), niveau.nombre()) != (largeur, hauteur) or not 0 < bpp <= 8 or bpp % octets_valeur:
        raise _defectueux()
    tuiles = _pointeurs(niveau, large)
    colonnes = (largeur + TUILE - 1) // TUILE
    if len(tuiles) != colonnes * ((hauteur + TUILE - 1) // TUILE):
        raise _defectueux(textes.TRONQUE)
    a = np.empty((hauteur, largeur, bpp), np.uint8)
    for k, place in enumerate(tuiles):
        verifier(annule)
        y, x = k // colonnes * TUILE, k % colonnes * TUILE
        h, w = min(TUILE, hauteur - y), min(TUILE, largeur - x)
        t = _Curseur(donnees, place)
        if compression == 1:
            bloc = _rle(t, w * h, bpp)
        else:
            octets = (t.octets(w * h * bpp) if compression == 0
                      else zlib.decompressobj().decompress(bytes(donnees[place:place + 2 * w * h * bpp + 64]),
                                                           w * h * bpp))
            if len(octets) != w * h * bpp:
                raise _defectueux(textes.TRONQUE)
            bloc = np.frombuffer(octets, np.uint8)
        a[y:y + h, x:x + w] = bloc.reshape(h, w, bpp)
    if octets_valeur == 2:
        return np.ascontiguousarray(a.view('>u2').astype(np.uint16))
    return a


def _courbes(icc, couleurs):
    """(vers la lumière linéaire, retour) des codes 0 à 1, par les courbes du profil ou celle de sRGB."""
    courbes = couleur.SRGB.courbes
    if icc:
        try:
            profil = couleur.lire_profil(icc)
            courbes = profil.courbes if profil.exact else courbes
        except couleur.ProfilIllisible:
            pass
    x = np.linspace(0, 1, 1 << 16)
    tables = [np.maximum.accumulate(c(x)) for c in courbes[:couleurs]]

    def vers(a):
        return np.stack([np.interp(a[..., k], x, t) for k, t in enumerate(tables)], -1).astype(np.float32)

    def retour(a):
        return np.stack([np.interp(a[..., k], t, x) for k, t in enumerate(tables)], -1).astype(np.float32)

    return vers, retour


def _composer(couleurs_, alpha, dessus, sa, linearite):
    """Calque normal (dessus, sa) posé sur (couleurs_, alpha), sur place ; codes de 0 à 1."""
    a = sa + alpha * (1 - sa)
    opaque, partiel = sa >= 1, (sa > 0) & (sa < 1)
    couleurs_[opaque] = dessus[opaque]
    if partiel.any():
        s, d = dessus[partiel], couleurs_[partiel]
        if linearite:
            s, d = linearite[0](s), linearite[0](d)
        ps, pa = sa[partiel][:, None], alpha[partiel][:, None]
        melange = (s * ps + d * pa * (1 - ps)) / a[partiel][:, None]
        couleurs_[partiel] = linearite[1](melange) if linearite else melange
    alpha[...] = a


def xcf(donnees, annule):
    d = memoryview(donnees)
    c = _Curseur(d, 9)
    etiquette = bytes(c.octets(5))
    version = 0 if etiquette == b'file\0' else int(etiquette[1:4])
    largeur, hauteur, base = c.nombre(), c.nombre(), c.nombre()
    precision = c.nombre() if version >= 4 else 150
    if version >= 4 and version < 7:
        precision = {0: 150, 1: 250}.get(precision, 0)
    if not 0 < largeur <= 100_000 or not 0 < hauteur <= 100_000 or base > 2:
        raise _defectueux('en-tête')
    if precision not in _PRECISIONS:
        raise Illisible(textes.XCF_PRECISION)
    octets_valeur, large = _PRECISIONS[precision], 8 if version >= 11 else 4
    maxi = (1 << 8 * octets_valeur) - 1
    image = _proprietes(c)
    compression = image.get(17, b'\0')[0]
    if compression > 2:
        raise Illisible(textes.FORMAT)
    icc, resolution = None, None
    p = _Curseur(memoryview(image.get(21, b'')))
    while p.p < len(p.d):
        nom = bytes(p.octets(p.nombre()))
        p.nombre()
        contenu = p.bloc()
        if nom.rstrip(b'\0') == b'icc-profile':
            icc = contenu
    if len(r := image.get(19, b'')) == 8:
        x, y = struct.unpack('>ff', r)
        resolution = (x, y) if 0 < x < 1e6 and 0 < y < 1e6 else None
    couleurs = 1 if base == 1 else 3
    palette = None
    if base == 2:
        v = image.get(1, b'')
        palette = np.frombuffer(v[4:], np.uint8).reshape(-1, 3)

    calques = []
    for place in _pointeurs(c, large):
        k = _Curseur(d, place)
        w, h, genre = k.nombre(), k.nombre(), k.nombre()
        k.bloc()    # nom
        props = _proprietes(k)
        hierarchie, masque = k.nombre(large), k.nombre(large)
        if 29 in props:
            raise Illisible(textes.XCF_GROUPES)
        opacite = (struct.unpack('>f', props[33])[0] if 33 in props else _entier(props, 6, 255) / 255)
        if not _entier(props, 8, 1) or opacite <= 0:
            continue
        mode = _entier(props, 7, NORMAL_ANCIEN)
        if mode not in (NORMAL_ANCIEN, NORMAL):
            raise Illisible(textes.XCF_MODE.format(mode))
        if 5 in props or _entier(props, 35, 0, True) not in (0, 1) and _entier(props, 35, 0, True) > 0:
            raise Illisible(textes.XCF_GROUPES if 29 in props else textes.XCF_SELECTION)
        espace = _entier(props, 36, 0, True)
        if espace > 2:    # Lab (3) et perceptuel (4)
            raise Illisible(textes.XCF_MODE.format(mode))
        lineaire = mode == NORMAL and espace != 2
        x, y = (struct.unpack('>ii', props[15]) if 15 in props else (0, 0))
        applique = masque if masque and _entier(props, 11, 0) else 0
        calques.append((w, h, genre, x, y, min(opacite, 1.0), lineaire, hierarchie, applique))
    if not calques:
        raise Illisible(textes.XCF_VIDE)

    plus_grand = max(w * h for w, h, *_ in calques)
    if plus_grand > 4 * largeur * hauteur + 64_000_000:
        raise Illisible(textes.FORMAT)
    memoire.exiger(largeur * hauteur * (couleurs + 1) * 8 + plus_grand * (couleurs + 1) * 16, annule)
    toile = np.zeros((hauteur, largeur, couleurs), np.float32)
    couverture = np.zeros((hauteur, largeur), np.float32)
    linearite = None
    for w, h, genre, x, y, opacite, lineaire, hierarchie, masque in reversed(calques):    # du fond au dessus
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, largeur), min(y + h, hauteur)
        if x0 >= x1 or y0 >= y1:
            continue
        a = _plan(d, hierarchie, large, compression, octets_valeur, annule)
        attendus = (1 if genre >= 2 else 3) + genre % 2
        if a.shape != (h, w, attendus) or genre // 2 != (0 if base == 0 else 1 if base == 1 else 2):
            raise _defectueux()
        a = a[y0 - y:y1 - y, x0 - x:x1 - x]
        sa = a[..., -1].astype(np.float32) / maxi if genre % 2 else np.ones(a.shape[:2], np.float32)
        if genre >= 4:
            indices = a[..., 0]
            if palette is None or indices.max() >= len(palette):
                raise _defectueux()
            dessus = palette[indices].astype(np.float32) / 255
        else:
            dessus = a[..., :couleurs].astype(np.float32) / maxi
        if masque:
            m = _Curseur(d, masque)
            m.nombre(), m.nombre(), m.bloc()
            _proprietes(m)
            plan = _plan(d, m.nombre(large), large, compression, octets_valeur, annule)
            sa *= plan[y0 - y:y1 - y, x0 - x:x1 - x, 0].astype(np.float32) / maxi
        sa *= opacite
        if lineaire and linearite is None:
            linearite = _courbes(icc, couleurs)
        verifier(annule)
        _composer(toile[y0:y1, x0:x1], couverture[y0:y1, x0:x1], dessus, sa, linearite if lineaire else None)

    dtype = np.uint16 if octets_valeur == 2 and base != 2 else np.uint8
    pleine = np.iinfo(dtype).max
    a = np.rint(np.clip(toile, 0, 1) * pleine).astype(dtype)
    alpha = 0
    opacite_finale = np.rint(np.clip(couverture, 0, 1) * pleine).astype(dtype)
    if (opacite_finale != pleine).any():
        a, alpha = np.dstack([a, opacite_finale]), 2
    mention = textes.XCF_COMPOSE.format(len(calques))
    origine = Origine(a, textes.BITS.format(8 * a.dtype.itemsize), mention, _nom(icc), copie=textes.COPIE_XCF)
    return a, 1, icc, 1, alpha, False, ('XCF', ('Aucune', 'RLE', 'Deflate')[compression], resolution), origine


def decoder(donnees, annule):
    try:
        if bytes(donnees[:9]) == XCF:
            return xcf(donnees, annule)
        return lire(donnees, annule)
    except (Illisible, Annule, MemoryError):
        raise
    except Exception as e:
        verifier(annule)
        raise _defectueux() from e


def metadonnees(f):
    """balises.Balises d'un PSD ou d'un PSB : EXIF, XMP, IPTC et profil de ses ressources."""
    from depoli.lecture import balises

    f.seek(26)
    f.seek(int.from_bytes(f.read(4), 'big'), 1)
    liste = ressources(f.read(min(int.from_bytes(f.read(4), 'big'), balises.ENTREE_MAXI)))
    sortie = balises._bloc_exif(liste.get(1058))
    balises._ajouter(sortie, 700, liste.get(1060))
    balises._ajouter(sortie, 33723, liste.get(1028), 7)
    sortie.icc = liste.get(1039)
    return sortie
