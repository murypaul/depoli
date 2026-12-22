"""Dessine l'icône de Dépoli, un verre quadrillé : python3 outils/icones.py écrit un SVG par taille.

Le dessin change avec la taille : à 32 px et moins, traits calés sur les pixels et détails retirés."""
from pathlib import Path

SORTIE = Path(__file__).resolve().parent.parent / 'depoli' / 'icones'
TAILLES = (256, 48, 32, 24, 16)
PETITE = 32    # taille jusqu'à laquelle le dessin est simplifié
TRAIT = '#1c1c1c'
# Aux petites tailles : rangs, en pixels, des deux traits du quadrillage
RANGS = {16: (5, 10), 24: (7, 16), 32: (10, 21)}

FOND_AU_CENTRE = ('<radialGradient id="iv" cx=".5" cy=".5" r=".74"><stop stop-color="#fff"/>'
                  '<stop offset=".5" stop-color="#dcdcdc"/><stop offset="1" stop-color="#8f8f8f"/></radialGradient>')
FOND_DU_CADRE = ('<linearGradient id="ic" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#5c5c5c"/>'
                 '<stop offset=".5" stop-color="#2c2c2c"/><stop offset="1" stop-color="#161616"/></linearGradient>')


def octogone(marge, coin):
    """Carré à coins coupés, à `marge` du bord du dessin de 64 de côté."""
    bord = 64 - marge
    return (f'M{marge + coin:g} {marge:g}H{bord - coin:g}L{bord:g} {marge + coin:g}V{bord - coin:g}'
            f'L{bord - coin:g} {bord:g}H{marge + coin:g}L{marge:g} {bord - coin:g}V{marge + coin:g}Z')


def cadre_et_verre(taille):
    petite = taille <= PETITE
    dehors, dedans = (0, round(64 / taille, 2)) if petite else (2, 5.4)
    coin = 15 if petite else 14
    return (f'<defs>{FOND_AU_CENTRE}{FOND_DU_CADRE}</defs>'
            f'<path d="{octogone(dehors, coin)}" fill="url(#ic)"/>'
            f'<path d="{octogone(dedans, coin - (dedans - dehors) * .59)}" fill="url(#iv)"/>')


def quadrillage(positions, epaisseur, opacite, marge=5.4):
    traits = ''.join(f'M{marge} {x}H{64 - marge}M{x} {marge}V{64 - marge}' for x in positions)
    return f'<path d="{traits}" stroke="{TRAIT}" stroke-width="{epaisseur}" stroke-opacity="{opacite}"/>'


def dessin(taille):
    if taille > PETITE:
        repere = f'<path d="M32 25V39M25 32H39" stroke="{TRAIT}" stroke-width="2.8"/>'
        return cadre_et_verre(taille) + quadrillage([18.7, 45.3], 1.1, .55) + quadrillage([32], 1.1, .55) + repere
    pixel = 64 / taille
    positions = [round((k + .5) * pixel, 2) for k in RANGS[taille]]
    return cadre_et_verre(taille) + quadrillage(positions, round(pixel, 2), .75, marge=round(pixel, 2))


def svg(taille):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{taille}" height="{taille}" viewBox="0 0 64 64">'
            f'{dessin(taille)}</svg>')


if __name__ == '__main__':
    for taille in TAILLES:
        (SORTIE / f'depoli-{taille}.svg').write_text(svg(taille))
