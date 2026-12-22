"""Icônes de Dépoli. python3 icones.py : écrit un SVG par icône et par taille dans ce dossier.

Le dessin change avec la taille : à 32 px et moins, traits calés sur les pixels, détails retirés."""
K='#1c1c1c'
def octo(m,c):
    b=64-m; return f'M{m+c:g} {m:g}H{b-c:g}L{b:g} {m+c:g}V{b-c:g}L{b-c:g} {b:g}H{m+c:g}L{m:g} {b-c:g}V{m+c:g}Z'
def base(u,t,centre):
    px=64/t; p=t<=32
    o,i=(0,round(px,2)) if p else (2,5.4)
    g=(f'<radialGradient id="{u}v" cx=".5" cy=".5" r=".74"><stop stop-color="#fff"/><stop offset=".5" stop-color="#dcdcdc"/><stop offset="1" stop-color="#8f8f8f"/></radialGradient>' if centre else
       f'<linearGradient id="{u}v" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fafafa"/><stop offset="1" stop-color="#b4b4b4"/></linearGradient>')
    c=14 if not p else 15
    s=f'<defs>{g}<linearGradient id="{u}c" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#5c5c5c"/><stop offset=".5" stop-color="#2c2c2c"/><stop offset="1" stop-color="#161616"/></linearGradient></defs>'
    return s+f'<path d="{octo(o,c)}" fill="url(#{u}c)"/><path d="{octo(i,c-(i-o)*.59)}" fill="url(#{u}v)"/>'
def lignes(L,w,op,col=K,a=5.4):
    return f'<path d="'+''.join(f'M{a} {x}H{64-a}M{x} {a}V{64-a}' for x in L)+f'" stroke="{col}" stroke-width="{w}" stroke-opacity="{op}"/>'
def B(u,t):
    if t>32: return base(u,t,1)+lignes([18.7,45.3],1.1,.55)+lignes([32],1.1,.55)+f'<path d="M32 25V39M25 32H39" stroke="{K}" stroke-width="2.8"/>'
    p=64/t; n={16:(5,10),20:(6,13),24:(7,16),32:(10,21)}[t]
    return base(u,t,1)+lignes([round((k+.5)*p,2) for k in n],round(p,2),.75,a=round(p,2))
V={'Verre quadrillé':B}
NOMS={'Verre quadrillé':'depoli'}
def svg(n,t,u='i'): return f'<svg xmlns="http://www.w3.org/2000/svg" width="{t}" height="{t}" viewBox="0 0 64 64">{V[n](u,t)}</svg>'
if __name__=='__main__':
    from pathlib import Path
    for n,f in NOMS.items():
        for t in(256,48,32,24,16): (Path(__file__).parent/f'{f}-{t}.svg').write_text(svg(n,t))
