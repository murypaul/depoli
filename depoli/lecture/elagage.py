"""XMP et IPTC d'une copie qui ne garde qu'une partie de l'image : ni dimensions, ni repères, ni aperçu de
l'image entière.

Rien à retirer : les octets sont rendus tels quels. Bloc illisible qui porte peut-être un tel champ : None."""
from xml.dom import minidom

_TIFF = 'http://ns.adobe.com/tiff/1.0/'
_EXIF = 'http://ns.adobe.com/exif/1.0/'
_XMP = 'http://ns.adobe.com/xap/1.0/'

# {espace de noms : propriétés retirées, ou None pour toutes}
RETIREES = {
    _TIFF: {'ImageWidth', 'ImageLength'},
    _EXIF: {'PixelXDimension', 'PixelYDimension', 'SubjectArea', 'SubjectLocation'},
    _XMP: {'Thumbnails', 'PageInfo'},
    'http://ns.adobe.com/xap/1.0/t/pg/': {'MaxPageSize'},
    'http://ns.adobe.com/xap/1.0/g/img/': None,
    'http://ns.adobe.com/xap/1.0/sType/Dimensions#': None,
    # zones repérées sur l'image entière
    'http://www.metadataworkinggroup.com/schemas/regions/': {'Regions'},
    'http://ns.microsoft.com/photo/1.2/': {'RegionInfo'},
    'http://iptc.org/std/Iptc4xmpExt/2008-02-29/': {'ImageRegion'},
    'http://ns.adobe.com/camera-raw-settings/1.0/': {'HasCrop', 'CropTop', 'CropLeft', 'CropBottom', 'CropRight',
                                                     'CropAngle', 'CropWidth', 'CropHeight', 'CropUnit'},
    # panorama, images et profondeur jointes
    'http://ns.google.com/photos/1.0/panorama/': None,
    'http://ns.google.com/photos/1.0/image/': None,
    'http://ns.google.com/photos/1.0/depthmap/': None,
}
_INDICES = (b'ImageWidth', b'ImageLength', b'Dimension', b'Subject', b'Thumbnails', b'PageInfo', b'MaxPageSize',
            b'Region', b'Crop', b'xap/1.0/g/img', b'ns.google.com/photos')


def _retiree(noeud):
    noms = RETIREES.get(noeud.namespaceURI, ())
    return noms is None or (noeud.localName in noms)


def _elaguer(element):
    retire = False
    for i in range(element.attributes.length - 1, -1, -1):
        a = element.attributes.item(i)
        if a.prefix != 'xmlns' and _retiree(a):
            element.removeAttributeNode(a)
            retire = True
    for enfant in list(element.childNodes):
        if enfant.nodeType == enfant.ELEMENT_NODE:
            # dc:subject (mots clés) n'est pas exif:SubjectArea : l'espace de noms décide
            if _retiree(enfant):
                element.removeChild(enfant)
                retire = True
            else:
                retire |= _elaguer(enfant)
    return retire


def xmp(octets):
    if not any(indice in octets for indice in _INDICES):
        return octets
    try:
        if b'<!DOCTYPE' in octets or b'<!ENTITY' in octets:    # un paquet XMP n'en a pas
            return None
        document = minidom.parseString(octets.rstrip(b'\0 \t\r\n'))
        if not _elaguer(document.documentElement):
            return octets
        return b''.join(n.toxml('utf-8') for n in document.childNodes)
    except Exception:    # expat, encodage : rien ne garantit ce que porte le bloc
        return None


def iptc(octets):
    """IIM : sans les enregistrements 3 à 9 (dimensions, données et aperçu de l'objet) ni l'aperçu 2:200 à 202."""
    gardes, i, retire = [], 0, False
    while i < len(octets) and octets[i] == 0x1c:
        if i + 5 > len(octets):
            return None
        enregistrement, numero = octets[i + 1], octets[i + 2]
        taille, debut = int.from_bytes(octets[i + 3:i + 5], 'big'), i + 5
        if taille & 0x8000:    # longueur étendue
            n = taille & 0x7fff
            taille, debut = int.from_bytes(octets[debut:debut + n], 'big'), debut + n
        fin = debut + taille
        if fin > len(octets):
            return None
        if 3 <= enregistrement <= 9 or (enregistrement == 2 and 200 <= numero <= 202):
            retire = True
        else:
            gardes.append(octets[i:fin])
        i = fin
    if octets[i:].strip(b'\0'):    # autre chose que le remplissage
        return None
    return b''.join(gardes) if retire else octets
