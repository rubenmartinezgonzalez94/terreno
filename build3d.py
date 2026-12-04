#!/usr/bin/env python3
"""
build3d.py  —  DXF (planta 2D)  ->  maqueta 3D navegable en un solo HTML.

Uso:
    python3 build3d.py terreno_v6.dxf            # genera terreno_v6_3d.html
    python3 build3d.py terreno_v7.dxf -o x.html  # nombre de salida propio

Solo usa la biblioteca estándar de Python (nada que instalar).
three.js se lee de vendor/three.min.js y se incrusta en el HTML,
así el resultado se abre con doble clic, sin servidor ni internet.

Convenciones del DXF que entiende (por nombre de layer):
  MUROS, MUROS_CERCO, TABIQUES (SOLID)  -> muros extruidos, con huecos de
        VENTANAS (líneas paralelas al muro) y PUERTAS (arcos de giro)
  ESCALERAS  -> peldaños (líneas de huella + flecha de sentido + descanso)
  TEXTO      -> los nombres de ambiente (Cocina, REC 1, Baño...) eligen el piso
  CESPED, CAMINITOS, VIALIDAD, TERRAZA (SOLID) -> pisos planos con su color
  PISCINA, PISCINA_FONDO                -> piso con hueco, vaso, fondos
  PERGOLAS, VEGETACION, MOBILIARIO, SANITARIOS, AUTOS, PORTONES
  PARCELA                               -> límites del terreno
Todo lo demás (cotas, leyenda...) se ignora.

La planta alta se detecta sola: lo que está en Y < 0 es el 2.º piso y se
desplaza para quedar sobre la planta baja (alineando los MUROS de ambas).
"""
import argparse, json, math, os, sys, collections, unicodedata
from array import array

# ───────────────────────── CONFIGURACIÓN (alturas en metros) ─────────────────
CFG = dict(
    FLOOR_H=3.0,          # altura de piso a piso (z de la planta alta)
    SLAB_T=0.2,           # espesor de losa
    WALL_H=2.8,           # muros de la casa
    TABIQUE_H=2.4,        # tabiques fuera de la casa
    CERCO_H=2.4,          # muro perimetral
    ROOF_OVERHANG=0.3,
    WIN_SILL=0.9, WIN_HEAD=2.1, DOOR_H=2.1,
    GATE_H=1.8,
    PERGOLA_Z=2.55,
    POOL_DEPTHS=[2.0, 1.5, 1.0, 0.4],   # de más oscuro (hondo) a más claro
    FLOOR_SPLIT_Y=0.0,    # entidades con Y < esto son la planta alta
    UPPER_DY=None,        # None = auto; o número fijo de desplazamiento en Y
    ROAD_WIDTH=7.0,       # calle dibujada al lado del muro de calle (0 = sin calle)
    CHAIR_H=0.45, TABLE_H=0.75, FURN_H=0.5, SANIT_H=0.45,
    FLOOR_FINISH=0.035,   # espesor visual del piso terminado
    MIX_FLOORS=False, PLAZA_H=0.45, ROOM_MIN_M2=0.4, ROOM_MAX_M2=250.0,
)

# nombre: (color, opacidad, textura, tamaño de textura en m)
MATS = {
    'muro': (0xf2f2f2, 1, 'plaster', 2), 'cerco': (0xe8e8e4, 1, 'plaster', 2), 'tabique': (0xf2f2f2, 1, 'plaster', 2),
    'baranda': (0x2e3338, 1, None, 1), 'vidrio': (0x8fc4e8, 0.35, None, 1), 'suelo': (0xcfcdc6, 1, 'slab', 1.5), 'terreno': (0x7a9a62, 1, 'grass', 6),
    'calle': (0x3d3f42, 1, 'asphalt', 2), 'acera': (0xb8b6b0, 1, 'slab', 1), 'agua': (0x2fa4d8, 0.42, 'water', 3),
    'borde': (0xf4f1ea, 1, 'slab', 1), 'losa': (0xe6e4de, 1, 'concrete', 3), 'techo': (0xfafafa, 1, 'plaster', 2),
    'madera': (0x9a6b43, 1, 'wood', 1.2), 'porton': (0x2e3236, 1, None, 1), 'silla': (0x8a6a4a, 1, 'wood', 1.2),
    'mesa': (0xdad4c8, 1, None, 1), 'mueble': (0xb9a58a, 1, 'wood', 1.2), 'sanitario': (0xffffff, 1, None, 1),
    'tronco': (0x6b4b30, 1, 'wood', 1.2), 'copa': (0x3f7a3a, 1, 'leaf', 1), 'arbusto': (0x4f8f45, 1, 'leaf', 1),
    'auto': (0x3a4a60, 1, None, 1), 'auto_cabina': (0x9fb4c8, 0.8, None, 1), 'rueda': (0x1a1a1a, 1, None, 1),
    'azulejo': (0x8fd0e6, 1, 'tile4', 1.2),
    'piso_madera': (0xc79a68, 1, 'wood', 1.2), 'porcelanato': (0xe2ded6, 1, 'tile', 1.2),
    'ceramica_bano': (0xb3c7cf, 1, 'tile4', 1.2), 'ceramica_cocina': (0x80868d, 1, 'tile', 1.2),
    'escalon': (0xe4ddd0, 1, 'concrete', 2),
    'melamina': (0xc5d2d4, 1, None, 1), 'puerta': (0x8a6446, 1, 'wood', 1.2), 'encimera': (0x33363a, 1, None, 1),
    'gabinete': (0xe9e5dc, 1, None, 1), 'colchon': (0xf2f0ea, 1, None, 1), 'cobija': (0x7d9bb2, 1, None, 1),
    'almohada': (0xffffff, 1, None, 1), 'cabecera': (0x5e432c, 1, 'wood', 1.2), 'sofa': (0x6c7a86, 1, None, 1),
    'metal': (0xb4babf, 1, None, 1), 'interior': (0x9fb3b8, 1, None, 1),
    'tumbona': (0xe6dcc6, 1, 'fabric', 0.5), 'tarima': (0x9b744c, 1, 'wood', 1.2), 'tobogan': (0x2b8de0, 1, None, 1), 'tobogan_b': (0xf2c230, 1, None, 1),
    'pantalla': (0xf8f8f4, 1, None, 1), 'tv': (0x15171a, 1, None, 1), 'cojin': (0xd9d2c4, 1, None, 1),
}
MATS_FLOOR = ('ceramica_bano', 'ceramica_cocina', 'piso_madera', 'porcelanato')
AO_MATS = {'suelo', 'piso_madera', 'porcelanato', 'ceramica_bano', 'ceramica_cocina'}

# ───────────────────────── LECTOR DXF ────────────────────────────────────────
def read_dxf(path):
    with open(path, errors='ignore') as f:
        L = [l.strip() for l in f.read().split('\n')]
    pairs = [(L[i], L[i + 1]) for i in range(0, len(L) - 1, 2)]
    ents, cur, inent = [], None, False
    for c, v in pairs:
        if c == '2' and v == 'ENTITIES':
            inent = True; continue
        if not inent: continue
        if c == '0':
            if v == 'ENDSEC': break
            cur = {'t': v, 'layer': '0', 'color': None, 'x': [], 'y': [], 'f': {}, 's': ''}
            ents.append(cur); continue
        if cur is None: continue
        if c == '8': cur['layer'] = v
        elif c == '1': cur['s'] = v
        elif c == '420':
            try: cur['color'] = int(v)
            except ValueError: pass
        elif c == '10': cur['x'].append(float(v))
        elif c == '20': cur['y'].append(float(v))
        elif c in ('11', '12', '13', '21', '22', '23', '40', '50', '51', '70', '72'):
            try: cur['f'][c] = float(v)
            except ValueError: pass
    return list(parse_entities(ents))

def parse_entities(ents):
    for e in ents:
        t, x, y, f = e['t'], e['x'], e['y'], e['f']
        try:
            if t == 'LINE':
                e['p'] = [(x[0], y[0]), (f['11'], f['21'])]
            elif t == 'SOLID':
                # orden SOLID: p0,p1,p2,p3 -> polígono real p0,p1,p3,p2
                p = [(x[0], y[0]), (f['11'], f['21']), (f['12'], f['22']), (f['13'], f['23'])]
                e['p'] = [p[0], p[1], p[3], p[2]]
            elif t == 'LWPOLYLINE':
                e['p'] = list(zip(x, y)); e['closed'] = bool(int(f.get('70', 0)) & 1)
            elif t in ('CIRCLE', 'ARC'):
                e['c'] = (x[0], y[0]); e['r'] = f['40']
                if t == 'ARC': e['a'] = (f['50'], f['51'])
            elif t == 'TEXT':
                e['c'] = (x[0], y[0])
            else:
                continue
        except (IndexError, KeyError):
            continue
        yield e

# ───────────────────────── GEOMETRÍA ─────────────────────────────────────────
def area2(poly):
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly)))

def clean_poly(poly):
    p = list(poly)
    if len(p) > 1 and abs(p[0][0] - p[-1][0]) < 1e-9 and abs(p[0][1] - p[-1][1]) < 1e-9: p.pop()
    out = []
    for q in p:
        if not out or abs(q[0] - out[-1][0]) > 1e-9 or abs(q[1] - out[-1][1]) > 1e-9: out.append(q)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-9 and abs(out[0][1] - out[-1][1]) < 1e-9: out.pop()
    if len(out) >= 3 and area2(out) < 0: out.reverse()
    return out

def triangulate(poly):
    """Ear clipping. poly CCW sin repetir el primer punto -> lista de (i,j,k)."""
    n = len(poly)
    idx = list(range(n)); tris = []
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-12 and cross(b, c, p) >= -1e-12 and cross(c, a, p) >= -1e-12
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1; found = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if cross(a, b, c) <= 1e-12: continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (i0, i1, i2)): continue
            tris.append((i0, i1, i2)); idx.pop(k); found = True; break
        if not found: break
    if len(idx) >= 3:
        for k in range(1, len(idx) - 1): tris.append((idx[0], idx[k], idx[k + 1]))
    return tris

def point_in_poly(x, y, poly):
    inside = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: inside = not inside
    return inside

class Scene:
    def __init__(self):
        self.g = collections.defaultdict(list)   # (sec, tag, mat) -> floats
        self.mats = dict(MATS)
        self.ao = set(AO_MATS)

    def mat(self, rgb, tex=None, size=1.0, ao=False):
        name = 'c%06x_%s' % (rgb, tex or 'n')
        self.mats.setdefault(name, (rgb, 1, tex, size))
        if ao: self.ao.add(name)
        return name

    def _t(self, key, a, b, c):
        buf = self.g[key]
        for p in (a, b, c): buf.extend((p[0], p[2], -p[1]))   # DXF z-up -> three y-up

    def quad(self, key, a, b, c, d):
        self._t(key, a, b, c); self._t(key, a, c, d)

    def flat_grid(self, key, x0, y0, x1, y1, z, step=0.5):
        """Solo la cara superior, teselada (para poder hornear oclusión ambiental)."""
        if x1 - x0 < 1e-6 or y1 - y0 < 1e-6: return
        nx = max(1, math.ceil((x1 - x0) / step)); ny = max(1, math.ceil((y1 - y0) / step))
        for i in range(nx):
            xa, xb = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx
            for j in range(ny):
                ya, yb = y0 + (y1 - y0) * j / ny, y0 + (y1 - y0) * (j + 1) / ny
                self.quad(key, (xa, ya, z), (xb, ya, z), (xb, yb, z), (xa, yb, z))

    def prism(self, key, poly, z0, z1):
        p = clean_poly(poly)
        if len(p) < 3 or z1 - z0 < 1e-6: return
        for i, j, k in triangulate(p):
            self._t(key, (*p[i], z1), (*p[j], z1), (*p[k], z1))
            self._t(key, (*p[k], z0), (*p[j], z0), (*p[i], z0))
        for i in range(len(p)):
            a, b = p[i], p[(i + 1) % len(p)]
            self.quad(key, (*a, z0), (*b, z0), (*b, z1), (*a, z1))

    def box(self, key, x0, y0, x1, y1, z0, z1):
        if x1 - x0 < 1e-6 or y1 - y0 < 1e-6 or z1 - z0 < 1e-6: return
        self.prism(key, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)

    def cyl(self, key, cx, cy, r, z0, z1, seg=12):
        self.prism(key, [(cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg))
                         for i in range(seg)], z0, z1)

    def sphere(self, key, cx, cy, cz, r, ry=None, seg=10, rings=6):
        ry = ry or r
        pts = []
        for i in range(rings + 1):
            ph = math.pi * i / rings
            pts.append([(cx + r * math.sin(ph) * math.cos(2 * math.pi * j / seg),
                         cy + r * math.sin(ph) * math.sin(2 * math.pi * j / seg),
                         cz + ry * math.cos(ph)) for j in range(seg)])
        for i in range(rings):
            for j in range(seg):
                a, b = pts[i][j], pts[i][(j + 1) % seg]
                c, d = pts[i + 1][(j + 1) % seg], pts[i + 1][j]
                self.quad(key, a, d, c, b)

    def seg_prism(self, key, p, q, t, z0, z1):
        dx, dy = q[0] - p[0], q[1] - p[1]; L = math.hypot(dx, dy)
        if L < 1e-6: return
        nx, ny = -dy / L * t / 2, dx / L * t / 2
        self.prism(key, [(p[0] + nx, p[1] + ny), (q[0] + nx, q[1] + ny),
                         (q[0] - nx, q[1] - ny), (p[0] - nx, p[1] - ny)], z0, z1)

def _profile(self, key, prof, y0, y1):
    """Extruye un perfil (x,z) a lo largo de y (para carrocerías y ruedas)."""
    p = clean_poly(prof)
    if len(p) < 3 or y1 - y0 < 1e-6: return
    for i, j, k in triangulate(p):
        self._t(key, (p[i][0], y1, p[i][1]), (p[j][0], y1, p[j][1]), (p[k][0], y1, p[k][1]))
        self._t(key, (p[k][0], y0, p[k][1]), (p[j][0], y0, p[j][1]), (p[i][0], y0, p[i][1]))
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        self.quad(key, (a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1]))
Scene.profile = _profile

def _ring(self, key, cx, cy, r0, r1, z0, z1, seg=28):
    """Anillo (corona) entre los radios r0<r1."""
    for i in range(seg):
        a, b = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        c0, s0, c1, s1 = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        P = lambda r, c, s_, z: (cx + r * c, cy + r * s_, z)
        self.quad(key, P(r0, c0, s0, z1), P(r1, c0, s0, z1), P(r1, c1, s1, z1), P(r0, c1, s1, z1))
        self.quad(key, P(r1, c0, s0, z0), P(r1, c1, s1, z0), P(r1, c1, s1, z1), P(r1, c0, s0, z1))
        self.quad(key, P(r0, c1, s1, z0), P(r0, c0, s0, z0), P(r0, c0, s0, z1), P(r0, c1, s1, z1))
Scene.ring = _ring

def bbox(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)

def centroid(pts):
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

def unaccent(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')

def rect_inside(outer, inner, t=0.011):
    return (outer[0] - t <= inner[0] and outer[1] - t <= inner[1] and
            inner[2] <= outer[2] + t and inner[3] <= outer[3] + t)

# ───────────────────────── CONSTRUCCIÓN DEL MODELO ───────────────────────────
def build(ents, cfg):
    S = Scene(); info = {'avisos': []}
    split = cfg['FLOOR_SPLIT_Y']

    def pts_of(e):
        return e['p'] if 'p' in e else [e['c']]
    def floor_of(e):
        return 1 if centroid(pts_of(e))[1] < split else 0

    # --- alineación de la planta alta con la baja (por los MUROS)
    dy = cfg['UPPER_DY']
    if dy is None:
        lo = [e for e in ents if e['layer'] == 'MUROS' and floor_of(e) == 0]
        hi = [e for e in ents if e['layer'] == 'MUROS' and floor_of(e) == 1]
        if lo and hi:
            dy = min(p[1] for e in lo for p in e['p']) - min(p[1] for e in hi for p in e['p'])
        else:
            dy = 0.0
            if hi: info['avisos'].append('No pude alinear la planta alta (faltan MUROS en alguna planta).')
    info['upper_dy'] = round(dy, 3)

    # separar por planta y mover la alta; guardar rótulos de ambientes
    E = [[], []]; labels = [[], []]
    for e in ents:
        fl = floor_of(e)
        if e['t'] == 'TEXT':
            if e['layer'] == 'TEXTO' and e['s'].strip():
                labels[fl].append((unaccent(e['s']), e['c'][0], e['c'][1] + (dy if fl else 0)))
            continue
        if e['layer'] in ('LEYENDA', 'NUMERACION', 'COTAS', 'MARCO_PLANTA'): continue
        if fl == 1:
            if 'p' in e: e['p'] = [(x, y + dy) for x, y in e['p']]
            if 'c' in e: e['c'] = (e['c'][0], e['c'][1] + dy)
        E[fl].append(e)

    # descartar lo que cae fuera del terreno (leyenda, símbolos, cuadros de texto)
    if any(e['layer'] == 'PARCELA' for e in E[0]):
        pp = bbox([p for e in E[0] if e['layer'] == 'PARCELA' and 'p' in e for p in e['p']])
        m = 0.5
        for fl in (0, 1):
            E[fl] = [e for e in E[fl] if e['layer'] == 'PARCELA' or
                     (pp[0] - m <= centroid(pts_of(e))[0] <= pp[2] + m and pp[1] - m <= centroid(pts_of(e))[1] <= pp[3] + m)]
        labels = [[l for l in ls if pp[0] <= l[1] <= pp[2] and pp[1] <= l[2] <= pp[3]] for ls in labels]
    zbase = [0.0, cfg['FLOOR_H']]
    sec = ['baja', 'alta']

    def L(fl, name): return [e for e in E[fl] if e['layer'] == name]

    # --- límites de parcela
    parcela = [e for e in E[0] if e['layer'] == 'PARCELA' and 'p' in e]
    if parcela: px0, py0, px1, py1 = bbox(parcela[0]['p'])
    else:
        allw = [p for e in E[0] if e['layer'] in ('MUROS_CERCO', 'MUROS') and 'p' in e for p in e['p']]
        px0, py0, px1, py1 = bbox(allw) if allw else (0, 0, 20, 40)
        info['avisos'].append('No hay layer PARCELA: uso el recuadro de los muros.')
    info['parcela'] = [px0, py0, px1, py1]

    # --- huella de la casa (bbox de MUROS por planta)
    house = [None, None]
    for fl in (0, 1):
        w = [p for e in L(fl, 'MUROS') if 'p' in e for p in e['p']]
        if w: house[fl] = bbox(w)

    # --- terreno
    X0, Y0, X1, Y1 = px0 - 60, py0 - 60, px1 + 60, py1 + 60
    kt, ks = ('base', 'arch', 'terreno'), ('base', 'arch', 'suelo')

    # --- piscina
    pool_in = None; zones = []
    pol = sorted([e for e in L(0, 'PISCINA') if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 4],
                 key=lambda e: -abs(area2(e['p'])))
    fondos = [e for e in L(0, 'PISCINA_FONDO') if 'p' in e]
    pool_out = None
    if len(pol) >= 2:
        pool_out = bbox(pol[0]['p']); pool_in = bbox(pol[1]['p'])
    elif pol:
        pool_in = bbox(pol[0]['p'])
    zone_at = lambda x, y: None
    if pool_in:
        ix0, iy0, ix1, iy1 = pool_in
        S.box(kt, X0, Y0, X1, iy0, -0.6, -0.02); S.box(kt, X0, iy1, X1, Y1, -0.6, -0.02)
        S.box(kt, X0, iy0, ix0, iy1, -0.6, -0.02); S.box(kt, ix1, iy0, X1, iy1, -0.6, -0.02)
        S.flat_grid(ks, px0, py0, px1, iy0, 0); S.flat_grid(ks, px0, iy1, px1, py1, 0)
        S.flat_grid(ks, px0, iy0, ix0, iy1, 0); S.flat_grid(ks, ix1, iy0, px1, iy1, 0)
        if pool_out:
            ox0, oy0, ox1, oy1 = pool_out; kb = ('base', 'arch', 'borde')
            S.box(kb, ox0, oy0, ox1, iy0, 0, 0.05); S.box(kb, ox0, iy1, ox1, oy1, 0, 0.05)
            S.box(kb, ox0, iy0, ix0, iy1, 0, 0.05); S.box(kb, ix1, iy0, ox1, iy1, 0, 0.05)
        cols = sorted({e['color'] for e in fondos if e['color'] is not None})
        depths = cfg['POOL_DEPTHS']
        dmap = {c: depths[min(i, len(depths) - 1)] for i, c in enumerate(cols)}
        for e in fondos:
            zones.append((bbox(e['p']), dmap.get(e['color'], 1.5), e['color']))
        if not zones: zones = [(pool_in, 1.5, 0)]
        def zone_at(x, y):
            for b, d, _ in zones:
                if b[0] - 1e-6 <= x <= b[2] + 1e-6 and b[1] - 1e-6 <= y <= b[3] + 1e-6: return d
            return None
        def depth_mat(d):
            stops = [(0.4, (0xa6, 0xe3, 0xef)), (1.0, (0x6d, 0xc2, 0xe0)), (1.5, (0x45, 0xa3, 0xd2)), (2.0, (0x2b, 0x84, 0xbb))]
            d = min(max(d, 0.4), 2.0)
            for (d0, c0), (d1, c1) in zip(stops, stops[1:]):
                if d <= d1:
                    t = (d - d0) / (d1 - d0); c = [round(a + (b - a) * t) for a, b in zip(c0, c1)]; break
            return S.mat(c[0] << 16 | c[1] << 8 | c[2], 'tile4', 1.2)
        for (x0, y0, x1, y1), d, col in zones:
            kf = ('base', 'arch', depth_mat(d))
            S.box(kf, x0, y0, x1, y1, -d - 0.05, -d)
            eps = 0.02
            for (ax, ay, bx, by, nx, ny) in ((x0, y0, x1, y0, 0, -1), (x1, y0, x1, y1, 1, 0),
                                              (x1, y1, x0, y1, 0, 1), (x0, y1, x0, y0, -1, 0)):
                mx, my = (ax + bx) / 2 + nx * eps * 3, (ay + by) / 2 + ny * eps * 3
                nd = zone_at(mx, my)
                top = 0 if nd is None else -nd
                if top > -d + 1e-6:
                    S.seg_prism(kf, (ax, ay), (bx, by), 0.05, -d, top)
        S.box(('agua', 'arch', 'agua'), ix0, iy0, ix1, iy1, -0.14, -0.1)
        # jacuzzi cuadrado empotrado: vaso con borde, su agua 20 cm sobre la de la piscina, asientos, chorros y burbujas
        if len(pol) >= 4:
            O, I = bbox(pol[2]['p']), bbox(pol[3]['p']); bench = [bbox(e['p']) for e in pol[4:]]
            d0 = zone_at((O[0] + O[2]) / 2, (O[1] + O[3]) / 2) or 1.2
            kw = ('base', 'arch', 'borde'); kc = ('base', 'arch', S.mat(0xe4e0d8, 'slab', 1.0))
            tl = ('base', 'arch', S.mat(0x5fc3dc, 'tile4', 0.5)); tl2 = ('base', 'arch', S.mat(0x9bdcec, 'tile4', 0.5))
            zt, zw = 0.30, 0.10                                                         # borde y nivel del agua del jacuzzi
            S.box(kw, O[0], O[1], O[2], I[1], -d0, zt); S.box(kw, O[0], I[3], O[2], O[3], -d0, zt)
            S.box(kw, O[0], I[1], I[0], I[3], -d0, zt); S.box(kw, I[2], I[1], O[2], I[3], -d0, zt)
            S.box(kc, O[0] - 0.03, O[1] - 0.03, O[2] + 0.03, I[1], zt, zt + 0.04); S.box(kc, O[0] - 0.03, I[3], O[2] + 0.03, O[3] + 0.03, zt, zt + 0.04)
            S.box(kc, O[0] - 0.03, I[1], I[0], I[3], zt, zt + 0.04); S.box(kc, I[2], I[1], O[2] + 0.03, I[3], zt, zt + 0.04)
            S.box(tl, *I, -d0, -0.45)
            for b in bench: S.box(tl2, *b, -0.45, -0.12)
            S.box(('agua', 'arch', 'agua'), *I, zw - 0.02, zw)
            kj, kb_ = ('base', 'arch', 'metal'), ('base', 'arch', S.mat(0xf4fbff))
            for e in L(0, 'PISCINA'):                                                    # chorros: círculos pequeños sobre las paredes del vaso
                if e['t'] == 'CIRCLE' and e['r'] < 0.1 and I[0] - .1 <= e['c'][0] <= I[2] + .1 and I[1] - .1 <= e['c'][1] <= I[3] + .1:
                    S.box(kj, e['c'][0] - 0.04, e['c'][1] - 0.04, e['c'][0] + 0.04, e['c'][1] + 0.04, -0.08, 0.0)
            k_ = 0
            for gx in range(7):
                for gy in range(7):
                    px_, py_ = I[0] + 0.15 + (I[2] - I[0] - 0.3) * gx / 6 + 0.05 * ((gy * 3 + gx) % 3 - 1), I[1] + 0.15 + (I[3] - I[1] - 0.3) * gy / 6 + 0.05 * ((gx * 2 + gy) % 3 - 1)
                    if any(b[0] - .05 <= px_ <= b[2] + .05 and b[1] - .05 <= py_ <= b[3] + .05 for b in bench): continue
                    k_ += 1
                    if k_ % 2: S.sphere(kb_, px_, py_, zw + 0.03, 0.035 + 0.012 * (k_ % 3), 0.025, 6, 3)
            S.box(('base', 'arch', S.mat(0xfff0a8)), I[0] + 0.02, (I[1] + I[3]) / 2 - 0.1, I[0] + 0.04, (I[1] + I[3]) / 2 + 0.1, -0.3, -0.2)
    else:
        S.box(kt, X0, Y0, X1, Y1, -0.6, -0.02)
        S.flat_grid(ks, px0, py0, px1, py1, 0)

    # --- calle (junto al muro de calle: el lado con PORTONES)
    gates = [e for e in L(0, 'PORTONES') if e['t'] == 'LINE']
    info['entrada'] = None
    if gates:
        g = max(gates, key=lambda e: abs(e['p'][0][1] - (py0 + py1) / 2))
        info['entrada'] = list(centroid(g['p']))
    rw = cfg['ROAD_WIDTH']
    if rw > 0:
        side = 'N'
        if info['entrada']: side = 'N' if info['entrada'][1] > (py0 + py1) / 2 else 'S'
        if side == 'N':
            S.box(('base', 'arch', 'acera'), px0 - 60, py1, px1 + 60, py1 + 1.2, -0.02, 0.1)
            S.box(('base', 'arch', 'calle'), px0 - 60, py1 + 1.2, px1 + 60, py1 + 1.2 + rw, -0.02, 0.02)
        else:
            S.box(('base', 'arch', 'acera'), px0 - 60, py0 - 1.2, px1 + 60, py0, -0.02, 0.1)
            S.box(('base', 'arch', 'calle'), px0 - 60, py0 - 1.2 - rw, px1 + 60, py0 - 1.2, -0.02, 0.02)

    # --- pisos planos con color propio
    flat_style = {'CESPED': (0.02, 'grass', 2), 'CAMINITOS': (0.03, 'slab', 0.8),
                  'VIALIDAD': (0.04, 'slab', 1.5), 'TERRAZA': (0.02, 'wood', 1.2)}
    for fl in (0, 1):
        for name, (dz, tex, size) in flat_style.items():
            for e in L(fl, name):
                if e['t'] != 'SOLID': continue
                rgb = e['color'] if e['color'] is not None else 0xbbbbbb
                key = (sec[fl], 'arch', S.mat(rgb, tex, size, ao=True))
                x0, y0, x1, y1 = bbox(e['p'])
                if abs(abs(area2(clean_poly(e['p']))) / 2 - (x1 - x0) * (y1 - y0)) < 1e-6:
                    S.flat_grid(key, x0, y0, x1, y1, zbase[fl] + dz)
                else:
                    S.prism(key, e['p'], zbase[fl] + dz - 0.02, zbase[fl] + dz)

    # --- aberturas por planta
    def openings(fl):
        ops = []
        for e in L(fl, 'VENTANAS'):
            if e['t'] == 'LINE': ops.append(('v', e['p'][0], e['p'][1]))
        for e in L(fl, 'PUERTAS'):
            if e['t'] == 'ARC':
                cx, cy = e['c']; r = e['r']; a1, a2 = map(math.radians, e['a'])
                ops.append(('p', (cx, cy), [(cx + r * math.cos(a1), cy + r * math.sin(a1)),
                                            (cx + r * math.cos(a2), cy + r * math.sin(a2))]))
        return ops

    wall_polys = [[], []]; door_rects = [[], []]; wall_rects = [[], []]

    def build_wall(fl, e, H, key_mat, ops, light=False):
        poly = clean_poly(e['p'])
        if len(poly) < 3: return
        wall_polys[fl].append(poly)
        x0, y0, x1, y1 = bbox(poly)
        key = (sec[fl], 'arch', key_mat)
        z0 = zbase[fl]
        axis_aligned = abs(abs(area2(poly)) / 2 - (x1 - x0) * (y1 - y0)) < 1e-6
        if light:                       # división de marquetería ligera: panel delgado, levantado del piso
            wall_rects[fl].append(((x0, y0, x1, y1), key_mat, H))
            if (x1 - x0) >= (y1 - y0): ym = (y0 + y1) / 2; y0, y1 = ym - 0.02, ym + 0.02
            else: xm = (x0 + x1) / 2; x0, x1 = xm - 0.02, xm + 0.02
            z0 += 0.12; axis_aligned = True
        if not axis_aligned:
            S.prism(key, poly, z0, z0 + H); return
        if not light: wall_rects[fl].append(((x0, y0, x1, y1), key_mat, H))
        horiz = (x1 - x0) >= (y1 - y0)
        a0, a1 = (x0, x1) if horiz else (y0, y1)
        t0, t1 = (y0, y1) if horiz else (x0, x1)
        tol = 0.07
        cuts = []
        for kind, a, b in ops:
            if kind == 'v':
                (pa, pb) = a, b
                pa_ax, pb_ax = (pa[0], pb[0]) if horiz else (pa[1], pb[1])
                pa_t, pb_t = (pa[1], pb[1]) if horiz else (pa[0], pb[0])
                if abs(pa_t - pb_t) > 1e-6 or abs(pa_ax - pb_ax) < 0.3: continue
                if not (t0 - tol <= pa_t <= t1 + tol): continue
                lo, hi = max(a0, min(pa_ax, pb_ax)), min(a1, max(pa_ax, pb_ax))
                if hi - lo > 0.2: cuts.append((lo, hi, 'v'))
            else:
                hinge = a; ends = b
                h_ax, h_t = (hinge[0], hinge[1]) if horiz else (hinge[1], hinge[0])
                if not (t0 - tol <= h_t <= t1 + tol): continue
                for en in ends:
                    e_ax, e_t = (en[0], en[1]) if horiz else (en[1], en[0])
                    if t0 - tol <= e_t <= t1 + tol and abs(e_ax - h_ax) > 0.3:
                        lo, hi = max(a0, min(h_ax, e_ax)), min(a1, max(h_ax, e_ax))
                        if hi - lo > 0.3: cuts.append((lo, hi, 'p'))
                        break
        cuts.sort()
        merged = []
        for c in cuts:
            if merged and c[2] == merged[-1][2] == 'v' and c[0] <= merged[-1][1] + 0.02:
                merged[-1] = (merged[-1][0], max(merged[-1][1], c[1]), 'v')
            else: merged.append(c)
        def seg_box(s0, s1, za, zb, k=key):
            if horiz: S.box(k, s0, y0, s1, y1, z0 + za, z0 + zb)
            else: S.box(k, x0, s0, x1, s1, z0 + za, z0 + zb)
        cur = a0
        for lo, hi, kind in merged:
            if lo < cur: lo = cur
            if lo > cur: seg_box(cur, lo, 0, H)
            if kind == 'v':
                seg_box(lo, hi, 0, cfg['WIN_SILL']); seg_box(lo, hi, cfg['WIN_HEAD'], H)
                tm = (t0 + t1) / 2
                if horiz: S.box((sec[fl], 'arch', 'vidrio'), lo, tm - 0.02, hi, tm + 0.02, z0 + cfg['WIN_SILL'], z0 + cfg['WIN_HEAD'])
                else: S.box((sec[fl], 'arch', 'vidrio'), tm - 0.02, lo, tm + 0.02, hi, z0 + cfg['WIN_SILL'], z0 + cfg['WIN_HEAD'])
            else:
                seg_box(lo, hi, cfg['DOOR_H'], H)
                door_rects[fl].append((lo, y0, hi, y1) if horiz else (x0, lo, x1, hi))
            cur = max(cur, hi)
        if cur < a1: seg_box(cur, a1, 0, H)

    san_pts = [[centroid(pts_of(e)) for e in L(fl, 'SANITARIOS') if e['t'] != 'LINE'] for fl in (0, 1)]
    for fl in (0, 1):
        ops = openings(fl)
        hb = house[fl] or (1e9, 1e9, -1e9, -1e9)
        for e in L(fl, 'MUROS'):
            if e['t'] == 'SOLID': build_wall(fl, e, cfg['WALL_H'], 'muro', ops)
        for e in L(fl, 'MUROS_CERCO'):
            if e['t'] == 'SOLID': build_wall(fl, e, cfg['CERCO_H'], 'cerco', ops)
        for e in L(fl, 'TABIQUES'):
            if e['t'] == 'LINE':                                   # división ligera dibujada como una línea
                (ax_, ay_), (bx_, by_) = e['p']
                if math.hypot(bx_ - ax_, by_ - ay_) >= 0.15 and (abs(ax_ - bx_) < 1e-6 or abs(ay_ - by_) < 1e-6):
                    lr = (min(ax_, bx_) - 0.02, min(ay_, by_) - 0.02, max(ax_, bx_) + 0.02, max(ay_, by_) + 0.02)
                    S.box((sec[fl], 'arch', 'melamina'), *lr, zbase[fl] + 0.12, zbase[fl] + 1.9); wall_rects[fl].append((lr, 'melamina', 1.9))
                continue
            if e['t'] != 'SOLID': continue
            cx, cy = centroid(e['p'])
            inside = hb[0] - 0.1 <= cx <= hb[2] + 0.1 and hb[1] - 0.1 <= cy <= hb[3] + 0.1
            bx0, by0, bx1, by1 = bbox(e['p'])
            if max(bx1 - bx0, by1 - by0) <= 3.2 and any(bx0 - 1.0 <= q[0] <= bx1 + 1.0 and by0 - 1.0 <= q[1] <= by1 + 1.0 for q in san_pts[fl]):
                build_wall(fl, e, 1.9, 'melamina', ops, light=True); continue
            build_wall(fl, e, cfg['WALL_H'] if (inside or fl == 1) else cfg['TABIQUE_H'], 'tabique', ops)

    # --- huecos entre tramos de muro: el DXF dibuja los muros en tramos y deja el
    #     hueco donde va la ventana (líneas VENTANAS) o la puerta (arco PUERTAS)
    def find_wall(fl, x, y, tol=0.04):
        for r, m, H in wall_rects[fl]:
            if r[0] - tol <= x <= r[2] + tol and r[1] - tol <= y <= r[3] + tol: return r, m, H
        return None

    def infill(fl, kind, a0, a1, t, horiz):
        """Rellena un hueco de a0..a1 (eje del muro) con antepecho+dintel+vidrio, o solo dintel (puerta)."""
        mid = (a0 + a1) / 2
        px, py = (mid, t) if horiz else (t, mid)
        if find_wall(fl, px, py, 0.0): return           # ya lo resolvió el corte del muro
        nb = (find_wall(fl, a0 - 0.03, t, 0.03) if horiz else find_wall(fl, t, a0 - 0.03, 0.03)) or \
             (find_wall(fl, a1 + 0.03, t, 0.03) if horiz else find_wall(fl, t, a1 + 0.03, 0.03))
        if nb:
            r, mname, H = nb
            t0, t1 = (r[1], r[3]) if horiz else (r[0], r[2])
        else:
            mname, H, t0, t1 = 'muro', cfg['WALL_H'], t - 0.1, t + 0.1
        z0 = zbase[fl]; key = (sec[fl], 'arch', mname)
        def bx(za, zb, k=key, lo=a0, hi=a1, p0=t0, p1=t1):
            if horiz: S.box(k, lo, p0, hi, p1, z0 + za, z0 + zb)
            else: S.box(k, p0, lo, p1, hi, z0 + za, z0 + zb)
        if kind == 'v':
            bx(0, cfg['WIN_SILL']); bx(cfg['WIN_HEAD'], H)
            tm = (t0 + t1) / 2
            bx(cfg['WIN_SILL'], cfg['WIN_HEAD'], (sec[fl], 'arch', 'vidrio'), a0, a1, tm - 0.02, tm + 0.02)
        else:
            bx(cfg['DOOR_H'], H)
        door_rects[fl].append((a0, t0, a1, t1) if horiz else (t0, a0, t1, a1))

    for fl in (0, 1):
        # ventanas: agrupar líneas paralelas y solapadas
        wl = []
        for e in L(fl, 'VENTANAS'):
            if e['t'] != 'LINE': continue
            (xa, ya), (xb, yb) = e['p']
            if abs(ya - yb) < 1e-6 and abs(xa - xb) >= 0.3: wl.append([True, ya, min(xa, xb), max(xa, xb)])
            elif abs(xa - xb) < 1e-6 and abs(ya - yb) >= 0.3: wl.append([False, xa, min(ya, yb), max(ya, yb)])
        groups, used = [], [False] * len(wl)
        for i in range(len(wl)):
            if used[i]: continue
            g = [wl[i]]; used[i] = True; grew = True
            while grew:
                grew = False
                for j in range(len(wl)):
                    if used[j] or wl[j][0] != g[0][0]: continue
                    if any(abs(wl[j][1] - q[1]) < 0.3 and wl[j][2] <= q[3] + 0.02 and q[2] <= wl[j][3] + 0.02 for q in g):
                        g.append(wl[j]); used[j] = True; grew = True
            groups.append(g)
        for g in groups:
            infill(fl, 'v', min(q[2] for q in g), max(q[3] for q in g), sum(q[1] for q in g) / len(g), g[0][0])
        # puertas: el extremo del arco que apoya en un muro es la hoja cerrada
        for e in L(fl, 'PUERTAS'):
            if e['t'] != 'ARC': continue
            cx, cy = e['c']; r = e['r']; a1, a2 = map(math.radians, e['a'])
            ends = [(cx + r * math.cos(a1), cy + r * math.sin(a1)), (cx + r * math.cos(a2), cy + r * math.sin(a2))]
            for en in ends:
                if find_wall(fl, en[0], en[1], 0.12) or find_wall(fl, cx, cy, 0.12):
                    horiz = abs(en[0] - cx) >= abs(en[1] - cy)
                    a, b = (cx, en[0]) if horiz else (cy, en[1])
                    infill(fl, 'p', min(a, b), max(a, b), cy if horiz else cx, horiz)
                    break

    # --- escaleras (se leen de la planta baja; la alta repite el dibujo)
    stair_hole = None; stair_end = None
    esc = L(0, 'ESCALERAS')
    polys = [bbox(e['p']) for e in esc if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 4]
    def rarea(r): return (r[2] - r[0]) * (r[3] - r[1])
    outers = []
    for r in polys:
        if any(o != r and rect_inside(o, r) and rarea(o) > rarea(r) + 1e-6 for o in polys): continue
        if r not in outers: outers.append(r)
    arrows = []
    for e in esc:
        if e['t'] == 'SOLID':
            u = []
            for q in e['p']:
                if q not in u: u.append(q)
            if len(u) == 3:
                best = None
                for i in range(3):
                    o = [u[j] for j in range(3) if j != i]
                    mid = ((o[0][0] + o[1][0]) / 2, (o[0][1] + o[1][1]) / 2)
                    d = math.hypot(u[i][0] - mid[0], u[i][1] - mid[1])
                    if best is None or d > best[0]: best = (d, u[i], mid)
                _, tip, mid = best
                arrows.append((tip, (tip[0] - mid[0], tip[1] - mid[1])))
    flights, landings = [], []
    for R in outers:
        Rx = (R[0] - 0.011, R[1] - 0.011, R[2] + 0.011, R[3] + 0.011)
        ls = [e['p'] for e in esc if e['t'] == 'LINE' and rect_inside(Rx, bbox(e['p']))]
        vx = sorted({round(p[0][0], 3) for p in ls if abs(p[0][0] - p[1][0]) < 1e-6 and abs(p[0][1] - p[1][1]) >= 0.6 * (R[3] - R[1])})
        hy = sorted({round(p[0][1], 3) for p in ls if abs(p[0][1] - p[1][1]) < 1e-6 and abs(p[0][0] - p[1][0]) >= 0.6 * (R[2] - R[0])})
        if len(vx) >= 4 and len(vx) >= len(hy): axis, n = 'x', len(vx) // 2 + 1
        elif len(hy) >= 4: axis, n = 'y', len(hy) // 2 + 1
        else: landings.append(R); continue
        ar = None
        for tip, dv in arrows:
            if R[0] - 0.05 <= tip[0] <= R[2] + 0.05 and R[1] - 0.05 <= tip[1] <= R[3] + 0.05: ar = dv
        flights.append({'r': R, 'axis': axis, 'n': n, 'dir': ar})
    escalon = ('baja', 'arch', 'escalon')
    def flight_boxes(f, s, d, ztops, zbot, key=None):
        esc_k = key or escalon
        R, axis, n = f['r'], f['axis'], f['n']
        lo, hi = (R[0], R[2]) if axis == 'x' else (R[1], R[3]); ln = hi - lo
        for k in range(n):
            a = s + d * k * ln / n; b = s + d * (k + 1) * ln / n
            a, b = min(a, b), max(a, b)
            if axis == 'x': S.box(esc_k, a, R[1], b, R[3], zbot(k), ztops(k))
            else: S.box(esc_k, R[0], a, R[2], b, zbot(k), ztops(k))
    def dir_sign(f):
        if f['dir'] is None: return None
        v = f['dir'][0] if f['axis'] == 'x' else f['dir'][1]
        return 1 if v >= 0 else -1
    def touches(a, b, tol=0.02):
        return not (a[2] < b[0] - tol or b[2] < a[0] - tol or a[3] < b[1] - tol or b[3] < a[1] - tol)
    def in_pool(R):
        if not pool_in: return False
        cx, cy = (R[0] + R[2]) / 2, (R[1] + R[3]) / 2
        return pool_in[0] <= cx <= pool_in[2] and pool_in[1] <= cy <= pool_in[3]
    # escaleras de piscina: sumergidas, bajan en el sentido de la flecha
    for f in [f for f in flights if in_pool(f['r'])]:
        R = f['r']; d = dir_sign(f) or -1
        s = (R[0] if d > 0 else R[2]) if f['axis'] == 'x' else (R[1] if d > 0 else R[3])
        D = zone_at((R[0] + R[2]) / 2, (R[1] + R[3]) / 2) or 1.0
        flight_boxes(f, s, d, lambda k, D=D, n=f['n']: -(k + 1) * D / (n + 1), lambda k, D=D: -D)
    # escalera de la casa: tramo con flecha -> descanso -> tramo de vuelta
    mrects = [bbox(e['p']) for e in L(0, 'MOBILIARIO') if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 3]
    plaza_r = max((r for r in mrects if rarea(r) > 15), key=rarea, default=None)
    def in_plaza(R):
        if not plaza_r: return False
        cx, cy = (R[0] + R[2]) / 2, (R[1] + R[3]) / 2
        return plaza_r[0] <= cx <= plaza_r[2] and plaza_r[1] <= cy <= plaza_r[3]
    plaza_stairs = [f['r'] for f in flights if in_plaza(f['r'])]
    for f in [f for f in flights if in_plaza(f['r'])]:       # escalones de la tarima
        R = f['r']; d = dir_sign(f) or 1
        s = (R[0] if d > 0 else R[2]) if f['axis'] == 'x' else (R[1] if d > 0 else R[3])
        flight_boxes(f, s, d, lambda k, n=f['n']: (k + 1) * cfg['PLAZA_H'] / (n + 1), lambda k: 0)
    flights = [f for f in flights if not in_plaza(f['r'])]
    hf = [f for f in flights if not in_pool(f['r'])]
    hl = [r for r in landings if not in_pool(r)]
    if hf:
        start = next((f for f in hf if f['dir'] is not None), hf[0])
        d = dir_sign(start) or 1
        R = start['r']
        s = (R[0] if d > 0 else R[2]) if start['axis'] == 'x' else (R[1] if d > 0 else R[3])
        seq = [('f', start, s, d)]; used = {id(start)}; used_l = set()
        cur_end = s + d * ((R[2] - R[0]) if start['axis'] == 'x' else (R[3] - R[1]))
        cur = start
        for _ in range(4):
            lr = next((r for r in hl if id(r) not in used_l and touches(r, cur['r'])
                       and abs((r[0] if cur['axis'] == 'x' and d > 0 else r[2] if cur['axis'] == 'x' else
                                r[1] if d > 0 else r[3]) - cur_end) < 0.05), None)
            if not lr: break
            used_l.add(id(lr)); seq.append(('l', lr))
            nf = next((f for f in hf if id(f) not in used and touches(f['r'], lr)), None)
            if not nf: break
            used.add(id(nf))
            # el tramo siguiente arranca en el borde que toca el descanso
            if nf['axis'] == 'x':
                s2 = nf['r'][2] if abs(nf['r'][2] - lr[0]) < 0.05 else nf['r'][0]
                d2 = -1 if s2 == nf['r'][2] else 1
                cur_end = s2 + d2 * (nf['r'][2] - nf['r'][0])
            else:
                s2 = nf['r'][3] if abs(nf['r'][3] - lr[1]) < 0.05 else nf['r'][1]
                d2 = -1 if s2 == nf['r'][3] else 1
                cur_end = s2 + d2 * (nf['r'][3] - nf['r'][1])
            seq.append(('f', nf, s2, d2)); cur = nf; d = d2
        steps = sum(it[1]['n'] if it[0] == 'f' else 1 for it in seq)
        h = cfg['FLOOR_H'] / steps
        idx = 0
        for it in seq:
            if it[0] == 'f':
                base = idx
                flight_boxes(it[1], it[2], it[3], lambda k, b=base: (b + k + 1) * h, lambda k: 0, ('baja', 'arch', 'piso_madera'))
                idx += it[1]['n']
                stair_hole = it[1]['r']          # el último tramo llega al piso de arriba
                stair_end = (it[1]['axis'], it[2] + it[3] * ((it[1]['r'][2] - it[1]['r'][0]) if it[1]['axis'] == 'x' else (it[1]['r'][3] - it[1]['r'][1])))
            else:
                idx += 1
                S.box(('baja', 'arch', 'piso_madera'), *it[1], 0, idx * h)
        if len(seq) == 1: stair_hole = hf[0]['r']

    # --- losa entre pisos y techo
    T = cfg['SLAB_T']; H2 = cfg['FLOOR_H']
    if house[1]:
        x0, y0, x1, y1 = house[1]
        sx0, sy0, sx1, sy1 = x0 - 0.1, y0 - 0.1, x1 + 0.1, y1 + 0.1
        kl = ('losa', 'arch', 'losa')
        if stair_hole:
            hx0, hy0, hx1, hy1 = max(sx0, stair_hole[0]), max(sy0, stair_hole[1]), min(sx1, stair_hole[2]), min(sy1, stair_hole[3])
            S.box(kl, sx0, sy0, sx1, hy0, H2 - T, H2); S.box(kl, sx0, hy1, sx1, sy1, H2 - T, H2)
            S.box(kl, sx0, hy0, hx0, hy1, H2 - T, H2); S.box(kl, hx1, hy0, sx1, hy1, H2 - T, H2)
        else:
            S.box(kl, sx0, sy0, sx1, sy1, H2 - T, H2)
        for e in L(1, 'TERRAZA'):                                   # la losa sigue bajo la terraza abierta (y techa el porche)
            if e['t'] != 'SOLID': continue
            tx0, ty0, tx1, ty1 = bbox(e['p'])
            S.box(kl, tx0 - 0.05, ty0 - 0.05, tx1 + 0.05, ty1 + 0.05, H2 - T, H2)
        o = cfg['ROOF_OVERHANG']
        S.box(('techo', 'arch', 'techo'), x0 - o, y0 - o, x1 + o, y1 + o, H2 + cfg['WALL_H'], H2 + cfg['WALL_H'] + T)
    elif house[0]:
        x0, y0, x1, y1 = house[0]; o = cfg['ROOF_OVERHANG']
        S.box(('techo', 'arch', 'techo'), x0 - o, y0 - o, x1 + o, y1 + o, cfg['WALL_H'], cfg['WALL_H'] + T)

    # --- pisos por ambiente: se detectan los recintos cerrados por muros y puertas
    CELL = 0.05
    gx0, gy0 = px0 - 0.2, py0 - 0.2
    nx = int((px1 - px0 + 0.4) / CELL) + 1; ny = int((py1 - py0 + 0.4) / CELL) + 1
    def cell_range(a0, a1, g0, n):
        return max(0, math.ceil((a0 - g0) / CELL - 0.5)), min(n - 1, math.floor((a1 - g0) / CELL - 0.5))
    def cell_of(x, y):
        i, j = int((x - gx0) / CELL), int((y - gy0) / CELL)
        return (i, j) if 0 <= i < nx and 0 <= j < ny else None
    def kind_of(labs, san):
        if any(k in s for s in labs for k in ('bano', 'ducha', 'lavadero')): return 'ceramica_bano'
        if any('cocina' in s and 'cocineta' not in s for s in labs): return 'ceramica_cocina'
        if any(('recib' not in s and 'rec' in s) or 'estudio' in s or 'master' in s or 'dormit' in s or 'vestidor' in s for s in labs): return 'piso_madera'
        if any(k in s for s in labs for k in ('sala', 'comedor', 'recib', 'pasillo', 'despensa', 'lobby')): return 'porcelanato'
        return 'ceramica_bano' if san >= 2 else 'porcelanato'
    n_rooms = 0
    for fl in (0, 1):
        if not wall_polys[fl]: continue
        grid = bytearray(nx * ny)
        def fill_rect(x0, y0, x1, y1):
            i0, i1 = cell_range(x0, x1, gx0, nx); j0, j1 = cell_range(y0, y1, gy0, ny)
            if i1 < i0: return
            run = b'\x01' * (i1 - i0 + 1)
            for j in range(j0, j1 + 1): grid[j * nx + i0:j * nx + i1 + 1] = run
        for poly in wall_polys[fl]:
            x0, y0, x1, y1 = bbox(poly)
            if abs(abs(area2(poly)) / 2 - (x1 - x0) * (y1 - y0)) < 1e-6: fill_rect(x0, y0, x1, y1)
            else:
                i0, i1 = cell_range(x0, x1, gx0, nx); j0, j1 = cell_range(y0, y1, gy0, ny)
                for j in range(j0, j1 + 1):
                    for i in range(i0, i1 + 1):
                        if point_in_poly(gx0 + (i + .5) * CELL, gy0 + (j + .5) * CELL, poly): grid[j * nx + i] = 1
        for r in door_rects[fl]: fill_rect(*r)
        if house[fl]:                      # contorno virtual: la casa de planta abierta cuenta como un recinto
            hx0, hy0, hx1, hy1 = house[fl]; w = 0.06
            fill_rect(hx0, hy0, hx1, hy0 + w); fill_rect(hx0, hy1 - w, hx1, hy1)
            fill_rect(hx0, hy0, hx0 + w, hy1); fill_rect(hx1 - w, hy0, hx1, hy1)
        comp = array('i', [-1]) * (nx * ny); sizes = []; border = []
        for start in range(nx * ny):
            if grid[start] or comp[start] != -1: continue
            cid = len(sizes); comp[start] = cid; stack = [start]; cnt = 0; bd = False
            while stack:
                p = stack.pop(); cnt += 1; j, i = divmod(p, nx)
                if i == 0 or j == 0 or i == nx - 1 or j == ny - 1: bd = True
                if i > 0 and not grid[p - 1] and comp[p - 1] == -1: comp[p - 1] = cid; stack.append(p - 1)
                if i < nx - 1 and not grid[p + 1] and comp[p + 1] == -1: comp[p + 1] = cid; stack.append(p + 1)
                if j > 0 and not grid[p - nx] and comp[p - nx] == -1: comp[p - nx] = cid; stack.append(p - nx)
                if j < ny - 1 and not grid[p + nx] and comp[p + nx] == -1: comp[p + nx] = cid; stack.append(p + nx)
            sizes.append(cnt); border.append(bd)
        okc = {c for c in range(len(sizes)) if not border[c] and
               cfg['ROOM_MIN_M2'] <= sizes[c] * CELL * CELL <= cfg['ROOM_MAX_M2']}
        labs = collections.defaultdict(list); san = collections.Counter()
        for s_, x, y in labels[fl]:
            c = cell_of(x, y)
            if c and comp[c[1] * nx + c[0]] in okc: labs[comp[c[1] * nx + c[0]]].append((s_, x, y))
        for e in L(fl, 'SANITARIOS'):
            cx, cy = centroid(pts_of(e)); c = cell_of(cx, cy)
            if c and comp[c[1] * nx + c[0]] in okc: san[comp[c[1] * nx + c[0]]] += 1
        mat_names = list(MATS_FLOOR); cellmat = bytearray(nx * ny)
        for c in okc:
            default = kind_of([], san.get(c, 0)); lp = labs.get(c, [])
            lk = [(kind_of([t], 0), x, y) for t, x, y in lp]
            lk = [(mat_names.index(k), x, y) for k, x, y in lk]
            cache = {}
            dm = mat_names.index(default) + 1
            if len(set(k for k, _, _ in lk)) <= 1 or not cfg['MIX_FLOORS']:
                cnt_k = collections.Counter(k for k, _, _ in lk)
                m = (cnt_k.most_common(1)[0][0] + 1) if lk else dm
                cache['all'] = m
            cache['lk'] = lk; cache['dm'] = dm; labs[c] = cache
        for j in range(ny):
            row = j * nx; yy = gy0 + (j + .5) * CELL
            for i in range(nx):
                c = comp[row + i]
                if c in okc:
                    ch = labs[c]
                    if 'all' in ch: cellmat[row + i] = ch['all']
                    else:
                        xx = gx0 + (i + .5) * CELL; best = None
                        for k, lx, ly in ch['lk']:
                            d2 = (xx - lx) ** 2 + (yy - ly) ** 2
                            if best is None or d2 < best[0]: best = (d2, k)
                        cellmat[row + i] = best[1] + 1 if best and best[0] < 36 else ch['dm']
        if fl == 1 and stair_hole:
            i0, i1 = cell_range(stair_hole[0], stair_hole[2], gx0, nx); j0, j1 = cell_range(stair_hole[1], stair_hole[3], gy0, ny)
            for j in range(j0, j1 + 1):
                for i in range(i0, i1 + 1): cellmat[j * nx + i] = 0
        active = {}; rects = []
        for j in range(ny + 1):
            now = {}
            if j < ny:
                row = j * nx; i = 0
                while i < nx:
                    m = cellmat[row + i]
                    if m:
                        i0 = i
                        while i < nx and cellmat[row + i] == m: i += 1
                        now[(m, i0, i)] = active.get((m, i0, i), j)
                    else: i += 1
            for k, j0 in active.items():
                if k not in now: rects.append((k, j0, j))
            active = now
        for (m, i0, i1), j0, j1 in rects:
            S.flat_grid((sec[fl], 'arch', mat_names[m - 1]), gx0 + i0 * CELL, gy0 + j0 * CELL, gx0 + i1 * CELL, gy0 + j1 * CELL,
                        zbase[fl] + cfg['FLOOR_FINISH'])
        n_rooms += len(okc)
    info['recintos'] = n_rooms
    # --- baranda alrededor del hueco de la escalera (planta alta); queda libre el lado por donde se llega
    if stair_hole and house[1]:
        kb = ('alta', 'arch', 'baranda'); z0 = H2 + cfg['FLOOR_FINISH']; hx0, hy0, hx1, hy1 = stair_hole; t = 0.04; ph = 1.05
        sides = {'x0': (hx0, hy0, hx0 + t, hy1), 'x1': (hx1 - t, hy0, hx1, hy1), 'y0': (hx0, hy0, hx1, hy0 + t), 'y1': (hx0, hy1 - t, hx1, hy1)}
        free = None
        if stair_end:
            ax, e = stair_end
            free = ('x1' if abs(e - hx1) < abs(e - hx0) else 'x0') if ax == 'x' else ('y1' if abs(e - hy1) < abs(e - hy0) else 'y0')
        for name, (a0, b0, a1, b1) in sides.items():
            if name == free: continue
            S.box(kb, a0, b0, a1, b1, z0 + ph - 0.04, z0 + ph); S.box(kb, a0, b0, a1, b1, z0 + 0.5, z0 + 0.53)
            n = max(2, int(math.hypot(a1 - a0, b1 - b0) / 0.9) + 1)
            for q in range(n + 1):
                u = q / n; px_ = a0 + (a1 - a0 - t) * u if a1 - a0 > t * 1.5 else a0; py_ = b0 + (b1 - b0 - t) * u if b1 - b0 > t * 1.5 else b0
                S.box(kb, px_, py_, px_ + t, py_ + t, z0, z0 + ph)

    # --- pérgolas
    for fl in (0, 1):
        for e in L(fl, 'PERGOLAS'):
            k = (sec[fl], 'arch', 'madera')
            zp = zbase[fl] + cfg['PERGOLA_Z']
            if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 4:
                x0, y0, x1, y1 = bbox(e['p'])
                S.box(k, x0, y0, x1, y0 + 0.1, zp, zp + 0.18); S.box(k, x0, y1 - 0.1, x1, y1, zp, zp + 0.18)
                S.box(k, x0, y0, x0 + 0.1, y1, zp, zp + 0.18); S.box(k, x1 - 0.1, y0, x1, y1, zp, zp + 0.18)
                if (x1 - x0) >= (y1 - y0):
                    n = max(1, int((x1 - x0) / 0.3))
                    for i in range(n): S.box(k, x0 + i * (x1 - x0) / n, y0, x0 + i * (x1 - x0) / n + 0.08, y1, zp + 0.18, zp + 0.25)
                else:
                    n = max(1, int((y1 - y0) / 0.3))
                    for i in range(n): S.box(k, x0, y0 + i * (y1 - y0) / n, x1, y0 + i * (y1 - y0) / n + 0.08, zp + 0.18, zp + 0.25)
            elif e['t'] == 'CIRCLE':
                S.cyl(k, e['c'][0], e['c'][1], e['r'], zbase[fl], (H2 - T) if fl == 0 else zp + 0.18, 8)

    # --- barandas (capa BARANDAS): postes + pasamanos + travesaños (vidrio sobre terrazas; sin vidrio en la piscina)
    for fl in (0, 1):
        kbr = (sec[fl], 'arch', 'baranda')
        for e in L(fl, 'BARANDAS'):
            if 'p' not in e: continue
            pts = e['p']; en_pool = bool(fl == 0 and pool_in and pool_in[0] - 0.05 <= pts[0][0] <= pool_in[2] + 0.05 and pool_in[1] - 0.05 <= pts[0][1] <= pool_in[3] + 0.05)
            zb = -(zone_at(pts[0][0] + 0.3, (pts[0][1] + pts[1][1]) / 2) or 0.4) if en_pool else zbase[fl] + (cfg['FLOOR_FINISH'] if fl else 0)
            hh = 1.0
            for a, b in zip(pts, pts[1:]):
                Ls = math.hypot(b[0] - a[0], b[1] - a[1]); n = max(1, math.ceil(Ls / 1.2))
                for q in range(n + 1):
                    u = q / n; px_, py_ = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
                    S.box(kbr, px_ - 0.025, py_ - 0.025, px_ + 0.025, py_ + 0.025, zb, zb + hh)
                S.seg_prism(kbr, a, b, 0.06, zb + hh - 0.03, zb + hh + 0.02)
                S.seg_prism(kbr, a, b, 0.03, zb + hh * 0.5, zb + hh * 0.5 + 0.03); S.seg_prism(kbr, a, b, 0.03, zb + 0.15, zb + 0.18)
                if en_pool: S.seg_prism(kbr, a, b, 0.03, zb + hh * 0.75, zb + hh * 0.75 + 0.03)
                else: S.seg_prism((sec[fl], 'arch', 'vidrio'), a, b, 0.01, zb + 0.2, zb + hh - 0.05)

    # --- portones
    for fl in (0, 1):
        for e in L(fl, 'PORTONES'):
            if e['t'] == 'LINE':
                S.seg_prism((sec[fl], 'arch', 'porton'), e['p'][0], e['p'][1], 0.08, zbase[fl], zbase[fl] + cfg['GATE_H'])

    # --- vegetación
    for fl in (0, 1):
        for e in L(fl, 'VEGETACION'):
            if e['t'] != 'CIRCLE': continue
            (cx, cy), r = e['c'], e['r']; z = zbase[fl]; k = lambda m: (sec[fl], 'veg', m)
            if r >= 0.4:
                h = 2.0 + r * 2
                S.cyl(k('tronco'), cx, cy, 0.08 + r * 0.1, z, z + h, 8)
                S.sphere(k('copa'), cx, cy, z + h + r, r * 2.2, r * 1.8)
            elif r >= 0.2:
                S.sphere(k('arbusto'), cx, cy, z + r * 0.8, r * 1.3, r * 1.0)
            else:
                S.sphere(k('arbusto'), cx, cy, z + 0.12, max(r, 0.1), 0.12, 6, 4)

    # --- mobiliario y sanitarios (piezas con forma, orientadas según el muro más cercano)
    def pdist(x, y, r):
        dx = max(r[0] - x, 0, x - r[2]); dy = max(r[1] - y, 0, y - r[3]); return math.hypot(dx, dy)
    def wall_d(fl, x, y):
        return min((pdist(x, y, r) for r, m, H in wall_rects[fl] if H >= 1.8), default=9.0)
    def wall_side(fl, r):
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        c = {'W': wall_d(fl, r[0] - 0.03, cy), 'E': wall_d(fl, r[2] + 0.03, cy), 'S': wall_d(fl, cx, r[1] - 0.03), 'N': wall_d(fl, cx, r[3] + 0.03)}
        side = min(c, key=c.get); return side, c[side]
    cur_fl = [0]
    def place(r, side):
        x0, y0, x1, y1 = r
        D, Ln = ((x1 - x0), (y1 - y0)) if side in 'WE' else ((y1 - y0), (x1 - x0))
        def bl(u0, u1, v0, v1, za, zb, mat, z=0.0, fl_=None):
            if side == 'W': bx = (x0 + u0, y0 + v0, x0 + u1, y0 + v1)
            elif side == 'E': bx = (x1 - u1, y0 + v0, x1 - u0, y0 + v1)
            elif side == 'S': bx = (x0 + v0, y0 + u0, x0 + v1, y0 + u1)
            else: bx = (x0 + v0, y1 - u1, x0 + v1, y1 - u0)
            S.box((sec[cur_fl[0]], 'mob', mat), bx[0], bx[1], bx[2], bx[3], z + za, z + zb)
        def pt(u, v, zz):
            if side == 'W': return (x0 + u, y0 + v, zz)
            if side == 'E': return (x1 - u, y0 + v, zz)
            if side == 'S': return (x0 + v, y0 + u, zz)
            return (x0 + v, y1 - u, zz)
        return D, Ln, bl, pt
    def seg_hits_rect(ax, ay, bx, by, r):
        t0, t1 = 0.0, 1.0; dx, dy = bx - ax, by - ay
        for p_, q_ in ((-dx, ax - r[0]), (dx, r[2] - ax), (-dy, ay - r[1]), (dy, r[3] - ay)):
            if abs(p_) < 1e-12:
                if q_ < 0: return False
            else:
                t = q_ / p_
                if p_ < 0: t0 = max(t0, t)
                else: t1 = min(t1, t)
                if t0 > t1: return False
        return True
    def label_near(fl, x, y, maxd=5.0):
        best = None
        for t, lx, ly in labels[fl]:
            d = math.hypot(lx - x, ly - y)
            if d < maxd and (best is None or d < best[0]) and not any(
                    H >= 1.8 and seg_hits_rect(x, y, lx, ly, r) for r, m, H in wall_rects[fl]): best = (d, t)
        return best[1] if best else ''
    import re as _re
    def rect_poly_rot(cx, cy, ux, uy, hl, ht):
        vx, vy = -uy, ux
        return [(cx + ux * ht + vx * hl, cy + uy * ht + vy * hl), (cx + ux * ht - vx * hl, cy + uy * ht - vy * hl),
                (cx - ux * ht - vx * hl, cy - uy * ht - vy * hl), (cx - ux * ht + vx * hl, cy - uy * ht + vy * hl)]

    def build_bed(bl, D, Ln, z):
        bl(0.0, D, 0.0, Ln, 0.10, 0.30, 'cabecera', z); bl(0.0, 0.09, -0.04, Ln + 0.04, 0.0, 1.05, 'cabecera', z)
        bl(0.09, D - 0.03, 0.04, Ln - 0.04, 0.30, 0.50, 'colchon', z)
        bl(D * 0.40, D, 0.0, Ln, 0.30, 0.53, 'cobija', z)
        n = 2 if Ln > 1.3 else 1; w = (Ln - 0.16 - 0.1 * (n - 1)) / n
        for i in range(n):
            v0 = 0.08 + i * (w + 0.1); bl(0.14, 0.52, v0, v0 + w, 0.50, 0.61, 'almohada', z)
    def build_cabinet(bl, D, Ln, z, upper, tall=False):
        if tall:
            bl(0, D, 0, Ln, 0, 2.2, 'gabinete', z); n = max(1, round(Ln / 0.5)); w = Ln / n
            for i in range(n):
                bl(D, D + 0.02, i * w + 0.01, (i + 1) * w - 0.01, 0.05, 2.15, 'puerta', z)
                bl(D + 0.02, D + 0.035, (i + 1) * w - 0.08, (i + 1) * w - 0.065, 0.9, 1.3, 'metal', z)
            return
        bl(0, D - 0.02, 0, Ln, 0.10, 0.86, 'gabinete', z); bl(0.03, D - 0.05, 0, Ln, 0, 0.10, 'baranda', z)
        bl(0, D + 0.02, 0, Ln, 0.86, 0.90, 'encimera', z); n = max(1, round(Ln / 0.55)); w = Ln / n
        for i in range(n):
            bl(D - 0.02, D, i * w + 0.01, (i + 1) * w - 0.01, 0.12, 0.85, 'puerta', z)
            bl(D, D + 0.015, (i + 1) * w - 0.08, (i + 1) * w - 0.065, 0.62, 0.80, 'metal', z)
        if upper:
            bl(0, 0.34, 0, Ln, 1.45, 2.15, 'gabinete', z); m = max(1, round(Ln / 0.55)); w2 = Ln / m
            for i in range(m):
                bl(0.34, 0.355, i * w2 + 0.01, (i + 1) * w2 - 0.01, 1.46, 2.14, 'puerta', z)
                bl(0.355, 0.37, (i + 1) * w2 - 0.08, (i + 1) * w2 - 0.065, 1.45, 1.65, 'metal', z)
    def build_armchair(bl, D, Ln, z):
        bl(0, 0.18, 0, Ln, 0.08, 0.80, 'sofa', z); bl(0.18, D, 0.12, Ln - 0.12, 0.08, 0.40, 'sofa', z)
        bl(0.18, D - 0.04, 0.14, Ln - 0.14, 0.40, 0.50, 'cojin', z)
        for v in (0, Ln - 0.12): bl(0.18, D, v, v + 0.12, 0.08, 0.60, 'sofa', z)
        for u, v in ((0.05, 0.05), (D - 0.1, 0.05), (0.05, Ln - 0.1), (D - 0.1, Ln - 0.1)): bl(u, u + 0.05, v, v + 0.05, 0, 0.08, 'baranda', z)
    def build_tvunit(bl, D, Ln, z):
        bl(0.0, D, 0.0, Ln, 0.18, 0.52, 'puerta', z); bl(0.02, D - 0.03, 0.03, Ln - 0.03, 0.0, 0.18, 'baranda', z)
        n = max(2, round(Ln / 0.7)); w = Ln / n
        for i in range(1, n): bl(D, D + 0.005, i * w - 0.005, i * w + 0.005, 0.2, 0.5, 'baranda', z)
        bl(0.05, 0.11, Ln / 2 - 0.6, Ln / 2 + 0.6, 0.62, 1.30, 'tv', z); bl(0.04, 0.2, Ln / 2 - 0.25, Ln / 2 + 0.25, 0.52, 0.62, 'baranda', z)
    def build_table_low(bl, D, Ln, z, h, top='madera'):
        bl(0, D, 0, Ln, h - 0.04, h, top, z)
        for u, v in ((0.04, 0.04), (D - 0.08, 0.04), (0.04, Ln - 0.08), (D - 0.08, Ln - 0.08)): bl(u, u + 0.04, v, v + 0.04, 0, h - 0.04, 'baranda', z)
        if h < 0.45: bl(0.06, D - 0.06, 0.06, Ln - 0.06, 0.12, 0.14, 'baranda', z)
    def build_bench(bl, D, Ln, z):
        bl(0, D, 0, Ln, 0.18, 0.42, 'sofa', z); bl(0.04, D - 0.04, 0.04, Ln - 0.04, 0.42, 0.48, 'cojin', z)
        for u, v in ((0.05, 0.05), (D - 0.1, 0.05), (0.05, Ln - 0.1), (D - 0.1, Ln - 0.1)): bl(u, u + 0.05, v, v + 0.05, 0, 0.18, 'baranda', z)
    def build_dj(bl, D, Ln, z):
        bl(0, D, 0, Ln, 0, 0.95, 'gabinete', z); bl(-0.02, D + 0.02, -0.02, Ln + 0.02, 0.95, 0.99, 'encimera', z)
        bl(D * .2, D * .8, Ln * .1, Ln * .45, 0.99, 1.03, 'baranda', z); bl(D * .2, D * .8, Ln * .55, Ln * .9, 0.99, 1.03, 'baranda', z)
        for v0 in (-0.5, Ln + 0.12):
            bl(0.05, 0.40, v0, v0 + 0.38, 0, 1.25, 'baranda', z); bl(0.40, 0.42, v0 + 0.04, v0 + 0.34, 0.1, 1.15, 'metal', z)
    def build_toilet(bl, pt, D, Ln, z):
        bl(0.02, 0.2, 0.04, Ln - 0.04, 0.0, 0.3, 'sanitario', z); bl(0.0, 0.2, 0.0, Ln, 0.3, 0.8, 'sanitario', z)
        bl(0.06, 0.14, Ln / 2 - 0.03, Ln / 2 + 0.03, 0.8, 0.83, 'metal', z)
        cu, cv, ru, rv = 0.2 + (D - 0.2) * 0.5, Ln / 2, (D - 0.2) * 0.5, Ln / 2 - 0.01
        ell = lambda k: [pt(cu + ru * k * math.cos(2 * math.pi * i / 14), cv + rv * k * math.sin(2 * math.pi * i / 14), 0)[:2] for i in range(14)]
        S.prism((sec[cur_fl[0]], 'mob', 'sanitario'), ell(0.75), z, z + 0.36)
        S.prism((sec[cur_fl[0]], 'mob', 'sanitario'), ell(1.0), z + 0.36, z + 0.41)
        S.prism((sec[cur_fl[0]], 'mob', 'interior'), ell(0.7), z + 0.41, z + 0.415)
    def build_lounger(bl, pt, D, Ln, z, legs):
        key = lambda m: (sec[cur_fl[0]], 'mob', m)
        for u, v in ((0.05, 0.05), (D - 0.1, 0.05), (0.05, Ln - 0.1), (D - 0.1, Ln - 0.1)): bl(u, u + 0.05, v, v + 0.05, 0, legs, 'madera', z)
        bl(0.02, D - 0.02, 0.02, Ln - 0.02, legs, legs + 0.05, 'madera', z); bl(0.55, D - 0.01, 0.0, Ln, legs + 0.05, legs + 0.15, 'tumbona', z)
        zt = z + legs + 0.15; ub, uf = 0.03, 0.55; rise = 0.40; th = 0.09
        A = lambda u, v, dz: pt(u, v, zt + dz)
        top = [A(uf, 0, 0), A(uf, Ln, 0), A(ub, Ln, rise), A(ub, 0, rise)]
        bot = [A(uf, 0, -th), A(uf, Ln, -th), A(ub, Ln, rise - th), A(ub, 0, rise - th)]
        S.quad(key('tumbona'), *top); S.quad(key('tumbona'), *bot)
        S.quad(key('tumbona'), top[3], top[2], bot[2], bot[3]); S.quad(key('tumbona'), top[0], top[1], bot[1], bot[0])
        S.quad(key('tumbona'), top[0], top[3], bot[3], bot[0]); S.quad(key('tumbona'), top[1], top[2], bot[2], bot[1])
    def build_sofa(bl, D, Ln, z):
        bl(0, 0.22, 0, Ln, 0.0, 0.85, 'sofa', z); bl(0.22, D, 0, Ln, 0.08, 0.42, 'sofa', z)
        bl(0.22, D - 0.03, 0.14, Ln - 0.14, 0.42, 0.53, 'sofa', z)
        for v in (0, Ln - 0.14): bl(0.22, D, v, v + 0.14, 0.42, 0.64, 'sofa', z)
        bl(0.04, D - 0.04, 0.02, 0.12, 0, 0.08, 'baranda', z); bl(0.04, D - 0.04, Ln - 0.12, Ln - 0.02, 0, 0.08, 'baranda', z)

    for fl in (0, 1):
        z = zbase[fl]; mk = lambda m: (sec[fl], 'mob', m); cur_fl[0] = fl
        rects = []; circs = []
        for e in L(fl, 'MOBILIARIO'):
            if e['t'] == 'CIRCLE': circs.append((e['c'], e['r']))
            elif e['t'] == 'LWPOLYLINE' and len(e['p']) >= 3: rects.append(bbox(e['p']))
        tables = [(c, r) for c, r in circs if r >= 0.5]
        mlines = [bbox(e['p']) for e in L(fl, 'MOBILIARIO') if e['t'] == 'LINE']
        sinkrects = [bbox(e['p']) for e in L(fl, 'SANITARIOS') if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 3 and any(c.get('t') == 'CIRCLE' for c in [])] or [bbox(e['p']) for e in L(fl, 'SANITARIOS') if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 3 and 0.3 <= bbox(e['p'])[2] - bbox(e['p'])[0] <= 0.75 and 0.3 <= bbox(e['p'])[3] - bbox(e['p'])[1] <= 0.75]
        def classify(r):
            w, d = r[2] - r[0], r[3] - r[1]; sm, lg = min(w, d), max(w, d)
            lab = label_near(fl, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            bedroom = bool(_re.search(r'\brec\b|estudio|master|dormit|vestidor', lab)); sala = bool(_re.search(r'\bsala\b|estar', lab))
            if sm * lg > 15: return 'platform'
            if 1.6 <= sm and lg <= 2.6 and sm * lg >= 3.0: return 'bed'
            if 0.9 <= sm <= 1.15 and lg >= 3.0: return 'slide'
            if sm * lg < 2.0 and sum(1 for q in mlines if r[0] - .01 <= q[0] and q[2] <= r[2] + .01 and r[1] - .01 <= q[1] and q[3] <= r[3] + .01) >= 3: return 'ladder'
            if 'cocina' in lab and 'cocineta' not in lab:
                if sm <= 0.7 and lg >= 0.6: return 'kitchen'
                if 0.7 < sm <= 1.0 and lg <= 1.0: return 'fridge'
            if 'plazoleta' in lab and 0.5 <= sm <= 0.9 and 1.3 <= lg <= 2.2: return 'dj'
            if not bedroom and 0.55 <= sm <= 0.85 and 1.6 <= lg <= 2.1: return 'lounger'
            if sala:
                if sm <= 0.55 and 1.6 <= lg <= 2.6: return 'tv'
                if 0.8 <= sm <= 1.1 and lg >= 1.6: return 'sofa'
                if 0.7 <= sm and lg <= 0.95: return 'armchair'
                if 0.45 <= sm <= 0.75 and 0.9 <= lg <= 1.5: return 'coffee'
                if 0.3 <= sm and lg <= 0.55: return 'sidetable'
            if sm <= 0.65 and lg >= 0.9 and any(r[0] <= q[0] and q[2] <= r[2] and r[1] <= q[1] and q[3] <= r[3] for q in sinkrects): return 'cabinet'
            if sm <= 0.65 and lg >= 0.9:
                return 'wardrobe' if bedroom and wall_side(fl, r)[1] < 0.25 and lg >= 1.2 else ('cabinet' if wall_side(fl, r)[1] < 0.25 else 'bench')
            if fl == 0 and sm >= 0.3 and lg <= 0.5 and pool_in and zone_at((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) is not None: return 'pooltable'
            if 0.3 <= sm and lg <= 0.7: return 'nightstand'
            return 'generic'
        kinds = [classify(r) for r in rects]
        for i, r_ in enumerate(rects):                                     # plataforma de salida del tobogán
            if kinds[i] == 'slide':
                for j, q_ in enumerate(rects):
                    if kinds[j] in ('generic', 'nightstand') and rarea(q_) < 2 and touches(q_, r_, 0.05): kinds[j] = 'slidetop'
        big = [r for r, k in zip(rects, kinds) if k in ('bed', 'sofa')]
        inside = lambda a, b: a[0] >= b[0] - 1e-6 and a[1] >= b[1] - 1e-6 and a[2] <= b[2] + 1e-6 and a[3] <= b[3] + 1e-6 and a != b
        for r, k in zip(rects, kinds):
            if any(inside(r, B) for B in big): continue            # almohadas y brazos ya van dentro de la pieza
            side, dist = wall_side(fl, r); r_ = r
            if k == 'bed':
                pill = [q for q in rects if inside(q, r)]
                if pill:
                    pcx = sum((q[0] + q[2]) / 2 for q in pill) / len(pill); pcy = sum((q[1] + q[3]) / 2 for q in pill) / len(pill)
                    mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                    side = ('E' if pcx > mx else 'W') if abs(pcx - mx) > abs(pcy - my) else ('N' if pcy > my else 'S')
                D, Ln, bl, pt = place(r, side)
                if min(r[2] - r[0], r[3] - r[1]) > 1.9 or True: build_bed(bl, D, Ln, z)
            elif k in ('kitchen', 'cabinet', 'wardrobe'):
                D, Ln, bl, pt = place(r, side)
                if D > Ln: side = {'W': 'S', 'E': 'S', 'S': 'W', 'N': 'W'}[side]; D, Ln, bl, pt = place(r, side)
                build_cabinet(bl, D, Ln, z, upper=(k == 'kitchen' and dist < 0.15 and Ln >= 1.2), tall=(k == 'wardrobe'))
            elif k == 'fridge':
                D, Ln, bl, pt = place(r, side); bl(0, D, 0, Ln, 0, 1.8, 'metal', z); bl(D, D + 0.005, 0, Ln, 1.05, 1.07, 'baranda', z)
                bl(D, D + 0.03, 0.06, 0.09, 1.1, 1.5, 'baranda', z); bl(D, D + 0.03, 0.06, 0.09, 0.6, 0.95, 'baranda', z)
            elif k in ('sofa', 'armchair'):
                foc = None
                if k == 'sofa' and 'tv' in kinds:
                    q = rects[kinds.index('tv')]; foc = ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
                if foc is None and 'coffee' in kinds:
                    foc = min((((q[0] + q[2]) / 2, (q[1] + q[3]) / 2) for q, kk in zip(rects, kinds) if kk == 'coffee'),
                              key=lambda c: math.hypot(c[0] - (r[0] + r[2]) / 2, c[1] - (r[1] + r[3]) / 2))
                if foc:
                    ddx, ddy = foc[0] - (r[0] + r[2]) / 2, foc[1] - (r[1] + r[3]) / 2
                    side = ('W' if ddx > 0 else 'E') if abs(ddx) > abs(ddy) else ('S' if ddy > 0 else 'N')
                D, Ln, bl, pt = place(r, side); (build_sofa if k == 'sofa' else build_armchair)(bl, D, Ln, z)
            elif k == 'tv':
                D, Ln, bl, pt = place(r, side)
                if D > Ln: side = {'W': 'S', 'E': 'S', 'S': 'W', 'N': 'W'}[side]; D, Ln, bl, pt = place(r, side)
                build_tvunit(bl, D, Ln, z)
            elif k in ('coffee', 'sidetable'):
                D, Ln, bl, pt = place(r, side); build_table_low(bl, D, Ln, z, 0.40 if k == 'coffee' else 0.50, 'madera' if k == 'coffee' else 'cojin')
            elif k == 'bench':
                D, Ln, bl, pt = place(r, side); build_bench(bl, D, Ln, z)
            elif k == 'dj':
                D, Ln, bl, pt = place(r, side)
                if D > Ln: side = {'W': 'S', 'E': 'S', 'S': 'W', 'N': 'W'}[side]; D, Ln, bl, pt = place(r, side)
                build_dj(bl, D, Ln, z)
            elif k == 'pooltable':
                cxm, cym = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2; zz = z - (zone_at(cxm, cym) or 0.0)
                S.cyl(mk('madera'), cxm, cym, 0.2, zz + 0.0, zz + 0.03, 12); S.cyl(mk('metal'), cxm, cym, 0.035, zz + 0.03, zz + 0.5, 8); S.cyl(mk('madera'), cxm, cym, 0.22, zz + 0.5, zz + 0.54, 14)
            elif k == 'lounger':
                cxl, cyl = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                dwat = zone_at(cxl, cyl) if fl == 0 else None
                ln_ = [q for q in mlines if r[0] - .01 <= q[0] and q[2] <= r[2] + .01 and r[1] - .01 <= q[1] and q[3] <= r[3] + .01]
                horiz = (r[2] - r[0]) >= (r[3] - r[1])
                pcx, pcy = ((pool_in[0] + pool_in[2]) / 2, (pool_in[1] + pool_in[3]) / 2) if pool_in else (None, None)
                if pool_in and fl == 0 and math.hypot(cxl - pcx, cyl - pcy) < 14:    # el respaldo queda del lado opuesto a la piscina: miran hacia ella
                    side = (('E' if cxl > pcx else 'W') if horiz else ('N' if cyl > pcy else 'S'))
                elif ln_:
                    q = ln_[0]; qc = ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
                    side = (('W' if qc[0] < cxl else 'E') if horiz else ('S' if qc[1] < cyl else 'N'))
                else: side = 'W' if horiz else 'S'
                D, Ln, bl, pt = place(r, side)
                build_lounger(bl, pt, D, Ln, z - (dwat or 0.0), (dwat - 0.01) if dwat else 0.18)
            elif k == 'platform':
                ph = cfg['PLAZA_H']; kp = (sec[fl], 'arch', 'tarima'); X0_, Y0_, X1_, Y1_ = r
                cuts = [q for q in (plaza_stairs if fl == 0 else []) if X0_ - .01 <= q[0] and q[2] <= X1_ + .01 and Y0_ - .01 <= q[1] and q[3] <= Y1_ + .01]
                if cuts:
                    c = cuts[0]
                    S.box(kp, X0_, Y0_, c[0], Y1_, z, z + ph); S.box(kp, c[2], Y0_, X1_, Y1_, z, z + ph)
                    S.box(kp, c[0], c[3], c[2], Y1_, z, z + ph)
                    if c[1] > Y0_ + 1e-6: S.box(kp, c[0], Y0_, c[2], c[1], z, z + ph)
                else: S.box(kp, *r, z, z + ph)
                if Y1_ >= py1 - 0.6:
                    xm = (X0_ + X1_) / 2; ys = py1 - 0.24; ks_ = (sec[fl], 'arch', 'baranda')
                    S.box(ks_, xm - 1.85, ys, xm + 1.85, ys + 0.04, z + 0.55, z + 2.35)
                    S.box((sec[fl], 'arch', 'pantalla'), xm - 1.8, ys - 0.02, xm + 1.8, ys + 0.01, z + 0.6, z + 2.3)
            elif k in ('slide', 'ladder', 'slidetop'):
                pass
            elif k == 'nightstand':
                D, Ln, bl, pt = place(r, side); bl(0, D, 0, Ln, 0.05, 0.50, 'mueble', z); bl(-0.01, D + 0.01, -0.01, Ln + 0.01, 0.50, 0.53, 'madera', z)
                bl(D, D + 0.01, 0.04, Ln - 0.04, 0.30, 0.46, 'madera', z); bl(D, D + 0.01, 0.04, Ln - 0.04, 0.10, 0.27, 'madera', z)
            else:
                S.box(mk('mueble'), *r_, z, z + cfg['FURN_H'])
        for r, k in zip(rects, kinds):                                     # tobogán: torre + plataforma + canal sobre la piscina
            if k != 'slide': continue
            top = next((q for q, kk in zip(rects, kinds) if kk == 'slidetop'), None); lad = next((q for q, kk in zip(rects, kinds) if kk == 'ladder'), None)
            kb = ('baja', 'arch', 'metal'); Zp = 1.45
            horiz = (r[2] - r[0]) >= (r[3] - r[1])
            if top: hi = ('E' if top[0] >= r[2] - 0.05 else 'W') if horiz else ('N' if top[1] >= r[3] - 0.05 else 'S')
            else: hi = 'E' if horiz else 'N'
            D, Ln, bl, pt = place(r, hi)
            N = 18; ze = 0.25
            zc = lambda t: ze + (Zp - ze) * (1 - t * t * (3 - 2 * t))
            def sbox(ua, ub, va, vb, d0, d1, mat):
                za, zb = zc(ua / D), zc(ub / D); key = ('baja', 'arch', mat)
                P = lambda u, v, zz: pt(u, v, zz)
                t00, t10, t11, t01 = P(ua, va, za + d1), P(ub, va, zb + d1), P(ub, vb, zb + d1), P(ua, vb, za + d1)
                b00, b10, b11, b01 = P(ua, va, za + d0), P(ub, va, zb + d0), P(ub, vb, zb + d0), P(ua, vb, za + d0)
                S.quad(key, t00, t10, t11, t01); S.quad(key, b00, b01, b11, b10)
                S.quad(key, t00, b00, b10, t10); S.quad(key, t01, t11, b11, b01)
                S.quad(key, t00, t01, b01, b00); S.quad(key, t10, b10, b11, t11)
            for i in range(N):
                ua, ub = D * i / N, D * (i + 1) / N
                sbox(ua, ub, 0.0, Ln, -0.06, 0.0, 'tobogan')
                sbox(ua, ub, 0.0, 0.08, -0.06, 0.20, 'tobogan_b'); sbox(ua, ub, Ln - 0.08, Ln, -0.06, 0.20, 'tobogan_b')
            for u in [1.0 + 1.3 * j for j in range(4)]:
                x_, y_, _ = pt(u, Ln / 2, 0)
                if (not pool_in or not (pool_in[0] <= x_ <= pool_in[2] and pool_in[1] <= y_ <= pool_in[3])) and zc(u / D) > 0.5:
                    S.cyl(kb, x_, y_, 0.05, 0, zc(u / D) - 0.06, 8)
            if top:
                S.box(('baja', 'arch', 'tobogan_b'), *top, Zp - 0.1, Zp)
                for cxp, cyp in ((top[0] + .05, top[1] + .05), (top[2] - .05, top[1] + .05), (top[0] + .05, top[3] - .05), (top[2] - .05, top[3] - .05)):
                    S.cyl(kb, cxp, cyp, 0.05, 0, Zp + 0.9, 8)
                near = lambda a, b, c, d_, q_: q_ is not None and (min(a, c) <= q_[2] + 0.12 and max(a, c) >= q_[0] - 0.12 and min(b, d_) <= q_[3] + 0.12 and max(b, d_) >= q_[1] - 0.12)
                for (ax, ay, bx, by) in ((top[0], top[1], top[2], top[1]), (top[2], top[1], top[2], top[3]), (top[2], top[3], top[0], top[3]), (top[0], top[3], top[0], top[1])):
                    mxp, myp = (ax + bx) / 2, (ay + by) / 2
                    if near(mxp, myp, mxp, myp, r) or near(mxp, myp, mxp, myp, lad): continue
                    for zr0, zr1 in ((Zp + 0.85, Zp + 0.9), (Zp + 0.45, Zp + 0.49)):
                        S.box(kb, min(ax, bx) - 0.02, min(ay, by) - 0.02, max(ax, bx) + 0.02, max(ay, by) + 0.02, zr0, zr1)
            if lad:
                nl = max(2, sum(1 for q in mlines if lad[0] - .01 <= q[0] and q[2] <= lad[2] + .01 and lad[1] - .01 <= q[1] and q[3] <= lad[3] + .01))
                lh = (lad[2] - lad[0]) >= (lad[3] - lad[1]); toward = top or r
                up = (1 if (toward[0] + toward[2]) / 2 > (lad[0] + lad[2]) / 2 else -1) if lh else (1 if (toward[1] + toward[3]) / 2 > (lad[1] + lad[3]) / 2 else -1)
                lo, hi_ = (lad[0], lad[2]) if lh else (lad[1], lad[3]); ln_ = hi_ - lo
                for kk in range(nl):
                    a = lo + (kk * ln_ / nl if up > 0 else (nl - kk - 1) * ln_ / nl); b = a + ln_ / nl
                    zt_ = (kk + 1) * Zp / (nl + 1)
                    if lh: S.box(kb, a, lad[1], b, lad[3], 0, zt_)
                    else: S.box(kb, lad[0], a, lad[2], b, 0, zt_)
        for (cx, cy), r in circs:
            if r >= 0.5:
                S.cyl(mk('mesa'), cx, cy, r, z + cfg['TABLE_H'] - 0.05, z + cfg['TABLE_H'], 20); S.cyl(mk('mesa'), cx, cy, 0.06, z, z + cfg['TABLE_H'] - 0.05, 6)
                S.cyl(mk('mesa'), cx, cy, min(0.3, r * 0.5), z, z + 0.03, 10)
            elif r >= 0.17:
                S.cyl(mk('silla'), cx, cy, r * 0.92, z + 0.41, z + cfg['CHAIR_H'] + 0.02, 8); S.cyl(mk('silla'), cx, cy, 0.03, z, z + 0.41, 5)
                tgt = min(tables, key=lambda t: math.hypot(t[0][0] - cx, t[0][1] - cy), default=None)
                if tgt and math.hypot(tgt[0][0] - cx, tgt[0][1] - cy) < tgt[1] + 1.2: ux, uy = cx - tgt[0][0], cy - tgt[0][1]
                else:
                    sd, _ = wall_side(fl, (cx - .1, cy - .1, cx + .1, cy + .1)); ux, uy = {'W': (-1, 0), 'E': (1, 0), 'S': (0, -1), 'N': (0, 1)}[sd]
                n_ = math.hypot(ux, uy) or 1; ux, uy = ux / n_, uy / n_
                S.prism(mk('silla'), rect_poly_rot(cx + ux * r * 0.85, cy + uy * r * 0.85, ux, uy, r * 0.85, 0.02), z + 0.45, z + 0.88)
            else:
                S.cyl(mk('mueble'), cx, cy, max(r, 0.05), z, z + 0.3, 6)

        # sanitarios
        sk = mk('sanitario'); mm = mk('metal')
        diag = [bbox(e['p']) for e in L(fl, 'SANITARIOS') if e['t'] == 'LINE' and abs(e['p'][0][0] - e['p'][1][0]) > 0.3 and abs(e['p'][0][1] - e['p'][1][1]) > 0.3]
        srects = [bbox(e['p']) for e in L(fl, 'SANITARIOS') if e['t'] == 'LWPOLYLINE' and len(e['p']) >= 3]
        scircs = [(e['c'], e['r']) for e in L(fl, 'SANITARIOS') if e['t'] == 'CIRCLE']
        def near_box(a, b, tol=0.06): return all(abs(x - y) < tol for x, y in zip(a, b))
        seen = []
        for r in srects:
            if any(near_box(r, q, 0.01) for q in seen): continue
            if any(q != r and q[0] <= r[0] + 1e-6 and q[1] <= r[1] + 1e-6 and q[2] >= r[2] - 1e-6 and q[3] >= r[3] - 1e-6 and not any(near_box(q, dd) for dd in diag) for q in srects) and not any(near_box(r, dd) for dd in diag): continue
            seen.append(r); w, d = r[2] - r[0], r[3] - r[1]; sm, lg = min(w, d), max(w, d)
            side, dist = wall_side(fl, r); D, Ln, bl, pt = place(r, side)
            cin = [c for c in scircs if r[0] < c[0][0] < r[2] and r[1] < c[0][1] < r[3]]
            if any(near_box(r, q) for q in diag):                           # ducha: receptáculo + vidrio en lados libres + grifería
                S.box(mm if False else mk('ceramica_bano'), r[0], r[1], r[2], r[3], z, z + 0.07); S.cyl(mm, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, 0.04, z + 0.07, z + 0.075, 8)
                gz = z + 0.07
                mids = {'W': (r[0] - .03, (r[1] + r[3]) / 2), 'E': (r[2] + .03, (r[1] + r[3]) / 2), 'S': ((r[0] + r[2]) / 2, r[1] - .03), 'N': ((r[0] + r[2]) / 2, r[3] + .03)}
                walled = [sd_ for sd_ in 'WESN' if wall_d(fl, *mids[sd_]) <= 0.12]
                for sd, box_ in (('W', (r[0] - 0.01, r[1], r[0] + 0.01, r[3])), ('E', (r[2] - 0.01, r[1], r[2] + 0.01, r[3])),
                                 ('S', (r[0], r[1] - 0.01, r[2], r[1] + 0.01)), ('N', (r[0], r[3] - 0.01, r[2], r[3] + 0.01))):
                    if sd in walled: continue
                    if len(walled) == 1 and (sd in 'WE') == (walled[0] in 'WE'): continue     # con un solo muro: vidrio solo en los laterales, frente abierto
                    S.box(mk('vidrio'), *box_, gz, gz + 1.95)
                sdx = {'W': (r[0] + .06, r[1] + .1, r[0] + .1, r[3] - .1), 'E': (r[2] - .1, r[1] + .1, r[2] - .06, r[3] - .1),
                       'S': (r[0] + .1, r[1] + .06, r[2] - .1, r[1] + .1), 'N': (r[0] + .1, r[3] - .1, r[2] - .1, r[3] - .06)}[side]
                S.box(mm, *sdx, z + 1.0, z + 1.04); S.cyl(mm, (sdx[0] + sdx[2]) / 2, (sdx[1] + sdx[3]) / 2, 0.1, z + 2.0, z + 2.03, 10)
            elif lg >= 1.4 and sm >= 0.75:                                   # bañera
                S.box(sk, *r, z, z + 0.55)
                S.box(mk('interior'), r[0] + .07, r[1] + .07, r[2] - .07, r[3] - .07, z + 0.5, z + 0.56)
            elif 0.34 <= sm <= 0.46 and 0.6 <= lg <= 0.8 and not cin:       # inodoro completo
                build_toilet(bl, pt, D, Ln, z)
            elif 0.26 <= sm <= 0.34 and 0.30 <= lg <= 0.38 and not cin:     # orinal de pared
                bl(0.0, D * 0.55, Ln * 0.1, Ln * 0.9, 0.5, 1.05, 'sanitario', z); bl(D * 0.5, D, Ln * 0.2, Ln * 0.8, 0.45, 0.6, 'sanitario', z)
                bl(0.0, 0.05, Ln * 0.3, Ln * 0.7, 1.05, 1.2, 'metal', z); bl(D * 0.1, D * 0.5, Ln * 0.3, Ln * 0.7, 0.5, 0.52, 'interior', z)
            elif sm <= 0.5 and lg <= 0.55 and not cin:                        # cisterna
                bl(0, D, 0, Ln, 0, 0.78, 'sanitario', z); bl(-0.01, D + 0.01, -0.01, Ln + 0.01, 0.78, 0.82, 'sanitario', z); bl(D * .4, D * .6, Ln * .45, Ln * .55, 0.82, 0.85, 'metal', z)
            elif cin or (0.4 <= sm and lg <= 1.2):                            # lavamanos
                if not any(inside(r, q) for q in rects): bl(0.0, D * 0.4, Ln * .3, Ln * .7, 0, 0.85, 'sanitario', z)
                bl(0, D, 0, Ln, 0.85, 0.93, 'sanitario', z); bl(0.05, D - 0.05, 0.05, Ln - 0.05, 0.93, 0.935, 'interior', z)
                bl(0.02, 0.08, Ln / 2 - 0.02, Ln / 2 + 0.02, 0.93, 1.08, 'metal', z); bl(0.02, 0.2, Ln / 2 - 0.015, Ln / 2 + 0.015, 1.06, 1.08, 'metal', z)
            else:
                S.box(sk, *r, z, z + cfg['SANIT_H'])
        for (cx, cy), r in scircs:
            if any(r_[0] < cx < r_[2] and r_[1] < cy < r_[3] for r_ in srects): continue        # desagües dentro de piezas
            if r < 0.15: S.cyl(mm, cx, cy, r, z, z + 0.02, 8); continue
            sd, _ = wall_side(fl, (cx - .1, cy - .1, cx + .1, cy + .1)); ux, uy = {'W': (-1, 0), 'E': (1, 0), 'S': (0, -1), 'N': (0, 1)}[sd]
            S.cyl(sk, cx, cy, r * 0.8, z, z + 0.36, 10)                                          # base
            S.prism(sk, rect_poly_rot(cx - ux * r * 0.45, cy - uy * r * 0.45, ux, uy, r * 0.82, r * 0.5), z + 0.36, z + 0.42)
            S.cyl(sk, cx, cy, r, z + 0.36, z + 0.42, 12); S.cyl(mk('interior'), cx, cy, r * 0.7, z + 0.42, z + 0.425, 10)

        # hojas de puerta (en posición abierta, tal como las dibuja el DXF)
        for e in L(fl, 'PUERTAS'):
            if e['t'] != 'ARC': continue
            cx, cy = e['c']; r = e['r']; a1, a2 = map(math.radians, e['a'])
            ends = [(cx + r * math.cos(a1), cy + r * math.sin(a1)), (cx + r * math.cos(a2), cy + r * math.sin(a2))]
            op = [en for en in ends if not find_wall(fl, en[0], en[1], 0.12)]
            if len(op) != 1 or not find_wall(fl, cx, cy, 0.15) and not any(find_wall(fl, en[0], en[1], 0.12) for en in ends): continue
            en = op[0]; t = 0.04
            if abs(en[0] - cx) < abs(en[1] - cy):
                S.box(mk('puerta'), cx - t / 2, min(cy, en[1]), cx + t / 2, max(cy, en[1]), z + 0.02, z + cfg['DOOR_H'] - 0.05)
            else:
                S.box(mk('puerta'), min(cx, en[0]), cy - t / 2, max(cx, en[0]), cy + t / 2, z + 0.02, z + cfg['DOOR_H'] - 0.05)

    # --- autos: una camioneta y un SUV sobre cada huella dibujada en AUTOS (frente hacia el oeste)
    def build_car(fl, bx0, by0, bx1, by1, kind, z):
        Lc = bx1 - bx0; k = Lc / 4.5; W = by1 - by0
        K = lambda m: (sec[fl], 'mob', m)
        pc = S.mat(0x2f3f58 if kind == 'suv' else 0xb8c0c8)
        paint, glass, tire = K(pc), K(S.mat(0x16202b)), K('rueda')
        hub, light, red, dark = K(S.mat(0xc8ccd0)), K(S.mat(0xfff3c4)), K(S.mat(0xc21f1f)), K(S.mat(0x15161a))
        X = lambda u: bx0 + u * k
        def prof(pts): return [(X(u), z + h) for u, h in pts]
        ya, yb = by0 + 0.06, by1 - 0.06
        if kind == 'suv':
            S.profile(paint, prof([(0.05, 0.30), (0.0, 0.55), (0.1, 0.84), (1.25, 0.98), (4.35, 1.05), (4.5, 0.85), (4.45, 0.35), (4.3, 0.30)]), ya, yb)
            S.profile(glass, prof([(1.25, 0.98), (2.0, 1.52), (3.95, 1.55), (4.4, 1.1), (4.35, 0.98)]), ya + 0.07, yb - 0.07)
            S.profile(paint, prof([(1.95, 1.50), (2.0, 1.56), (4.0, 1.58), (4.05, 1.50)]), ya + 0.05, yb - 0.05)
            for u0_, u1_ in ((2.9, 3.02), (1.95, 2.07), (3.9, 4.02)):                    # pilares
                for yy in (ya + 0.04, yb - 0.11): S.box(paint, X(u0_), yy, X(u1_), yy + 0.07, z + 1.0, z + 1.52)
            S.box(paint, X(2.0), ya + 0.1, X(3.95), yb - 0.1, z + 1.58, z + 1.62)        # barras de techo
        else:
            S.profile(paint, prof([(0.05, 0.30), (0.0, 0.55), (0.1, 0.84), (1.3, 0.98), (3.05, 1.0), (3.05, 0.86), (4.5, 0.86), (4.45, 0.35), (4.3, 0.30)]), ya, yb)
            S.profile(glass, prof([(1.3, 0.98), (1.95, 1.62), (2.9, 1.65), (3.05, 1.0)]), ya + 0.07, yb - 0.07)
            S.profile(paint, prof([(1.9, 1.60), (1.95, 1.68), (2.95, 1.70), (3.0, 1.60)]), ya + 0.05, yb - 0.05)
            for u0_, u1_ in ((2.0, 2.1), (2.9, 3.03)):
                for yy in (ya + 0.04, yb - 0.11): S.box(paint, X(u0_), yy, X(u1_), yy + 0.07, z + 1.0, z + 1.62)
            S.box(paint, X(3.05), ya, X(4.5), ya + 0.08, z + 0.86, z + 1.12); S.box(paint, X(3.05), yb - 0.08, X(4.5), yb, z + 0.86, z + 1.12)
            S.box(paint, X(4.4), ya, X(4.5), yb, z + 0.86, z + 1.1); S.box(dark, X(3.1), ya + 0.08, X(4.4), yb - 0.08, z + 0.80, z + 0.88)
        S.box(light, X(0.0), ya + 0.1, X(0.05), ya + 0.45, z + 0.66, z + 0.78); S.box(light, X(0.0), yb - 0.45, X(0.05), yb - 0.1, z + 0.66, z + 0.78)
        S.box(dark, X(-0.01), ya + 0.5, X(0.04), yb - 0.5, z + 0.5, z + 0.7)                  # parrilla
        S.box(dark, X(-0.03), ya + 0.05, X(0.1), yb - 0.05, z + 0.3, z + 0.45)                # parachoques delantero
        S.box(dark, X(4.45), ya + 0.05, X(4.53), yb - 0.05, z + 0.3, z + 0.45)
        S.box(red, X(4.47), ya + 0.08, X(4.51), ya + 0.4, z + 0.62, z + 0.78); S.box(red, X(4.47), yb - 0.4, X(4.51), yb - 0.08, z + 0.62, z + 0.78)
        for yy in (ya + 0.0, yb - 0.1): S.box(paint, X(1.35), yy - 0.07 if yy < by0 + 0.5 else yy + 0.07 - 0.0, X(1.5), yy + 0.1 - 0.07 if yy < by0 + 0.5 else yy + 0.17, z + 1.0, z + 1.1)   # retrovisores
        for ucx in (0.95, 3.65):
            for y0_, y1_ in ((by0, by0 + 0.27), (by1 - 0.27, by1)):
                ph = [(X(ucx) + 0.37 * math.cos(2 * math.pi * i_ / 14), z + 0.37 + 0.37 * math.sin(2 * math.pi * i_ / 14)) for i_ in range(14)]
                S.profile(tire, ph, y0_, y1_)
                hp = [(X(ucx) + 0.2 * math.cos(2 * math.pi * i_ / 10), z + 0.37 + 0.2 * math.sin(2 * math.pi * i_ / 10)) for i_ in range(10)]
                yo = y0_ - 0.01 if y0_ == by0 else y1_ - 0.01
                S.profile(hub, hp, yo, yo + 0.02)
    cars = []
    for fl in (0, 1):
        for e in L(fl, 'AUTOS'):
            if e['t'] == 'LWPOLYLINE' and abs(area2(e['p'])) / 2 > 4: cars.append((fl, bbox(e['p'])))
    for n_, (fl, b) in enumerate(sorted(cars, key=lambda c: -c[1][1])):
        build_car(fl, *b, 'suv' if n_ % 2 == 0 else 'pickup', zbase[fl])

    info['house'] = house
    info['escaleras'] = (len(flights), len(landings))
    return S, info

# ───────────────────────── SALIDA HTML ───────────────────────────────────────

# ───────────────────────── PLANO (SVG del DXF) ───────────────────────────────
PLAN_STYLE = {   # capa: (trazo, relleno, grosor)
    'MUROS': ('#1d1d1f', '#1d1d1f', .05), 'MUROS_CERCO': ('#555', '#555', .04), 'TABIQUES': ('#b8392b', '#b8392b', .03),
    'SANITARIOS': ('#2459c9', None, .02), 'MOBILIARIO': ('#2e8b57', None, .02), 'PUERTAS': ('#e08a00', None, .025),
    'VENTANAS': ('#16a5c7', None, .03), 'PISCINA': ('#1990c9', None, .03), 'PISCINA_FONDO': ('#1990c9', '#bfe6f6', .02),
    'VEGETACION': ('#3a9a3a', None, .02), 'CESPED': ('#7fb069', '#d6ecc4', .02), 'CAMINITOS': ('#a58f6b', '#e8dcc3', .02),
    'VIALIDAD': ('#777', '#cfcfcf', .02), 'TERRAZA': ('#a07040', '#ecd9bd', .02), 'PERGOLAS': ('#a07040', None, .03),
    'ESCALERAS': ('#6a4fb3', None, .02), 'AUTOS': ('#445', None, .02), 'BARANDAS': ('#8a5a2b', None, .04), 'PARCELA': ('#d4452f', None, .06),
    'PORTONES': ('#333', None, .05), 'RUTA_AUTO': ('#999', None, .02), 'COTAS': ('#888', None, .015),
    'LEYENDA': ('#444', None, .015), 'NUMERACION': ('#888', None, .015), 'TEXTO': ('#111', None, .02),
}
def make_plan_svg(ents):
    from xml.sax.saxutils import escape
    ents = list(ents); parts = []; xs = []; ys = []
    def pts_arc(e):
        cx, cy = e['c']; r = e['r']; a0, a1 = e['a']
        if a1 <= a0: a1 += 360
        n = max(8, int((a1 - a0) / 6))
        return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    order = {'CESPED': 0, 'VIALIDAD': 0, 'CAMINITOS': 1, 'TERRAZA': 1, 'PISCINA_FONDO': 2}
    texts = []
    for e in sorted(ents, key=lambda e: order.get(e['layer'], 5)):
        st = PLAN_STYLE.get(e['layer'], ('#666', None, .02)); stroke, fill, sw = st
        t = e['t']
        if t == 'TEXT':
            h = float(e['f'].get('40', 0.25)) if isinstance(e.get('f'), dict) else 0.25
            texts.append((e['c'][0], e['c'][1], h, e['s'], stroke if e['layer'] != 'TEXTO' else '#111')); xs.append(e['c'][0]); ys.append(e['c'][1]); continue
        if t == 'CIRCLE':
            cx, cy = e['c']; r = e['r']; xs += [cx - r, cx + r]; ys += [cy - r, cy + r]
            parts.append(f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}" fill="none" stroke="{stroke}" stroke-width="{sw}"/>'); continue
        if t == 'ARC': pts = pts_arc(e)
        elif 'p' in e: pts = e['p']
        else: continue
        if t == 'SOLID' and len(pts) == 4: pts = [pts[0], pts[1], pts[3], pts[2]]
        for q in pts: xs.append(q[0]); ys.append(q[1])
        d = ' '.join(f'{q[0]:.3f},{q[1]:.3f}' for q in pts)
        if t in ('SOLID', 'LWPOLYLINE') and len(pts) >= 3 and (t == 'SOLID' or fill is None or e['layer'] in ('PISCINA_FONDO', 'CESPED')):
            f = fill or 'none'
            parts.append(f'<polygon points="{d}" fill="{f}" fill-opacity="{0.85 if t == "SOLID" else 1}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>')
        else:
            closed = t == 'LWPOLYLINE' and e['f'].get('70', 0) in (1, '1')
            parts.append(f'<polyline points="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round"/>')
    if not xs: return ''
    x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
    tx = ''.join(f'<text transform="translate({x:.3f},{y:.3f}) scale(1,-1)" font-size="{max(h, 0.2) * 1.0:.3f}" fill="{c}" font-family="system-ui,sans-serif">{escape(s)}</text>' for x, y, h, s, c in texts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.2f} {-y1:.2f} {x1 - x0:.2f} {y1 - y0:.2f}">'
            f'<rect x="{x0:.2f}" y="{-y1:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}" fill="#fbfaf6"/>'
            f'<g transform="scale(1,-1)">{"".join(parts)}{tx}</g></svg>')

def export(S, info, template_path, three_path, out_path, title, plano=''):
    groups = []
    for (sec, tag, mat), buf in S.g.items():
        if buf: groups.append({'sec': sec, 'tag': tag, 'mat': mat, 'pos': [round(v, 3) for v in buf]})
    mats = {}
    for k, (c, o, tex, size) in S.mats.items():
        mats[k] = {'color': c, 'opacity': o, 'tex': tex, 'size': size, 'ao': k in S.ao}
    px0, py0, px1, py1 = info['parcela']
    data = {'groups': groups, 'mats': mats,
            'parcela': [px0, -py1, px1, -py0],   # x0, z0, x1, z1 (ya en espacio three)
            'entrada': ([info['entrada'][0], -info['entrada'][1]] if info['entrada'] else None),
            'hasAlta': any(g['sec'] == 'alta' for g in groups),
            'floorH': CFG['FLOOR_H'], 'title': title, 'plano': plano}
    with open(template_path, encoding='utf-8') as f: html = f.read()
    with open(three_path, encoding='utf-8') as f: three = f.read().replace('</script', '<\\/script')
    html = html.replace('__TITLE__', title).replace('__THREE__', three).replace('__DATA__', json.dumps(data, separators=(',', ':')))
    with open(out_path, 'w', encoding='utf-8') as f: f.write(html)
    return sum(len(g['pos']) // 9 for g in groups)

def main():
    ap = argparse.ArgumentParser(description='DXF -> maqueta 3D navegable (HTML)')
    ap.add_argument('dxf'); ap.add_argument('-o', '--out')
    ap.add_argument('--dy', type=float, help='desplazamiento Y de la planta alta (por defecto, automático)')
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    out = a.out or os.path.splitext(a.dxf)[0] + '_3d.html'
    if a.dy is not None: CFG['UPPER_DY'] = a.dy
    ents = read_dxf(a.dxf)
    if not ents: sys.exit('No encontré entidades en el DXF.')
    S, info = build(ents, CFG)
    n = export(S, info, os.path.join(here, 'viewer_template.html'), os.path.join(here, 'vendor', 'three.min.js'),
               out, os.path.splitext(os.path.basename(a.dxf))[0], make_plan_svg(parse_entities(ents)))
    for w in info['avisos']: print('AVISO:', w)
    print(f'OK  {out}  ({n:,} triángulos, {info["recintos"]} recintos con piso, '
          f'planta alta desplazada {info["upper_dy"]} m)')

if __name__ == '__main__':
    main()
