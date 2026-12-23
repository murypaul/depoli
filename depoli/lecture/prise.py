"""Ce qu'un fichier dit de sa prise de vue : date, auteur, droits, appareil, réglages. Lecture seule.

EXIF d'abord, puis XMP, puis IPTC. Les droits et l'auteur se lisent dans les trois : un logiciel peut laisser vide
le champ de l'EXIF et n'écrire que le XMP. La position GPS n'est pas rendue."""
import re
import struct
from xml.etree import ElementTree

from PySide6.QtCore import Signal

from depoli import textes
from depoli.lecture import balises
from depoli.lecture.fils import Travailleur

XMP_MAXI = 16 << 20
LONGUEUR = 400    # caractères affichés d'une valeur
RETENUES = 500    # fichiers dont la réponse est gardée
RDF = '{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'
ESPACES = {'http://purl.org/dc/elements/1.1/': 'dc', 'http://ns.adobe.com/exif/1.0/': 'exif',
           'http://cipa.jp/exif/1.0/': 'exifEX', 'http://ns.adobe.com/tiff/1.0/': 'tiff',
           'http://ns.adobe.com/xap/1.0/': 'xmp', 'http://ns.adobe.com/exif/1.0/aux/': 'aux',
           'http://ns.adobe.com/photoshop/1.0/': 'photoshop'}


def _propre(texte):
    texte = ' '.join(''.join(c if c.isprintable() else ' ' for c in texte).split())
    return texte if len(texte) <= LONGUEUR else texte[:LONGUEUR] + '…'


def _decoder(octets):
    try:
        return octets.decode('utf-8')
    except UnicodeDecodeError:
        return octets.decode('cp1252', 'replace')


def _texte(entrees, balise):
    genre, _, octets = entrees.get(balise, (0, 0, b''))
    return _propre(_decoder(octets.replace(b'\0', b' '))) if genre in (1, 2, 7, 129) else ''


def _nombres(entrees, balise):
    """Valeurs d'une entrée numérique ; un rationnel de dénominateur nul est écarté."""
    genre, _, octets = entrees.get(balise, (0, 0, b''))
    if genre in (5, 10):
        plats = struct.unpack(f'<{len(octets) // 4}{"I" if genre == 5 else "i"}', octets)
        return [n / d for n, d in zip(plats[::2], plats[1::2], strict=True) if d]
    code = {3: 'H', 4: 'I'}.get(genre)
    return list(struct.unpack(f'<{len(octets) // struct.calcsize(code)}{code}', octets)) if code else []


def _valeur_xmp(element):
    """Texte d'une propriété : simple, liste (« ; »), ou version par défaut d'un texte en plusieurs langues."""
    liste = element.find(f'{RDF}Alt')
    if liste is not None:
        choix = liste.findall(f'{RDF}li')
        defaut = [li for li in choix if li.get('{http://www.w3.org/XML/1998/namespace}lang') == 'x-default']
        return next((li.text or '' for li in defaut + choix), '')
    for genre in ('Seq', 'Bag'):
        liste = element.find(RDF + genre)
        if liste is not None:
            return ' ; '.join(t for li in liste.findall(f'{RDF}li') if (t := (li.text or '').strip()))
    return element.text or ''


def _xmp(octets):
    """{'dc:rights': texte…} des propriétés du fichier lui-même ; {} si le XMP manque ou ne se lit pas."""
    octets = octets.strip(b'\0 \r\n\t')
    # aucun XMP ne déclare d'entités ; elles peuvent faire exploser la mémoire
    if not octets or len(octets) > XMP_MAXI or b'<!DOCTYPE' in octets or b'<!ENTITY' in octets:
        return {}
    try:
        racine = ElementTree.fromstring(octets)
    except (ElementTree.ParseError, ValueError, LookupError):
        return {}
    sortie = {}
    rdf = racine if racine.tag == f'{RDF}RDF' else racine.find(f'{RDF}RDF')
    for description in [] if rdf is None else rdf.findall(f'{RDF}Description'):
        for nom, valeur in [*description.items(), *((e.tag, _valeur_xmp(e)) for e in description)]:
            espace, _, court = nom[1:].partition('}')
            if espace in ESPACES and (valeur := _propre(valeur)):
                sortie.setdefault(f'{ESPACES[espace]}:{court}', valeur)
    return sortie


def _iptc(octets):
    """{numéro : texte} de l'auteur (80) et des droits (116) de la partie 2 ; plusieurs auteurs se suivent."""
    trouves, i = {}, 0
    while i + 5 <= len(octets) and octets[i] == 0x1c:
        partie, numero, taille = octets[i + 1], octets[i + 2], int.from_bytes(octets[i + 3:i + 5], 'big')
        if taille & 0x8000:    # champ étendu : ni l'auteur ni les droits n'en ont besoin
            break
        if partie == 2 and numero in (80, 116):
            trouves.setdefault(numero, []).append(_propre(_decoder(octets[i + 5:i + 5 + taille])))
        i += 5 + taille
    return {n: ' ; '.join(filter(None, v)) for n, v in trouves.items()}


def _date(texte):
    """« 2025:04:15 09:31:11 » ou « 2025-04-15T09:31:11+02:00 » en date lisible ; '' si elle n'en est pas une."""
    m = re.match(r'(\d{4})[:-](\d\d)[:-](\d\d)(?:[ T](\d\d:\d\d(?::\d\d)?))?', texte)
    if not m or not (int(m[1]) and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31):
        return ''
    return f'{m[3]}/{m[2]}/{m[1]}' + (f' {m[4]}' if m[4] else '')


def _reunir(*valeurs):
    """Les valeurs non vides qui ne se répètent pas : si les champs se contredisent, tout est montré."""
    retenues = []
    for v in filter(None, valeurs):
        if not any(v.casefold() in r.casefold() for r in retenues):
            retenues.append(v)
    return ' / '.join(retenues)


def _appareil(marque, modele):
    if not marque or not modele:
        return modele or marque
    return modele if modele.casefold().startswith(marque.split()[0].casefold()) else f'{marque} {modele}'


def _simple(x):
    return textes.decimal(x, '.0f') if abs(x - round(x)) < .05 else textes.decimal(x)


def _plage(bas, haut):
    return _simple(bas) if abs(haut - bas) < .05 else f'{_simple(bas)}-{_simple(haut)}'


def _objectif(limites):
    """Objectif décrit par ses seules limites : focales, puis ouvertures (absentes si inconnues)."""
    if len(limites) not in (2, 4) or limites[0] <= 0:
        return ''
    focale = textes.PRISE_MM.format(_plage(*limites[:2]))
    return f'{focale} f/{_plage(*limites[2:])}' if len(limites) == 4 and limites[2] > 0 else focale


def _vitesse(t):
    inverse = 1 / t
    if t < 1 and (abs(inverse - round(inverse)) < .02 * inverse or t < .1):
        return textes.PRISE_SECONDES.format(f'1/{round(inverse)}')
    return textes.PRISE_SECONDES.format(_simple(t))


def _rationnel(texte):
    """« 28/10 » ou « 2.8 » d'un XMP ; 0 si illisible."""
    m = re.fullmatch(r'(\d{1,12}(?:\.\d{1,9})?)(?:/(\d{1,12}))?', texte)
    return float(m[1]) / float(m[2] or 1) if m and float(m[2] or 1) else 0


def lignes(b):
    """(libellé, valeur) à montrer, tirées de Balises ; ce que le fichier ne dit pas n'a pas de ligne."""
    p, x = b.principal, _xmp(b.principal.get(700, (0, 0, b''))[2])
    i = _iptc(b.reprises().get(33723, (0, 0, b''))[2])

    def nombre(balise, *noms):
        lus = _nombres(b.exif, balise) or [_rationnel(x.get(n, '')) for n in noms]
        return next((v for v in lus if v > 0), 0)

    prise = _date(_texte(b.exif, 36867)) or _date(x.get('exif:DateTimeOriginal', ''))
    numerisation = _date(_texte(b.exif, 36868)) or _date(x.get('exif:DateTimeDigitized', ''))
    vitesse, ouverture = nombre(33434, 'exif:ExposureTime'), nombre(33437, 'exif:FNumber')
    focale, iso = nombre(37386, 'exif:FocalLength'), nombre(34855, 'exifEX:PhotographicSensitivity',
                                                                       'exif:ISOSpeedRatings')
    trouvees = [
        (textes.PRISE_DATE, prise),
        (textes.PRISE_NUMERISATION, '' if prise else numerisation),
        (textes.PRISE_AUTEUR, _reunir(_texte(p, 315), x.get('dc:creator'), i.get(80))),
        (textes.PRISE_DROITS, _reunir(_texte(p, 33432), x.get('dc:rights'), i.get(116))),
        (textes.PRISE_APPAREIL, _appareil(_texte(p, 271) or x.get('tiff:Make'), _texte(p, 272) or x.get('tiff:Model'))),
        (textes.PRISE_OBJECTIF, _texte(b.exif, 42036) or x.get('exifEX:LensModel') or x.get('aux:Lens')
         or _objectif(_nombres(b.exif, 42034))),
        (textes.PRISE_FOCALE, focale and textes.PRISE_MM.format(_simple(focale))),
        (textes.PRISE_VITESSE, vitesse and _vitesse(vitesse)),
        (textes.PRISE_OUVERTURE, ouverture and f'f/{_simple(ouverture)}'),
        (textes.PRISE_ISO, iso and f'{iso:.0f}'),
        (textes.PRISE_LOGICIEL, _texte(p, 305) or x.get('xmp:CreatorTool')),
    ]
    return [(libelle, valeur) for libelle, valeur in trouvees if valeur]


def lire(chemin):
    """Lignes de la prise de vue ; None si les métadonnées ne se lisent pas."""
    try:
        return lignes(balises.lire(chemin))
    except Exception:    # une métadonnée abîmée n'empêche pas de voir l'image
        return None


class Prises(Travailleur):
    """Lit les prises de vue hors du fil de l'interface ; seule la dernière demande compte."""
    lue = Signal()

    def __init__(self):
        super().__init__()
        self._voulue, self._lues = None, {}    # (chemin, signature) -> lignes, ou None
        self._lancer(self._travailler)

    def demander(self, image):
        """(prête, lignes) de l'image ; pas prête : la lecture est lancée, `lue` suivra."""
        cle = image.chemin, image.signature
        with self._verrou:
            if cle in self._lues:
                return True, self._lues[cle]
            if cle != self._voulue:
                self._voulue = cle
                self._verrou.notify_all()
        return False, []

    def _travailler(self):
        while True:
            with self._verrou:
                while not self._arret and (self._voulue is None or self._voulue in self._lues):
                    self._verrou.wait()
                if self._arret:
                    return
                cle = self._voulue
            resultat = lire(cle[0])
            with self._verrou:
                while len(self._lues) >= RETENUES:
                    del self._lues[next(iter(self._lues))]
                self._lues[cle] = resultat
                if self._arret:
                    return
            self.lue.emit()
