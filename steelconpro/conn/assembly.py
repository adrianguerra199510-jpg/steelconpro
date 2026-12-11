# -*- coding: utf-8 -*-
"""Geometria 3D del nudo: miembro principal (el que designa el usuario) + miembros conectados con sus herrajes.

`build_model(prj) -> Model3D` arma las piezas (union de prismas), los pernos y las advertencias de colocacion.  Solo geometria: no hay
calculo.  Convenciones (in, grados):
    · el nudo esta en el origen; el miembro principal pasa por el con su eje segun su azimut y su elevacion (vertical = 90°, a lo largo de Z);
    · cada miembro conectado sale de un punto del eje principal (pos, off, off2) en la direccion (azimut, elevacion) y arranca donde esa recta
      sale de la seccion del principal (mas el retranqueo);
    · los ejes de cada seccion son (sx, sy, eje) con sx×sy = eje: sy es el peralte (d) y sx el ancho (bf) del catalogo.
"""
from __future__ import annotations
import copy
import math

import numpy as np

from .. import materials as M
from ..shapes import CATALOG, HSS_RECT, W_SHAPE, GEN, ANGLE, CHANNEL
from .common import hole_std, bolt_db
from .fem.model3d import Model3D, Part, Bolt, Prism, Weld, unit
from . import ops as OPS
from .ops import member_faces, FaceFrame
from . import polyclip as PCLIP
from . import validate as VAL
from .geocheck import part_mask
from .specs import (GENERIC_OPS, OP_CUT, OP_TAB, OP_DANG, OP_SEAT, OP_EP_FLUSH, OP_EP_EXT, OP_WELD, OP_SPLICE, OP_GUSSET, OP_GUSSET_W,
                    OP_COPE, OP_CONT, TAB_MODES, OP_BASE, GUSSET_OPS, END_LABELS, Operation, Member)

EMBED = 0.35            # las placas entran un poco en el miembro principal para que no quede una rendija en las uniones esviadas
DIAG_MIN = 10.0         # elevacion (grados) desde la cual un miembro se considera diagonal (color y cartela por omision)


# ================================================================================================== secciones y marcos
def _v(a):
    return np.asarray(a, float)


def shape_of(label: str):
    s = CATALOG.get(label)
    return s if s is not None else CATALOG.get("W14X90") or next(iter(CATALOG.shapes.values()))


def frame(A, pref, roll_deg=0.0):
    """(A, sx, sy) ortonormales con sx×sy = A.  sy es la componente de `pref` perpendicular a A; roll gira la seccion sobre el eje."""
    A = unit(A)
    pref = _v(pref)
    sy = pref - float(np.dot(pref, A)) * A
    if float(np.linalg.norm(sy)) < 1e-6:
        alt = np.array([1.0, 0.0, 0.0]) if abs(A[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        sy = alt - float(np.dot(alt, A)) * A
    sy = unit(sy)
    sx = np.cross(sy, A)
    r = math.radians(roll_deg)
    if abs(r) > 1e-9:
        c, s = math.cos(r), math.sin(r)
        sx, sy = c * sx + s * sy, -s * sx + c * sy
    return A, sx, sy


def axis_dir(az, el):
    a, e = math.radians(az), math.radians(el)
    return unit([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])


def main_frame(nd):
    """(eje A, sx, sy) del miembro principal: A segun su azimut y elevacion; sy hacia arriba (hacia +X si es vertical) y sx = sy × A."""
    A = axis_dir(nd.main_az, nd.main_el)
    return frame(A, [0, 0, 1] if abs(A[2]) < 0.995 else [1, 0, 0], nd.main_roll)


def attach_point(nd, m, frm=None):
    """Punto del eje de `m` donde se mide su llegada al principal, y su desplazamiento (off2, off) en el plano de la seccion del principal."""
    A, msx, msy = frm or main_frame(nd)
    return A * m.pos + msx * m.off2 + msy * m.off, (float(m.off2), float(m.off))


def attach_global(nd, m, _depth=0):
    """Punto GLOBAL del eje de `m` donde llega a su apoyo.  Para un miembro que llega a otro miembro, el inicio del padre se estima con su separación (`gap`): es exacto
    cuando el padre no lleva conexión de catálogo (lo usa el análisis nodal para los brazos de las cargas)."""
    par = nd.parent_name(m)
    if not par or _depth > 20:
        return attach_point(nd, m)[0]
    p = nd.member_named(par)
    P0p = attach_global(nd, p, _depth + 1)
    dp = member_dir(p)
    s_p = 0.0
    if not nd.parent_name(p):
        try:
            s_p = float(attach_info(nd, p).get("s") or 0.0) + gap_eff(p)
        except Exception:                                                         # noqa: BLE001
            s_p = 0.0
    else:
        s_p = float(p.gap)
    start = P0p + dp * s_p
    _, psx, psy = member_frame(p)
    return start + dp * m.pos + psx * m.off2 + psy * m.off


def member_dir(m):
    a, e = math.radians(m.az), math.radians(m.el)
    return unit([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])


def member_frame(m):
    d = member_dir(m)
    pref = [0, 0, 1] if abs(d[2]) < 0.995 else [1, 0, 0]
    return frame(d, pref, m.roll)


def section_prisms(shape, o, sx, sy, A, s0, s1):
    """Prismas de la seccion extruida de s0 a s1 a lo largo de A desde el origen `o` (la seccion tiene su centroide en `o`)."""
    o = tuple(map(float, o))
    U, V = tuple(map(float, sx)), tuple(map(float, sy))
    if shape.kind == GEN:                                   # seccion libre (Section Designer): una pieza por componente
        out = []
        for pc in shape.pieces():
            if pc[0] == "circle":
                _, u, v, ro, ri = pc
                oc = tuple(float(q) for q in (np.asarray(o) + u * np.asarray(U) + v * np.asarray(V)))
                out.append(Prism(poly=[], o=oc, U=U, V=V, w0=float(s0), w1=float(s1), circle=(ro, ri)))
            else:
                out.append(Prism(poly=[(float(a), float(b)) for a, b in pc[1]], o=o, U=U, V=V, w0=float(s0), w1=float(s1)))
        return out
    if shape.is_round:
        return [Prism(poly=[], o=o, U=U, V=V, w0=float(s0), w1=float(s1), circle=(shape.d / 2.0, max(shape.d / 2.0 - shape.tw, 0.0)))]
    return [Prism(poly=[(x0, y0), (x1, y0), (x1, y1), (x0, y1)], o=o, U=U, V=V, w0=float(s0), w1=float(s1)) for (x0, y0, x1, y1) in shape.rects()]


def outer_extent(shape):
    """Envolvente EXTERIOR de la seccion para saber donde un miembro toca al principal: ('circle', R) o rectangulos (x0, y0, x1, y1)."""
    if shape.is_round:
        return ("circle", shape.d / 2.0)
    if shape.kind == GEN:
        polys = []
        for pc in shape.pieces():
            if pc[0] == "circle":
                _, u, v, ro, _ri = pc
                polys.append([(u + ro * math.cos(2 * math.pi * k / 48), v + ro * math.sin(2 * math.pi * k / 48)) for k in range(48)])
            else:
                polys.append(list(pc[1]))
        return ("polys", polys)
    if shape.kind == HSS_RECT:
        return [(-shape.bf / 2.0, -shape.d / 2.0, shape.bf / 2.0, shape.d / 2.0)]
    return shape.rects()


def ray_exit(ext, o2, d2):
    """Parametro s > 0 en el que el rayo o2 + s·d2 sale por ULTIMA vez de la seccion (= donde lo toca un miembro que llega desde fuera).
    None si no la cruza."""
    o2, d2 = (float(o2[0]), float(o2[1])), (float(d2[0]), float(d2[1]))
    if ext[0] == "circle":
        a = d2[0] ** 2 + d2[1] ** 2
        if a < 1e-12:
            return None
        b = 2.0 * (o2[0] * d2[0] + o2[1] * d2[1])
        c = o2[0] ** 2 + o2[1] ** 2 - ext[1] ** 2
        disc = b * b - 4.0 * a * c
        if disc < 0:
            return None
        s = (-b + math.sqrt(disc)) / (2.0 * a)
        return s if s > 0 else None
    best = None
    if ext[0] == "polys":                                   # ultimo cruce del rayo con el contorno de cualquier pieza
        for poly in ext[1]:
            n = len(poly)
            for i in range(n):
                (ax_, ay_), (bx_, by_) = poly[i], poly[(i + 1) % n]
                ex, ey = bx_ - ax_, by_ - ay_
                den = d2[0] * ey - d2[1] * ex
                if abs(den) < 1e-12:
                    continue
                t = ((ax_ - o2[0]) * ey - (ay_ - o2[1]) * ex) / den
                u_ = ((ax_ - o2[0]) * d2[1] - (ay_ - o2[1]) * d2[0]) / den
                if t > 1e-9 and -1e-9 <= u_ <= 1 + 1e-9 and (best is None or t > best):
                    best = t
        return best
    for (x0, y0, x1, y1) in ext:
        lo, hi = -1e18, 1e18
        for k, (a0, a1) in enumerate(((x0, x1), (y0, y1))):
            if abs(d2[k]) < 1e-12:
                if o2[k] < a0 or o2[k] > a1:
                    lo, hi = 1.0, -1.0
                    break
            else:
                t1, t2 = (a0 - o2[k]) / d2[k], (a1 - o2[k]) / d2[k]
                if t1 > t2:
                    t1, t2 = t2, t1
                lo, hi = max(lo, t1), min(hi, t2)
        if hi >= lo and hi > 0 and (best is None or hi > best):
            best = hi
    return best


def _steel(name, plate=False):
    try:
        m = M.find(M.PLATE_STEELS if plate else M.SHAPE_STEELS, name, 1 if plate else 0)
        return m.Fy, m.Fu
    except Exception:
        return (36.0, 58.0) if plate else (50.0, 65.0)


def _is_open(shape) -> bool:
    return not shape.is_hollow


def _halfw(shape) -> float:
    """Semiancho lateral (a lo largo de sx) donde se apoyan las placas laterales: media alma de un perfil abierto, medio ancho de un hueco."""
    return shape.bf / 2.0 if shape.is_hollow else shape.tw / 2.0


def _depth(shape) -> float:
    return shape.d


def _clear_depth(shape) -> float:
    """Peralte libre disponible para una fila de pernos en el alma / cara."""
    if shape.kind == W_SHAPE:
        return shape.d - 2.0 * shape.tf
    if shape.is_hollow:
        return shape.d - 2.0 * shape.tw
    return shape.d


def _bolt(tag, p, axis, db, head_s, nut_s, grip, grade):
    return Bolt(tag, tuple(map(float, p)), tuple(map(float, unit(axis))), db, hole_std(db), 0.9 * db, grip, head_s, nut_s, grade, 1)


def _plate_prism(poly, o, U, V, w0, w1):
    return Prism(poly=[(float(a), float(b)) for a, b in poly], o=tuple(map(float, o)), U=tuple(map(float, U)), V=tuple(map(float, V)),
                 w0=float(w0), w1=float(w1))


# ================================================================================================== herrajes de cada miembro
class _Ctx:
    """Datos de un miembro ya colocado, comunes a todos sus herrajes."""
    def __init__(self, m, op, shape, P0, Q, dirv, sx, sy, mshape, dmain):
        self.m, self.op, self.shape, self.P0, self.Q, self.dir, self.sx, self.sy = m, op or Operation(), shape, P0, Q, dirv, sx, sy
        self.mshape, self.dmain = mshape, dmain
        self.db = bolt_db(self.op.bolt_size)
        self.t = max(float(self.op.plate_t), 0.125)
        self.parts, self.bolts, self.notes = [], [], []
        self.welds = []
        self.extra = 0.0                # placa simple hasta las alas del principal: retroceso de la viga
        self.main_name = ""
        # ---- llegada esviada / inclinada: normal de la cara plana del apoyo (None = no se conoce o el apoyo no es plano), retroceso del extremo del miembro
        #      para librar esa cara y ejes PROPIOS del miembro (dir / sx / sy pasan a ser los de la placa cuando esta se alinea con el apoyo)
        self.sn = None
        self.ret = 0.0
        self.bdir, self.bsx, self.bsy = dirv, sx, sy
        self.mfr = None                 # (eje, sx, sy) del principal
        self.aligned = False            # la placa esta alineada con otro elemento (dir / sx / sy son los de la placa)
        self.saddle = None              # apoyo redondo: (radio, eje del principal, vector radial de Q): el borde de la placa sigue la curvatura del tubo (silla)

    def at(self, s, lat=0.0, v=0.0):
        """Punto a `s` del apoyo Q a lo largo del miembro, `lat` en sx y `v` en sy."""
        return self.Q + s * self.dir + lat * self.sx + v * self.sy

    @property
    def oblique(self) -> bool:
        """El miembro llega a una cara plana del apoyo que NO es perpendicular a su eje (esviaje en planta y / o pendiente)."""
        return self.sn is not None and float(np.dot(self.bdir, self.sn)) < 0.99995

    def face_s(self, lat=0.0, v=0.0) -> float:
        """Distancia, a lo largo de `dir`, desde Q hasta el plano de la cara del apoyo en el punto (lat, v) de la seccion del miembro (0 si llega de frente)."""
        if self.saddle is not None:                                   # tubo redondo: la placa llega a la superficie cilindrica
            R, Ax, rq = self.saddle
            d = self.dir - Ax * float(np.dot(self.dir, Ax))
            w = lat * (self.sx - Ax * float(np.dot(self.sx, Ax))) + v * (self.sy - Ax * float(np.dot(self.sy, Ax)))
            a_ = float(np.dot(d, d))
            if a_ < 1e-9:
                return 0.0
            b_ = 2.0 * float(np.dot(d, rq + w))
            c_ = float(np.dot(rq + w, rq + w)) - R * R
            disc = b_ * b_ - 4.0 * a_ * c_
            return float((-b_ + math.sqrt(max(disc, 0.0))) / (2.0 * a_))
        if not self.oblique:
            return 0.0
        cn = float(np.dot(self.dir, self.sn))
        if cn < 0.05:
            return 0.0
        return -(lat * float(np.dot(self.sx, self.sn)) + v * float(np.dot(self.sy, self.sn))) / cn

    def on_face(self, lat=0.0, v=0.0):
        """Punto del plano de la cara del apoyo a (lat, v) de la seccion."""
        return self.at(self.face_s(lat, v), lat, v)

    def u_face(self, lats, vs) -> float:
        """Menor distancia a la cara del apoyo en un recuadro (lats, vs): hasta ahi se alarga una placa para despues recortarla contra la cara."""
        return min(self.face_s(a, b) for a in lats for b in vs) if (self.oblique or self.saddle is not None) else 0.0

    def clip_support(self, prism):
        """Recorta el prisma contra el plano de la cara del apoyo (se conserva el lado de afuera): la pieza queda apoyada sin entrar en el soporte."""
        if self.oblique:
            prism.cut_planes = list(prism.cut_planes) + [(tuple(map(float, self.Q)), tuple(map(float, -np.asarray(self.sn, float))))]
        return prism


def _n_rows(ctx, hmax, edge=1.5):
    """Numero de pernos de una fila que caben en `hmax`."""
    s = max(ctx.op.bolt_s, VAL.min_spacing(ctx.op.bolt_size))
    n = max(1, int(ctx.op.n_bolts))
    fit = max(1, int((hmax - 2 * edge) / s) + 1)
    if n > fit:
        ctx.notes.append(f"{ctx.m.name}: caben {fit} pernos en {hmax:.1f} in; se dibujan {fit} de {n}.")
        n = fit
    return n, s


def _support_wall(nd, m, mshape) -> float:
    """Espesor de la pared del principal que atraviesan los pernos de una conexión (ala o alma de un perfil I, pared de un tubo)."""
    try:
        face = attach_info(nd, m)["face"]
    except Exception:
        face = "cara"
    if mshape.kind == W_SHAPE:
        return float(mshape.tf if face == "ala" else mshape.tw) or 0.5
    return float(mshape.tw or mshape.tf or 0.5)


def gap_eff(m) -> float:
    """Separacion del extremo del miembro a la cara del principal para las conexiones de corte: HOLGURA FIJA de 1/2 in más el desplazamiento `gap` sobre el eje del miembro.
    `gap` va de −0.5 in (el miembro toca al principal) hacia arriba (`validate.GAP_MIN`); un valor menor se rechaza en la entrada en vez de ignorarse."""
    return max(0.5 + float(m.gap), 0.0)


def support_normal(nd, m):
    """Normal (hacia afuera del principal) de la cara del principal en la que llega el miembro `m`, o None si no la toca."""
    mshape = shape_of(nd.main_shape)
    A, msx, msy = main_frame(nd)
    dirv = member_dir(m)
    P0, o2 = attach_point(nd, m, (A, msx, msy))
    d2 = (float(np.dot(dirv, msx)), float(np.dot(dirv, msy)))
    s_ex = exit_dist(outer_extent(mshape), o2, d2)
    if s_ex is None:
        return None
    x, y = o2[0] + s_ex * d2[0], o2[1] + s_ex * d2[1]
    if mshape.kind == W_SHAPE:
        flange = abs(y) >= mshape.d / 2.0 - 1e-6
    else:
        flange = abs(y) / max(mshape.d / 2.0, 1e-6) >= abs(x) / max(mshape.bf / 2.0 if mshape.bf > 0 else mshape.d / 2.0, 1e-6)
    return (msy * (1.0 if y >= 0 else -1.0)) if flange else (msx * (1.0 if x >= 0 else -1.0))


def aligned_frame(nd, m, op, dirv, sx, sy):
    """Ejes (dirección de salida, ancho, alto) de la placa de una conexión de corte o de momento según el elemento al que se alinea.
    «» = el propio miembro; el principal = paralela a la cara del principal en la que llega; otro miembro = sus propios ejes."""
    if not getattr(op, "align_to", ""):
        return None
    if op.align_to == nd.main_name:
        n = support_normal(nd, m)
        if n is None:
            return None
        d2 = unit(n)
        up = sy - d2 * float(np.dot(sy, d2))
        if np.linalg.norm(up) < 1e-6:
            up = sx - d2 * float(np.dot(sx, d2))
        up = unit(up)
        return d2, unit(np.cross(up, d2)), up                    # sx'×sy' = dir'
    o = nd.member_named(op.align_to)
    if o is None or o is m:
        return None
    _, osx, osy = member_frame(o)
    return member_dir(o), osx, osy


def flat_support_normal(nd, m):
    """Normal exterior de la cara PLANA del principal (perfil I o HSS rectangular) en la que llega `m`, o None si el apoyo no es plano, no la toca o el miembro
    llega casi paralelo a ella (menos de ~11° de la cara: no se puede apoyar una placa)."""
    ms = shape_of(nd.main_shape)
    if ms.kind not in (W_SHAPE, HSS_RECT):
        return None
    n = support_normal(nd, m)
    if n is None or float(np.dot(member_dir(m), n)) < 0.2:
        return None
    return n


def skew_retreat(shp, sn, dirv, sx, sy) -> float:
    """Cuanto hay que retrasar el extremo (cortado a escuadra) de un miembro que llega esviado a la cara plana de normal `sn` para que ninguna esquina de su
    seccion toque el plano de la cara (0 si llega de frente)."""
    if sn is None:
        return 0.0
    cn = float(np.dot(dirv, sn))
    if cn >= 0.99995 or cn < 0.2:
        return 0.0
    if shp.is_round or shp.kind == GEN:
        R = float(shp.d) / 2.0
        pts = [(R, 0.0), (-R, 0.0), (0.0, R), (0.0, -R), (0.7071 * R, 0.7071 * R), (-0.7071 * R, 0.7071 * R), (0.7071 * R, -0.7071 * R), (-0.7071 * R, -0.7071 * R)]
    else:
        pts = [(x, y) for (x0, y0, x1, y1) in shp.rects() for x in (x0, x1) for y in (y0, y1)]
    sxn, syn = float(np.dot(sx, sn)), float(np.dot(sy, sn))
    return max(0.0, max(-(a * sxn + b * syn) / cn for (a, b) in pts))


def fix_weld_normals(welds):
    """Los filetes de una placa contra una cara que no le es perpendicular: nA y nB (normales de las dos superficies) dejan de ser ortogonales; el prisma del
    cordon necesita los dos catetos, cada uno sobre su superficie y perpendiculares al eje del cordon: se proyecta cada normal sobre la superficie de la otra."""
    for w in welds:
        a, b = unit(w.nA), unit(w.nB)
        c = float(np.dot(a, b))
        if abs(c) < 1e-6 or abs(c) > 0.9995:
            continue
        w.nA = tuple(map(float, unit(a - c * b)))
        w.nB = tuple(map(float, unit(b - c * a)))


def member_ret(nd, m, op=None) -> float:
    """Retroceso del extremo de la viga `m` por llegar esviada o inclinada a la cara plana del principal (solo placa simple, doble ángulo y asiento; 0 en los demás casos)."""
    if op is None or op.kind not in (OP_TAB, OP_DANG, OP_SEAT):
        return 0.0
    _, sx, sy = member_frame(m)
    return skew_retreat(shape_of(m.shape), flat_support_normal(nd, m), member_dir(m), sx, sy)


def tab_extra(nd, m, op) -> float:
    """Placa simple «hasta el interior de las alas»: cuánto se saca la viga del principal (del alma al borde de las alas) para que no choque con ellas.
    0 si no aplica (el principal no es un perfil I o la viga no llega por el alma)."""
    from .specs import TAB_MODES
    if op is None or op.kind != OP_TAB or op.tab_mode == TAB_MODES[0] and not op.tab_mode.startswith("Dos placas"):
        return 0.0
    ms = shape_of(nd.main_shape)
    if ms.kind != W_SHAPE or attach_info(nd, m).get("face") != "alma":
        return 0.0
    return max(float(ms.bf) / 2.0 - float(ms.tw) / 2.0, 0.0)


def _tab_split(op, ctx=None) -> bool:
    """Dos placas arriba y abajo: solo con «hasta el interior de las alas» y el principal vertical (los archivos con la opción antigua también la conservan)."""
    return bool(op.tab_split or str(op.tab_mode).startswith("Dos placas"))


def tab_dims(op, m, shp, db, extra=0.0, ret=0.0):
    """Medidas de la placa simple: (filas, separacion, columnas, separacion entre columnas, alto, ancho, a) en in; `a` = distancia de la soldadura a la primera columna.
    `ret` = retroceso del extremo de la viga por llegar esviada a la cara del apoyo."""
    s = max(op.bolt_s, VAL.min_spacing(op.bolt_size))
    n = max(1, int(op.n_bolts))
    g = max(op.bolt_g, VAL.min_spacing(op.bolt_size))
    cols = max(1, int(getattr(op, "n_cols", 1)))
    a = gap_eff(m) + extra + ret + 2.5
    H = op.tab_H if op.tab_H > 0 else (n - 1) * s + 3.0
    Wd = op.tab_W if op.tab_W > 0 else a + (cols - 1) * g + 1.5
    if getattr(op, 'beam_conn', 'Atornillada') == 'Soldada' and op.tab_W <= 0:
        Wd = gap_eff(m) + extra + ret + 5.0                            # soldada: la placa se traslapa 5 in sobre el alma de la viga
    return n, s, cols, g, H, Wd, a


def _finish_welds(ctx, n0, t_plate):
    """Tipo y lado de los cordones de una conexión de placa simple: CJP / PJP (el cordón toma el espesor de la placa) o filete de un solo lado."""
    from .specs import WELD_TYPES, WELD_SIDES
    op = ctx.op
    wt = getattr(op, "weld_type", WELD_TYPES[0])
    keep = []
    for w in ctx.welds[n0:]:
        w.kind = wt
        if wt == WELD_TYPES[0]:
            nA = np.asarray(w.nA, float)
            ax = ctx.sx if abs(float(np.dot(nA, ctx.sx))) >= abs(float(np.dot(nA, ctx.sy))) else ctx.sy
            if getattr(op, "weld_side", WELD_SIDES[0]) != WELD_SIDES[0] and not OPS.side_ok(op, nA, ax):
                continue
        else:
            w.w = float(t_plate) if wt == WELD_TYPES[1] else 0.5 * float(t_plate)
        keep.append(w)
    ctx.welds[n0:] = keep


def _tab_geometry(ctx, tag):
    """Placa simple sobre la cara del soporte (soldada con filete a ambos lados) y atornillada al alma de la viga: filas × columnas de pernos.
    Con la opción «hasta el interior de las alas» (`ctx.extra` > 0) la viga sale hasta el borde de las alas del principal y hay dos disposiciones, según hacia dónde
    miran las alas del principal: si son perpendiculares al peralte de la viga (viga maestra horizontal) la placa se escalona y llena el espacio entre las alas,
    soldada a ellas y al alma; si son perpendiculares a su ancho (columna con la viga horizontal) la placa es plana, soldada al alma de la columna, y con
    «dos placas arriba y abajo» se agregan dos placas horizontales del alma a las alas, a la altura de las alas de la viga."""
    m, shp = ctx.m, ctx.shape
    t = ctx.t
    n_w0 = len(ctx.welds)
    extra = float(getattr(ctx, 'extra', 0.0))
    ret = float(getattr(ctx, 'ret', 0.0))
    n, s, cols, g, H, Wd, a = tab_dims(ctx.op, m, shp, ctx.db, extra, ret)
    msy = ctx.mfr[2] if ctx.mfr is not None else None
    if extra > 0 and msy is not None:
        stepped = abs(float(np.dot(ctx.sy, msy))) >= 0.7                          # alas del principal perpendiculares al peralte de la viga: la placa llena el espacio entre ellas
        columnar = (not stepped) and abs(float(np.dot(ctx.sx, msy))) >= 0.7        # alas perpendiculares al ancho de la viga (columna): placas horizontales
    else:
        stepped = columnar = extra > 0
    two_plates = extra > 0 and _tab_split(ctx.op, ctx)
    if two_plates and not columnar:
        ctx.notes.append(f"{m.name}: «dos placas arriba y abajo» solo se arma cuando las alas del principal quedan a los lados de la viga (columna con la viga horizontal); se dibuja una sola placa.")
        two_plates = False
    Hf = (float(ctx.mshape.d) - 2.0 * float(ctx.mshape.tf)) if (extra > 0 and (stepped or two_plates)) else H      # espacio libre entre las alas del principal
    hmax = _clear_depth(shp)
    if n > 1 and (n - 1) * s + 2 * 1.0 > hmax + 1e-9:
        fit = max(1, int((hmax - 2.0) / s) + 1)
        ctx.notes.append(f"{ctx.m.name}: caben {fit} pernos en {hmax:.1f} in; se dibujan {fit} de {n}.")
        n = fit
        H = min(H, (n - 1) * s + 3.0) if ctx.op.tab_H <= 0 else H
    lat = _halfw(shp) + t / 2.0                                       # la placa va contra el alma de un perfil abierto o contra la pared lateral de un tubo
    Lp = Wd
    ty = float(getattr(ctx.op, 'tab_y', 0.0))
    tyc = 0.0                                                      # centro de la placa respecto del eje de la viga (los pernos siguen al eje de la viga)
    if stepped or two_plates:                                      # la placa se centra en el alma del principal, no en el eje de la viga
        Aax = np.asarray(ctx.dmain_axis, float) if getattr(ctx, 'dmain_axis', None) is not None else None
        qperp = ctx.Q - (Aax * float(np.dot(ctx.Q, Aax)) if Aax is not None else 0.0)
        tyc = -float(np.dot(qperp, ctx.sy))
    ty_p = ty + tyc
    clip = float(ctx.op.tab_clip)
    clip = 0.0 if clip < 0 else clip                                    # recorte opcional de las esquinas junto al soporte
    lats = (lat - t / 2.0, lat + t / 2.0)
    x0 = lambda y: ctx.u_face(lats, (y,))                              # noqa: E731  borde de la placa junto a la cara del apoyo (0 si llega de frente; si no, se recorta contra la cara)
    cn_w = max(float(np.dot(ctx.dir, ctx.sn)), 0.2) if ctx.sn is not None else 1.0
    e = min(extra / cn_w + min(ctx.face_s(lats[0], 0.0), ctx.face_s(lats[1], 0.0)), Lp - 0.5) if extra > 0 else 0.0   # donde la placa escalonada pasa al ancho de la placa de pernos
    sep_ = Ht = None
    if stepped and not two_plates:                                      # placa escalonada: llena el espacio entre las alas y, fuera de ellas, se reduce a la placa de los pernos
        Ht = min(H, Hf) if ctx.op.tab_H <= 0 else H
        poly = [(x0(ty_p - Hf / 2), ty_p - Hf / 2), (e, ty_p - Hf / 2), (e, ty - Ht / 2), (Lp, ty - Ht / 2), (Lp, ty + Ht / 2), (e, ty + Ht / 2), (e, ty_p + Hf / 2), (x0(ty_p + Hf / 2), ty_p + Hf / 2)]
        H = Ht
    elif two_plates:                                                    # la placa de corte se apoya entre las dos placas (soldada a ellas) y sale hacia la viga con su alto de pernos
        tp_ = float(ctx.op.tp_t) if ctx.op.tp_t > 0 else t
        sep_ = float(ctx.op.tp_sep) if ctx.op.tp_sep > 0 else (float(shp.d) - float(shp.tf) - tp_ if getattr(shp, "tf", 0) else H)   # por defecto, las placas quedan alineadas con el centro de las alas de la viga
        sep_ = max(sep_, 0.5)
        Ht = H if ctx.op.tab_H > 0 else min(H, sep_)
        poly = [(x0(ty - sep_ / 2), ty - sep_ / 2), (e, ty - sep_ / 2), (e, ty - Ht / 2), (Lp, ty - Ht / 2), (Lp, ty + Ht / 2), (e, ty + Ht / 2), (e, ty + sep_ / 2), (x0(ty + sep_ / 2), ty + sep_ / 2)]
        H = Ht
    else:
        clip = min(clip, H / 2.0 - 0.1, Lp - 0.1)
        yl, yh = ty_p - H / 2, ty_p + H / 2
        if ctx.saddle is not None:                                      # borde junto al tubo redondo: sigue su curvatura
            ys_ = [yl + (yh - yl) * i / 8.0 for i in range(9)]
            poly = [(Lp, yl), (Lp, yh)] + [(x0(y_), y_) for y_ in reversed(ys_)]
        elif clip > 1e-6:
            poly = [(x0(yl + clip), yl + clip), (x0(yl) + clip, yl), (Lp, yl), (Lp, yh), (x0(yh) + clip, yh), (x0(yh - clip), yh - clip)]
        else:
            poly = [(x0(yl), yl), (Lp, yl), (Lp, yh), (x0(yh), yh)]            # la placa nace en la cara del soporte (x = 0)
    pr = ctx.clip_support(_plate_prism(poly, ctx.Q + (lat + t / 2.0) * ctx.sx, ctx.dir, ctx.sy, 0.0, t))
    name = f"Placa {tag}"
    Fy, Fu = _steel(ctx.op.plate_steel, True)
    nBs = ctx.sn if ctx.oblique else ctx.dir                            # normal de la cara del apoyo hacia el lado de la viga
    if two_plates:                                                      # dos placas horizontales (como placas de continuidad) a la altura de las alas de la viga: del alma a las alas del principal
        tp = float(ctx.op.tp_t) if ctx.op.tp_t > 0 else t
        sep = sep_                                                                    # distancia libre entre las dos placas (a lo largo del peralte de la viga)
        e2 = min(max(e, 0.5), Lp - 0.5)
        Aax2 = np.asarray(ctx.dmain_axis, float) if getattr(ctx, 'dmain_axis', None) is not None else None
        qp = ctx.Q - (Aax2 * float(np.dot(ctx.Q, Aax2)) if Aax2 is not None else 0.0)
        lc = -float(np.dot(qp, ctx.sx))                                  # centro del alma del principal respecto del eje de la viga, en sentido lateral
        hw2 = Hf / 2.0                                                   # medio ancho libre entre las alas del principal
        wsg = 1.0 if float(np.dot(np.cross(ctx.dir, ctx.sx), ctx.sy)) >= 0 else -1.0
        for sgn in (1.0, -1.0):
            yc = ty + sgn * (sep / 2.0 + tp / 2.0)                       # la cara interior de la placa queda a «sep / 2» del eje
            ya, yb = sorted((yc - tp / 2.0, yc + tp / 2.0))
            w0, w1 = sorted((wsg * ya, wsg * yb))
            xl = lambda l_: ctx.u_face((l_,), (ya, yb))                  # noqa: E731
            pp = ctx.clip_support(_plate_prism([(xl(lc - hw2), lc - hw2), (e2, lc - hw2), (e2, lc + hw2), (xl(lc + hw2), lc + hw2)], ctx.Q, ctx.dir, ctx.sx, w0, w1))
            nm = f"Placa {tag}-{'S' if sgn > 0 else 'I'}"
            ctx.parts.append(Part(nm, "stiff", f"Placa PL {tp:g} × {Hf:g} × {e2:g}", Fy, Fu, [pp], t=tp))
            if ctx.main_name:
                w2 = float(ctx.op.tp_weld) if ctx.op.tp_weld > 0 else float(ctx.op.weld_size)      # cateto de las placas contra la columna
                for ysd, nsy in ((ya, -1.0), (yb, 1.0)):                 # cordones por las dos caras de la placa
                    P0 = ctx.on_face(lc - hw2, ysd)                      # contra el alma del principal (borde x = 0)
                    P1 = ctx.on_face(lc + hw2, ysd)
                    ctx.welds.append(Weld(f"{nm}-W{'1' if nsy > 0 else '2'}", nm, ctx.main_name, tuple(map(float, P0)), tuple(map(float, P1)), tuple(map(float, ctx.sy * nsy)), tuple(map(float, nBs)), w2, 70.0, tag))
                    for sl, lat_ in ((1.0, lc + hw2), (-1.0, lc - hw2)):   # contra la cara interna de cada ala
                        P0 = ctx.on_face(lat_, ysd)
                        ctx.welds.append(Weld(f"{nm}-F{'a' if sl > 0 else 'b'}{'1' if nsy > 0 else '2'}", nm, ctx.main_name, tuple(map(float, P0)), tuple(map(float, ctx.at(e2, lat_, ysd))),
                                              tuple(map(float, ctx.sy * nsy)), tuple(map(float, -ctx.sx * sl)), w2, 70.0, tag))
    ctx.parts.append(Part(name, "plate", f"Placa simple PL {t:g} × {max(H, Hf):g} × {Wd:g}", Fy, Fu, [pr], t=t))
    zs = [ty + (i - (n - 1) / 2.0) * s for i in range(n)]
    grip = [(name, 0.0, t), (ctx.partname, t, t + shp.tw)]          # perfil abierto: el alma; tubo: la pared lateral
    p0 = lat + t / 2.0
    nut = t + shp.tw
    welded_beam = ctx.op.beam_conn == "Soldada" and _is_open(shp)
    k = 0
    for j in range(cols):
        for i, z in enumerate(zs):
            if welded_beam:
                break
            k += 1
            ctx.bolts.append(_bolt(f"{tag}-B{k}", ctx.at(a + j * g, p0, z), -ctx.sx, ctx.db, 0.0, nut, grip, ctx.op.bolt_grade))
    if welded_beam:                                                # filetes de la placa al alma de la viga: borde superior, borde inferior y borde del extremo
        wv = float(ctx.op.weld_size)
        s0_ = gap_eff(m) + extra + ret
        yt, yb = ty + H / 2.0, ty - H / 2.0
        webf = _halfw(shp)                                          # cara del alma por la que se apoya la placa
        for k_, (vv, nsy) in enumerate(((yt, 1.0), (yb, -1.0))):
            P0 = ctx.at(s0_, webf, vv)
            P1 = ctx.at(Wd, webf, vv)
            ctx.welds.append(Weld(f"{name}-V{k_ + 1}", name, ctx.partname, tuple(map(float, P0)), tuple(map(float, P1)), tuple(map(float, ctx.sy * nsy)), tuple(map(float, ctx.sx)), wv, 70.0, tag))
        Pa = ctx.at(Wd, webf, yb)
        Pb = ctx.at(Wd, webf, yt)
        ctx.welds.append(Weld(f"{name}-V3", name, ctx.partname, tuple(map(float, Pa)), tuple(map(float, Pb)), tuple(map(float, ctx.dir)), tuple(map(float, ctx.sx)), wv, 70.0, tag))
    # soldaduras de filete en la cara del soporte, una a cada lado de la placa
    if ctx.main_name:
        w = float(ctx.op.weld_size)
        for sg, lat_face in ((1.0, lat + t / 2.0), (-1.0, lat - t / 2.0)):
            hw_ = (sep_ if two_plates else (Hf if stepped else H)) / 2.0
            cy_ = ty if two_plates else ty_p
            cl_ = 0.0 if (stepped or two_plates) else clip
            nseg = 8 if ctx.saddle is not None else 1                  # contra un tubo redondo el cordón sigue la curva: varios tramos rectos
            vv_ = [cy_ - hw_ + cl_ + (2.0 * hw_ - 2.0 * cl_) * i / nseg for i in range(nseg + 1)]
            for i_ in range(nseg):
                p0_ = ctx.on_face(lat_face, vv_[i_])
                p1_ = ctx.on_face(lat_face, vv_[i_ + 1])
                ctx.welds.append(Weld(f"{name}-W{'1' if sg > 0 else '2'}" + (f".{i_ + 1}" if nseg > 1 else ""), name, ctx.main_name, tuple(map(float, p0_)), tuple(map(float, p1_)),
                                      tuple(map(float, ctx.sx * sg)), tuple(map(float, nBs)), w, 70.0, tag))
        if two_plates:                                              # la placa de corte se suelda a la cara interior de cada placa, por sus dos caras
            e2_ = min(max(e, 0.5), Lp - 0.5)
            for vs, nfl in ((ty + sep_ / 2.0, -1.0), (ty - sep_ / 2.0, 1.0)):
                for sg, lat_face in ((1.0, lat + t / 2.0), (-1.0, lat - t / 2.0)):
                    p0_ = ctx.on_face(lat_face, vs)
                    ctx.welds.append(Weld(f"{name}-P{'S' if nfl < 0 else 'I'}{'a' if sg > 0 else 'b'}", name, f"Placa {tag}-{'S' if nfl < 0 else 'I'}", tuple(map(float, p0_)), tuple(map(float, ctx.at(e2_, lat_face, vs))),
                                          tuple(map(float, ctx.sx * sg)), tuple(map(float, ctx.sy * nfl)), w, 70.0, tag))
        if stepped and not two_plates:                             # filetes de los bordes superior e inferior de la placa contra la cara interna de las alas del principal
            for k_, (vs, nfl) in enumerate(((ty_p + Hf / 2.0, -1.0), (ty_p - Hf / 2.0, 1.0))):
                for sg, lat_face in ((1.0, lat + t / 2.0), (-1.0, lat - t / 2.0)):
                    p0_ = ctx.on_face(lat_face, vs)
                    p1_ = ctx.at(max(e, ctx.face_s(lat_face, vs) + 0.1), lat_face, vs)
                    ctx.welds.append(Weld(f"{name}-F{k_ + 1}{'a' if sg > 0 else 'b'}", name, ctx.main_name, tuple(map(float, p0_)), tuple(map(float, p1_)),
                                          tuple(map(float, ctx.sx * sg)), tuple(map(float, ctx.sy * nfl)), w, 70.0, tag))
    _finish_welds(ctx, n_w0, t)
    return Lp


def _face_room(ctx, P, e) -> float:
    """Distancia desde el punto `P` de la cara del apoyo hasta el borde de esa cara del principal, siguiendo la dirección `e` (contenida en la cara).
    1e9 si no se conoce el contorno (principal redondo o libre)."""
    if ctx.mfr is None or ctx.mshape.is_round or ctx.mshape.kind not in (W_SHAPE, HSS_RECT):
        return 1e9
    _A, msx, msy = ctx.mfr
    n = ctx.sn if ctx.sn is not None else ctx.dir
    Pi = np.asarray(P, float) - np.asarray(n, float) * 0.02                       # un poco hacia adentro del material
    o2 = (float(np.dot(Pi, msx)), float(np.dot(Pi, msy)))
    d2 = (float(np.dot(e, msx)), float(np.dot(e, msy)))
    if math.hypot(*d2) < 1e-9:
        return 1e9
    for r in ctx.mshape.rects():
        if r[0] - 1e-6 <= o2[0] <= r[2] + 1e-6 and r[1] - 1e-6 <= o2[1] <= r[3] + 1e-6:
            sx_ = ray_exit([r], o2, d2)
            return float(sx_) if sx_ is not None else 0.0
    return 0.0


def _on_support(ctx, P, margin=0.0) -> bool:
    """El punto `P` (sobre la cara del apoyo) cae sobre material del principal (perfil I o HSS rectangular), a más de `margin` del borde de su cara.
    True si no se conoce el contorno del principal (redondo o libre)."""
    if ctx.mfr is None or ctx.mshape.is_round or ctx.mshape.kind not in (W_SHAPE, HSS_RECT) or ctx.sn is None:
        return True
    _A, msx, msy = ctx.mfr
    sn_ = np.asarray(ctx.sn, float)
    Pi = np.asarray(P, float) - sn_ * float(np.dot(np.asarray(P, float) - ctx.Q, sn_)) - sn_ * 0.02          # se lleva al plano de la cara y un poco hacia adentro
    x, y = float(np.dot(Pi, msx)), float(np.dot(Pi, msy))
    return any(r[0] + margin <= x <= r[2] - margin and r[1] + margin <= y <= r[3] - margin for r in ctx.mshape.rects())


def _dang_geometry(ctx, tag):
    """Doble ángulo: dos ángulos con una pierna contra el alma de la viga (atornillada) y la otra contra la cara del soporte (atornillada).  Si la viga llega
    esviada o inclinada, la pierna del soporte se apoya (plana) en la cara y la pierna del alma sigue el alma de la viga: son dos prismas del mismo ángulo."""
    m, shp = ctx.m, ctx.shape
    t = ctx.t
    n, s = _n_rows(ctx, _clear_depth(shp))
    ret = float(ctx.ret)
    sb = gap_eff(m) + ret + 2.5
    la = (ctx.op.dang_la + ret) if ctx.op.dang_la > 0 else sb + 1.5
    lo = max(ctx.op.dang_lo, 1.5)
    H = ctx.op.dang_H if ctx.op.dang_H > 0 else (n - 1) * s + 3.0
    l0 = _halfw(shp)
    Fy, Fu = _steel(ctx.op.plate_steel, True)
    sn = ctx.sn if ctx.oblique else ctx.dir
    legs = []                                                       # (a lo largo de la cara disponible, origen de la pierna del soporte, eje a lo largo de la cara, eje 'alto')
    for k, sg in enumerate((1, -1)):
        Pc = ctx.on_face(sg * l0, 0.0)                              # donde la cara interior de la pierna del alma toca la cara del soporte
        ef = unit(sg * ctx.sx - float(np.dot(sg * ctx.sx, sn)) * np.asarray(sn, float))
        room = _face_room(ctx, Pc, ef) if ctx.main_name else 1e9
        lo_k = min(lo, room)
        legs.append((lo_k, room, Pc, ef))
        if lo_k < lo - 1e-6:
            ctx.notes.append(f"{m.name}: la pierna del ángulo al soporte se acorta de {lo:g} a {lo_k:g} in: la cara del principal no es más ancha.")
        if not ctx.oblique:
            emb = EMBED if lo_k >= 2.0 else 0.0                     # sin pernos al soporte (cara muy angosta) el ángulo no se mete en él
            poly = [(-emb, sg * l0), (la, sg * l0), (la, sg * (l0 + t)), (t, sg * (l0 + t)), (t, sg * (l0 + lo_k)), (-emb, sg * (l0 + lo_k))]
            pr = _plate_prism(poly, ctx.Q, ctx.dir, ctx.sx, -H / 2.0, H / 2.0)      # U×V = dir×sx = sy
            prs = [pr]
        else:
            ub = ctx.u_face((sg * l0, sg * (l0 + t)), (-H / 2.0, H / 2.0))
            web = ctx.clip_support(_plate_prism([(ub, sg * l0), (la, sg * l0), (la, sg * (l0 + t)), (ub, sg * (l0 + t))], ctx.Q, ctx.dir, ctx.sx, -H / 2.0, H / 2.0))
            U = ef
            V = np.cross(sn, U)                                         # U×V = sn: la pierna se extruye hacia afuera del soporte
            lg = _plate_prism([(0.0, -H / 2.0), (lo_k, -H / 2.0), (lo_k, H / 2.0), (0.0, H / 2.0)], Pc, U, V, 0.0, t)
            prs = [web, lg]
        ctx.parts.append(Part(f"Angulo {tag}-{k + 1}", "angle", f"Angulo L {lo_k:g}x{la:g}x{t:g}", Fy, Fu, prs, t=t))
    zs = [(i - (n - 1) / 2.0) * s for i in range(n)]
    st = float(getattr(ctx, "sup_t", 1.0 - t)) if ctx.main_name else 1.0 - t              # pared del principal que atraviesan los pernos de las piernas salientes
    if _is_open(shp):
        grip = [(f"Angulo {tag}-1", 0.0, t), (ctx.partname, t, t + 2 * l0), (f"Angulo {tag}-2", t + 2 * l0, 2 * t + 2 * l0)]
    else:                                                          # tubo: el perno cruza las dos paredes laterales
        tw_ = float(shp.tw)
        grip = [(f"Angulo {tag}-1", 0.0, t), (ctx.partname, t, t + tw_), (ctx.partname, t + 2 * l0 - tw_, t + 2 * l0), (f"Angulo {tag}-2", t + 2 * l0, 2 * t + 2 * l0)]
    for i, z in enumerate(zs):
        ctx.bolts.append(_bolt(f"{tag}-B{i + 1}", ctx.at(sb, l0 + t, z), -ctx.sx, ctx.db, 0.0, 2 * t + 2 * l0, grip, ctx.op.bolt_grade))
        for k, sg in enumerate((1, -1)):                # pernos de las alas salientes hacia el soporte
            lo_k, room, Pc, ef = legs[k]
            if lo_k < 2.0 and ctx.main_name:
                if i == 0:
                    ctx.notes.append(f"{m.name}: la cara del principal es demasiado angosta para atornillar la pierna del ángulo {k + 1} al soporte.")
                continue
            a_b = max(min(0.62 * lo_k, room - 1.25), min(1.0, lo_k / 2.0))
            if not ctx.oblique:
                p = ctx.at(t, sg * (l0 + a_b), z)
            else:
                p = Pc + ef * a_b + np.cross(sn, ef) * z + np.asarray(sn, float) * t
            ax = -np.asarray(sn, float)
            ctx.bolts.append(_bolt(f"{tag}-S{i + 1}{k + 1}", p, ax, ctx.db, 0.0, t + st,
                                   [(f"Angulo {tag}-{k + 1}", 0.0, t)] + ([(ctx.main_name, t, t + st)] if ctx.main_name else []), ctx.op.bolt_grade))
    return la


def _seat_geometry(ctx, tag):
    """Ángulo de asiento: pierna horizontal bajo el ala inferior de la viga (atornillada a ella) y pierna vertical contra la cara del apoyo (atornillada a él).
    Si la viga llega esviada o inclinada, la pierna vertical se apoya plana en la cara y la horizontal sigue a la viga (dos prismas del mismo ángulo)."""
    m, shp = ctx.m, ctx.shape
    t = max(ctx.t, 0.375)
    Lh, Lv = max(ctx.op.seat_Lh, 2.0), max(ctx.op.seat_Lv, 2.0)
    W = ctx.op.seat_W if ctx.op.seat_W > 0 else min(max(shp.bf if shp.bf > 0 else 6.0, 4.0), 12.0)
    yb = -shp.d / 2.0
    g = gap_eff(m)
    ret = float(ctx.ret)
    ofs = ret + max(float(m.gap), 0.0)                                              # el extremo de la viga se retrasa por el esviaje y por el desplazamiento del usuario: el ángulo lo sigue
    Fy, Fu = _steel(ctx.op.plate_steel, True)
    st = float(getattr(ctx, "sup_t", 1.0)) if ctx.main_name else 1.0
    gauge = min(max(W - 2.5, 1.5), 4.0)
    if ctx.main_name:                                              # la pierna vertical no debe salirse de la cara del principal (p. ej. contra el alma de una viga maestra)
        sn0 = ctx.sn if ctx.oblique else ctx.dir
        down = -(ctx.sy - float(np.dot(ctx.sy, sn0)) * np.asarray(sn0, float))
        if float(np.linalg.norm(down)) > 1e-6:
            room_v = _face_room(ctx, ctx.on_face(0.0, yb), unit(down))
            if room_v < Lv - 1e-6:
                ctx.notes.append(f"{m.name}: la pierna vertical del asiento se acorta de {Lv:g} a {max(room_v, 1.0):.2f} in: la cara del principal no es más alta.")
                Lv = max(room_v, 1.0)
    stiff = bool(getattr(ctx.op, "seat_stiff", False))
    ts = (float(ctx.op.seat_stiff_t) if getattr(ctx.op, "seat_stiff_t", 0.0) > 0 else t) if stiff else 0.0
    two = ctx.oblique or stiff                                     # dos prismas: pierna horizontal siguiendo a la viga y pierna vertical plana sobre la cara
    if not two:
        poly = [(-EMBED, yb - Lv), (t, yb - Lv), (t, yb - t), (Lh + ofs, yb - t), (Lh + ofs, yb), (-EMBED, yb)]
        prs = [_plate_prism(poly, ctx.Q, ctx.dir, ctx.sy, -W / 2.0, W / 2.0)]        # U×V = dir×sy = -sx (simetrico)
    else:
        sn = np.asarray(ctx.sn if ctx.oblique else ctx.dir, float)
        ub = ctx.u_face((-W / 2.0, W / 2.0), (yb - t, yb))
        horiz = ctx.clip_support(_plate_prism([(ub, yb - t), (Lh + ofs, yb - t), (Lh + ofs, yb), (ub, yb)], ctx.Q, ctx.dir, ctx.sy, -W / 2.0, W / 2.0))
        perp = ctx.sx - float(np.dot(ctx.sx, sn)) * sn
        cphi = max(float(np.linalg.norm(perp)), 0.2)                                  # el ancho del asiento sobre la cara es W / cos(esviaje)
        Wf = W / cphi
        ef = unit(perp)
        C = ctx.on_face(0.0, yb)                                                      # punto de la cara donde la pierna horizontal tiene su cara superior
        Vf = np.cross(sn, ef)
        up = 1.0 if float(np.dot(Vf, ctx.sy)) >= 0 else -1.0                           # sentido «arriba» del eje V de la pierna
        b0, b1 = (-Lv, 0.0) if up > 0 else (0.0, Lv)
        if stiff:                                                                     # la pierna vertical lleva una ranura por donde pasa el rigidizador
            hs = ts / cphi / 2.0
            verts = [_plate_prism([(a_, b0), (c_, b0), (c_, b1), (a_, b1)], C, ef, Vf, 0.0, t) for (a_, c_) in ((-Wf / 2.0, -hs), (hs, Wf / 2.0))]
        else:
            verts = [_plate_prism([(-Wf / 2.0, b0), (Wf / 2.0, b0), (Wf / 2.0, b1), (-Wf / 2.0, b1)], C, ef, Vf, 0.0, t)]
        prs = [horiz] + verts
        room = min(_face_room(ctx, C, ef), _face_room(ctx, C, -ef)) if ctx.main_name else 1e9
        if room < Wf / 2.0 - 1e-6:
            ctx.notes.append(f"{m.name}: el asiento ({Wf:.1f} in sobre la cara) es más ancho que la cara del principal.")
    ctx.parts.append(Part(f"Asiento {tag}", "angle", f"Angulo de asiento L {Lh:g}x{Lv:g}x{t:g}", Fy, Fu, prs, t=t))
    for k, sg in enumerate((1, -1)):
        ctx.bolts.append(_bolt(f"{tag}-A{k + 1}", ctx.at(Lh * 0.62 + ofs, sg * gauge / 2.0, yb - t), ctx.sy, ctx.db, 0.0, t + (shp.tf if shp.tf > 0 else 0.5),
                               [(f"Asiento {tag}", 0.0, t), (ctx.partname, t, t + (shp.tf if shp.tf > 0 else 0.5))], ctx.op.bolt_grade))
        if not two:
            p, ax = ctx.at(t, sg * gauge / 2.0, yb - Lv * 0.6), -ctx.dir
        else:
            p, ax = C + ef * (sg * gauge / 2.0) + Vf * (-Lv * 0.6 * up) + sn * t, -sn
        if ctx.main_name and not _on_support(ctx, p + ax * t):
            ctx.notes.append(f"{m.name}: la cara del principal no alcanza para atornillar el asiento al soporte (perno {k + 1}).")
            continue
        ctx.bolts.append(_bolt(f"{tag}-S{k + 1}", p, ax, ctx.db, 0.0, t + st,
                               [(f"Asiento {tag}", 0.0, t)] + ([(ctx.main_name, t, t + st)] if ctx.main_name else []), ctx.op.bolt_grade))
    if stiff:                                                      # rigidizador: placa vertical centrada bajo el ala, de la cara del apoyo al borde del ángulo
        Le = Lh + ofs
        vt, vb = yb - t, yb - Lv
        cut = min(1.0, Le * 0.3)
        poly = [(ctx.u_face((-ts / 2.0, ts / 2.0), (vt,)), vt), (Le, vt), (Le, vt - cut), (Le * 0.45, vb), (ctx.u_face((-ts / 2.0, ts / 2.0), (vb,)), vb)]
        nmS = f"Rigidizador {tag}"
        pS = ctx.clip_support(_plate_prism(poly, ctx.Q, ctx.dir, ctx.sy, -ts / 2.0, ts / 2.0))
        ctx.parts.append(Part(nmS, "stiff", f"Rigidizador del asiento PL {ts:g}", Fy, Fu, [pS], t=ts))
        w_ = float(ctx.op.weld_size)
        nBs = np.asarray(ctx.sn if ctx.oblique else ctx.dir, float)
        for sg in (1.0, -1.0):
            if ctx.main_name:                                      # a la cara del apoyo, por los dos lados
                ctx.welds.append(Weld(f"{nmS}-W{'1' if sg > 0 else '2'}", nmS, ctx.main_name, tuple(map(float, ctx.on_face(sg * ts / 2.0, vt))), tuple(map(float, ctx.on_face(sg * ts / 2.0, vb))),
                                      tuple(map(float, ctx.sx * sg)), tuple(map(float, nBs)), w_, 70.0, tag))
            u0 = ctx.face_s(sg * ts / 2.0, vt)                     # al ángulo, bajo su pierna horizontal
            ctx.welds.append(Weld(f"{nmS}-A{'1' if sg > 0 else '2'}", nmS, f"Asiento {tag}", tuple(map(float, ctx.at(u0, sg * ts / 2.0, vt))), tuple(map(float, ctx.at(Le, sg * ts / 2.0, vt))),
                                  tuple(map(float, ctx.sx * sg)), tuple(map(float, -ctx.sy)), w_, 70.0, tag))
    return 0.5 + ret


def endplate_layout(op, shp, extended):
    """Medidas de la placa extrema: espesor, semialto, gramil, ancho y posicion vertical de cada fila de pernos (respecto del centro de la viga)."""
    t = max(op.plate_t, 0.5)
    d = shp.d
    bf = shp.bf if shp.bf > 0 else shp.d
    hollow = shp.is_hollow
    ext = max(op.ep_ext, 2.0) if (extended or hollow) else 0.5
    hh = op.ep_h / 2.0 if op.ep_h > 0 else d / 2.0 + ext
    gb = op.ep_g if op.ep_g > 0 else min(max(bf - 2.5, 2.5), 5.5)
    wide = op.ep_w if op.ep_w > 0 else max(bf + 1.5, gb + 3.0)
    dg4 = getattr(op, "ep_dg4", "") if (extended and not hollow and shp.kind == W_SHAPE) else ""
    if dg4:                                                         # precalificada AISC DG4: filas, alto y ancho según la guía
        from .checks.endplate_dg4 import GEOM_DEFAULT, rows_of
        g0 = GEOM_DEFAULT[dg4]
        pfo, pfi = op.ep_pfo or g0[0], op.ep_pfi or g0[1]
        pb, de = ((op.ep_pb or g0[2]) if dg4 == "8ES" else 0.0), op.ep_de or g0[3]
        tf = shp.tf if shp.tf > 0 else 0.5
        rows = rows_of(dg4, d, tf, pfo, pfi, pb)
        hh = d / 2.0 + pfo + pb + de
        gb = op.ep_g if op.ep_g > 0 else 5.5
        wide = op.ep_w if op.ep_w > 0 else bf + 1.0
        return {"t": t, "hh": hh, "gb": gb, "wide": wide, "rows": rows, "hollow": hollow, "bf": bf, "dg4": dg4, "pfo": pfo, "pfi": pfi, "pb": pb, "de": de}
    if op.ep_rows:
        rows = [float(v) for v in op.ep_rows]
    elif hollow:
        rows = [hh - 1.5, -(hh - 1.5)]
    else:
        tf = shp.tf if shp.tf > 0 else 0.5
        if extended:
            rows = [d / 2.0 + ext - 1.5, d / 2.0 - tf - 1.75, -(d / 2.0 - tf - 1.75), -(d / 2.0 + ext - 1.5)]
        else:
            rows = [d / 2.0 - tf - 1.75, -(d / 2.0 - tf - 1.75)]
    return {"t": t, "hh": hh, "gb": gb, "wide": wide, "rows": rows, "hollow": hollow, "bf": bf}


def beam_end_welds(ctx, tag, B_name, s_face, faces=("top", "bot", "web"), plane=None):
    """Cordones del contorno de la sección del miembro contra la placa (o el soporte) en `s_face` (distancia desde Q a lo largo de ctx.dir), uno por segmento
    del contorno, con el tipo elegido por cara del miembro: ala superior, ala inferior y alma.  Devuelve los Weld.
    `plane` = (punto, normal hacia el miembro) del plano donde termina el miembro cuando no es perpendicular a su eje (extremo cortado en ángulo contra una
    placa alineada con el apoyo): el contorno de la sección (en los ejes PROPIOS del miembro) se lleva a ese plano siguiendo su eje."""
    from .fem.model3d import i_section, rect_tube
    from .specs import WELD_TYPES, WELD_SIDES
    shp, op = ctx.shape, ctx.op
    d, bf = float(shp.d), float(shp.bf if shp.bf > 0 else shp.d)
    if shp.kind == W_SHAPE:
        poly = i_section(shp)
        tf = float(shp.tf)
        face_of = lambda y: "top" if y > d / 2.0 - tf - 1e-6 else ("bot" if y < -d / 2.0 + tf + 1e-6 else "web")      # noqa: E731
    elif shp.is_round:
        return []
    else:
        poly = rect_tube(shp)[0]
        face_of = lambda y: "top" if y > d / 2.0 - 1e-6 else ("bot" if y < -d / 2.0 + 1e-6 else "web")                # noqa: E731
    types = {"top": op.wf_top, "bot": op.wf_bot, "web": op.wf_web}
    tmap = {"top": min(float(getattr(shp, "tf", 0.5)) or 0.5, 0.375), "bot": min(float(getattr(shp, "tf", 0.5)) or 0.5, 0.375), "web": float(op.weld_size)}
    out = []
    n = len(poly)
    bd, bx, by = np.asarray(ctx.bdir, float), np.asarray(ctx.bsx, float), np.asarray(ctx.bsy, float)           # ejes propios del miembro
    if plane is None:
        pl_pt, nB = ctx.Q + ctx.dir * s_face, np.asarray(ctx.dir, float)
    else:
        pl_pt, nB = np.asarray(plane[0], float), unit(plane[1])
    cth = max(float(np.dot(bd, nB)), 0.05)

    def onto(a_, b_):                                              # punto de la sección (a_, b_) llevado al plano a lo largo del eje del miembro
        P = ctx.Q + a_ * bx + b_ * by
        return P + bd * (float(np.dot(pl_pt - P, nB)) / cth)
    for k in range(n):
        a, b = poly[k], poly[(k + 1) % n]
        ym = 0.5 * (a[1] + b[1])
        f = face_of(ym)
        if f not in faces:
            continue
        ty = types[f]
        if f != "web" and abs(a[1] - b[1]) > 1e-6 and abs(a[0] - b[0]) < 1e-6:
            continue                                                # el cordón va sobre las caras del ala (exterior e interior), no sobre su canto
        P0 = onto(a[0], a[1])
        P1 = onto(b[0], b[1])
        if float(np.linalg.norm(P1 - P0)) < 0.05:
            continue
        nA = bx * (b[1] - a[1]) - by * (b[0] - a[0])
        nA = nA / max(float(np.linalg.norm(nA)), 1e-12)
        if ty == WELD_TYPES[0] and getattr(op, "weld_side", WELD_SIDES[0]) != WELD_SIDES[0]:
            ref = (by * (1.0 if ym > 0 else -1.0)) if f != "web" else bx        # ala: lado 1 = exterior; alma: lado 1 = +sx
            if not OPS.side_ok(op, nA, ref):
                continue
        size = float(op.weld_size) if ty == WELD_TYPES[0] else (tmap[f] if ty == WELD_TYPES[1] else 0.5 * tmap[f])
        w = Weld(f"{tag}-W{k + 1}", ctx.partname, B_name, tuple(map(float, P0)), tuple(map(float, P1)), tuple(map(float, nA)), tuple(map(float, nB)), float(size), 70.0, tag)
        w.kind = ty
        out.append(w)
    return out


def _endplate_geometry(ctx, tag, extended):
    m, shp = ctx.m, ctx.shape
    L = endplate_layout(ctx.op, shp, extended)
    t, hh, gb, wide, rows, hollow = L["t"], L["hh"], L["gb"], L["wide"], L["rows"], L["hollow"]
    poly = [(-wide / 2, -hh), (wide / 2, -hh), (wide / 2, hh), (-wide / 2, hh)]
    # la placa se centra en el eje de la viga a la altura de su cara exterior: si la placa esta alineada con el apoyo y la viga llega esviada, el eje corta
    # el plano de la placa desplazado respecto de Q (en el plano de la cara)
    cth = max(float(np.dot(ctx.bdir, ctx.dir)), 0.05)
    Q0 = ctx.Q + t * (np.asarray(ctx.bdir, float) / cth - np.asarray(ctx.dir, float))
    if cth < 0.9999 and (ctx.op.ep_w <= 0 or ctx.op.ep_h <= 0) and not shp.is_round:     # extremo cortado en ángulo: la sección proyectada sobre la placa es más ancha / alta
        us, vs = [], []
        for (x0_, y0_, x1_, y1_) in shp.rects():
            for a_ in (x0_, x1_):
                for b_ in (y0_, y1_):
                    P_ = ctx.Q + a_ * np.asarray(ctx.bsx, float) + b_ * np.asarray(ctx.bsy, float)
                    P_ = P_ + np.asarray(ctx.bdir, float) * (float(np.dot(Q0 + ctx.dir * t - P_, ctx.dir)) / cth)
                    us.append(float(np.dot(P_ - Q0, ctx.sx)))
                    vs.append(float(np.dot(P_ - Q0, ctx.sy)))
        if ctx.op.ep_w <= 0:
            wide = max(wide, 2.0 * max(abs(min(us)), abs(max(us))) + 1.5)
        if ctx.op.ep_h <= 0:
            ext_ = max(ctx.op.ep_ext, 2.0) if (extended or hollow) else 0.5
            hh = max(hh, max(abs(min(vs)), abs(max(vs))) + ext_)
        poly = [(-wide / 2, -hh), (wide / 2, -hh), (wide / 2, hh), (-wide / 2, hh)]
    pr = _plate_prism(poly, Q0, ctx.sx, ctx.sy, 0.0, t)      # U×V = sx×sy = dir: extruye hacia el miembro
    Fy, Fu = _steel(ctx.op.plate_steel, True)
    ctx.parts.append(Part(f"Placa extrema {tag}", "plate", f"Placa extrema PL {t:g}", Fy, Fu, [pr], t=t))
    st = float(getattr(ctx, "sup_t", 1.0)) if ctx.main_name else 1.0
    off_sup = 0
    for i, v in enumerate(rows):
        for k, sg in enumerate((1, -1)):
            p = Q0 + t * ctx.dir + sg * (gb / 2.0 if not hollow else wide / 2.0 - 1.25) * ctx.sx + v * ctx.sy
            if ctx.main_name and not _on_support(ctx, p - t * ctx.dir):
                off_sup += 1                                            # el perno caería fuera de la cara del principal: no se dibuja
                continue
            ctx.bolts.append(_bolt(f"{tag}-B{i + 1}{k + 1}", p, -ctx.dir, ctx.db, 0.0, t + st,
                                   [(f"Placa extrema {tag}", 0.0, t)] + ([(ctx.main_name, t, t + st)] if ctx.main_name else []), ctx.op.bolt_grade))
    if off_sup:
        ctx.notes.append(f"{m.name}: {off_sup} perno(s) de la placa extrema caen fuera de la cara del principal (la placa es más grande que la cara): no se dibujan.")
    ctx.welds += beam_end_welds(ctx, tag, f"Placa extrema {tag}", t, plane=(Q0 + ctx.dir * t, ctx.dir))           # soldadura de la viga a la placa, con el tipo elegido por cara
    if L.get("dg4") in ("4ES", "8ES"):
        _dg4_stiffeners(ctx, tag, L, Q0 + ctx.dir * t)
    return t


def _dg4_stiffeners(ctx, tag, L, face0):
    """Rigidizadores de la placa extrema 4ES / 8ES (AISC DG4): placas triangulares en el plano del alma, sobre cada ala, de alto hst (la
    extensión de la placa) y largo Lst = hst / tan 30°, soldadas al ala y a la placa por las dos caras."""
    from .checks.endplate_dg4 import stiffener_dims
    shp, op = ctx.shape, ctx.op
    d = float(shp.d)
    hst, Lst = stiffener_dims(L["dg4"], L["pfo"], L["pb"], L["de"])
    ts = float(op.ep_st_t)
    if ts <= 0:                                                     # el requerido por DG4 (3.15) y (3.16), redondeado a 1/16 in
        Fyb = _steel(ctx.m.steel, False)[0]
        Fys = _steel(op.plate_steel, True)[0]
        ts = math.ceil(max(float(shp.tw) * Fyb / Fys, 1.79 * hst * math.sqrt(Fys / 29000.0)) * 16.0 - 1e-9) / 16.0
    Fy, Fu = _steel(op.plate_steel, True)
    w_ = max(float(op.weld_size), 0.25)
    for k, sg in enumerate((1.0, -1.0)):
        y0 = sg * d / 2.0
        poly = [(0.0, y0), (Lst, y0), (0.0, y0 + sg * hst)]
        pr = _plate_prism(poly, face0, ctx.dir, ctx.sy, -ts / 2.0, ts / 2.0)
        nm = f"Rigidizador {tag}-{k + 1}"
        ctx.parts.append(Part(nm, "stiff", f"Rigidizador de la placa extrema PL {ts:g}", Fy, Fu, [pr], t=ts))
        nW = np.cross(np.asarray(ctx.dir, float), np.asarray(ctx.sy, float))
        for j, sw in enumerate((1.0, -1.0)):
            off = nW * sw * ts / 2.0
            p_a, p_b = face0 + ctx.sy * y0 + off, face0 + ctx.dir * Lst + ctx.sy * y0 + off            # contra el ala
            ctx.welds.append(Weld(f"{nm}-F{j + 1}", nm, ctx.m.name, tuple(map(float, p_a)), tuple(map(float, p_b)), tuple(map(float, nW * sw)),
                                  tuple(map(float, ctx.sy * sg)), w_, 70.0, tag))
            p_c, p_d = face0 + ctx.sy * y0 + off, face0 + ctx.sy * (y0 + sg * hst) + off               # contra la placa
            ctx.welds.append(Weld(f"{nm}-P{j + 1}", nm, f"Placa extrema {tag}", tuple(map(float, p_c)), tuple(map(float, p_d)), tuple(map(float, nW * sw)),
                                  tuple(map(float, ctx.dir)), w_, 70.0, tag))


def _weld_geometry(ctx, tag):
    """Alas soldadas a tope contra el apoyo; el alma lleva una placa simple atornillada."""
    shp = ctx.shape
    if _is_open(shp):
        _tab_geometry(ctx, tag)
    if ctx.main_name:
        plane = (ctx.Q + np.asarray(ctx.sn, float) * 0.06, ctx.sn) if ctx.oblique else None          # llega esviada: el extremo de la viga se corta en ángulo contra la cara
        fw = beam_end_welds(ctx, f"{tag}f", ctx.main_name, 0.06, faces=("top", "bot"), plane=plane)      # alas soldadas al soporte con el tipo elegido por ala
        keep = [w for w in fw if all(_on_support(ctx, q, -0.02) for q in (w.p0, w.p1, 0.5 * (np.asarray(w.p0, float) + np.asarray(w.p1, float))))]
        if len(keep) < len(fw):
            ctx.notes.append(f"{ctx.m.name}: parte de las alas de la viga queda fuera de la cara del principal: sin soldadura en {len(fw) - len(keep)} cordón(es).")
        ctx.welds += keep
    return 0.12


# ================================================================================================== empalme de viga con cubreplacas
def splice_layout(op, shp) -> dict:
    """Medidas del empalme de viga con cubreplacas (todas en in), medidas a lo largo de la viga desde el CENTRO de la junta (x > 0 = lado del miembro):
    cubreplaca exterior de cada ala (ancho bo, espesor to), interiores opcionales (ancho bi, espesor ti, a cada lado del alma desde li0 hasta li1),
    placas del alma (alto Hw, espesor tw), pernos (xs de las alas y del alma, gramil gf, filas del alma ys) y semilargos de las placas (xf, xw)."""
    from .common import bolt_db, edge_min, hole_std
    db = bolt_db(op.bolt_size)
    dh = hole_std(db)
    d, bf, tf, tw = shp.d, shp.bf, shp.tf, shp.tw
    kd = shp.kdes if getattr(shp, "kdes", 0) > 0 else tf + 0.5
    gap = max(float(op.sp_gap), 0.0)
    e = float(op.sp_e) if op.sp_e > 0 else max(1.5, math.ceil(1.5 * db * 8.0 - 1e-9) / 8.0)
    s = max(float(op.bolt_s), 2.667 * db)
    fl_b = op.sp_flange != "Soldada"
    we_b = op.sp_web != "Soldada"
    to = max(float(op.plate_t), 0.25)
    ti = (float(op.sp_ti) if op.sp_ti > 0 else max(math.ceil(to / 2.0 * 8.0 - 1e-9) / 8.0, 0.375)) if op.sp_inner else 0.0
    rad = max(kd - tf, 0.0)                                         # radio del filete alma-ala: las placas interiores lo libran
    li0 = tw / 2.0 + rad + 0.125
    li1 = bf / 2.0 - (0.0 if fl_b else max(float(op.weld_size), 0.25) + 0.25)
    bi = max(li1 - li0, 0.5)
    bo = float(op.sp_bf) if op.sp_bf > 0 else (bf if fl_b else max(bf - 1.0, 2.0))
    nf = max(int(op.sp_nf), 1)
    if op.sp_gf > 0:
        gf = float(op.sp_gf)
    else:
        gf = min(5.5, bf - 2.0 * max(edge_min(db), 1.25))
        if op.sp_inner:
            gf = max(gf, 2.0 * (li0 + max(edge_min(db), 1.0)))       # los pernos atraviesan también las placas interiores
    xs_f = [gap / 2.0 + e + i * s for i in range(nf)] if fl_b else []
    if fl_b:
        xf = gap / 2.0 + e + (nf - 1) * s + e
        lf = 0.0
    else:
        lf = float(op.sp_lf) if op.sp_lf > 0 else max(6.0, math.ceil(1.5 * bo))
        xf = gap / 2.0 + lf
    # alma: placas a los dos lados, centradas en el peralte
    T = d - 2.0 * kd - 0.25                                          # alto libre entre los filetes alma-ala
    g = max(float(op.bolt_g), 2.667 * db)
    cw = max(int(op.sp_cw), 1)
    if we_b:
        fit = max(2, int((T - 2.0 * e) / s) + 1)
        nw = min(int(op.sp_nw), fit) if op.sp_nw > 0 else fit
        nw = max(nw, 1)
        Hw = min((nw - 1) * s + 2.0 * e, T)
        ys = [(i - (nw - 1) / 2.0) * s for i in range(nw)]
        xs_w = [gap / 2.0 + e + j * g for j in range(cw)]
        xw = gap / 2.0 + e + (cw - 1) * g + e
        lw = 0.0
    else:
        nw, ys, xs_w = 0, [], []
        Hw = max(T, 3.0)
        lw = float(op.sp_lw) if op.sp_lw > 0 else max(4.0, math.ceil(Hw / 2.0))
        xw = gap / 2.0 + lw
    return dict(db=db, dh=dh, gap=gap, e=e, s=s, g=g, to=to, ti=ti, bo=bo, bi=bi, li0=li0, li1=li1, gf=gf, nf=nf, xs_f=xs_f, xf=xf, lf=lf,
                tw=max(float(op.sp_tw), 0.25), Hw=Hw, nw=nw, cw=cw, ys=ys, xs_w=xs_w, xw=xw, lw=lw, T=T, fl_b=fl_b, we_b=we_b, inner=bool(op.sp_inner))


def _splice_geometry(ctx, tag):
    """Empalme de viga con cubreplacas: el miembro sigue al principal en línea, con una separación sp_gap entre los extremos.  Cubreplaca exterior en cada
    ala (y dos interiores opcionales), dos placas en el alma; cada grupo atornillado (pernos a cada lado de la junta) o soldado (filetes sobre cada viga).
    Devuelve la distancia de Q al inicio del miembro (la separación de la junta)."""
    shp, op = ctx.shape, ctx.op
    if shp.kind != W_SHAPE:
        ctx.notes.append(f"{ctx.m.name}: el empalme con cubreplacas exige un perfil I (W); no se arma.")
        return float(op.sp_gap)
    Aax = ctx.mfr[0] if ctx.mfr is not None else None
    if not ctx.main_name or Aax is None or abs(float(np.dot(ctx.dir, Aax))) < 0.999:
        ctx.notes.append(f"{ctx.m.name}: el empalme exige que el miembro siga al principal en línea (mismo eje) y que el principal termine en el nudo; no se arma.")
        return float(op.sp_gap)
    if abs(float(ctx.mshape.d) - float(shp.d)) > 0.13:
        ctx.notes.append(f"{ctx.m.name}: peraltes distintos ({ctx.mshape.label} y {shp.label}): el empalme necesita rellenos (no se modelan).")
    L = splice_layout(op, shp)
    d, tf, tw = shp.d, shp.tf, shp.tw
    xc = L["gap"] / 2.0                                              # centro de la junta, medido desde Q
    Fy, Fu = _steel(op.plate_steel, True)
    beam_of = lambda x: ctx.main_name if x < 0 else ctx.partname    # noqa: E731  viga bajo un punto de la placa (− = principal, + = miembro)
    wsy = 1.0 if float(np.dot(np.cross(ctx.dir, ctx.sx), ctx.sy)) >= 0 else -1.0       # W = dir × sx apunta a ±sy
    wsx = 1.0 if float(np.dot(np.cross(ctx.dir, ctx.sy), ctx.sx)) >= 0 else -1.0       # W = dir × sy apunta a ±sx

    def flat(name, label, x0, x1, l0, l1, v0, v1, t):              # placa paralela a las alas: (x a lo largo, l a lo ancho, v en el peralte)
        w0, w1 = sorted((wsy * v0, wsy * v1))
        pr = _plate_prism([(xc + x0, l0), (xc + x1, l0), (xc + x1, l1), (xc + x0, l1)], ctx.Q, ctx.dir, ctx.sx, w0, w1)
        ctx.parts.append(Part(name, "plate", label, Fy, Fu, [pr], t=t))

    def side(name, label, x0, x1, v0, v1, l0, l1, t):               # placa paralela al alma
        w0, w1 = sorted((wsx * l0, wsx * l1))
        pr = _plate_prism([(xc + x0, v0), (xc + x1, v0), (xc + x1, v1), (xc + x0, v1)], ctx.Q, ctx.dir, ctx.sy, w0, w1)
        ctx.parts.append(Part(name, "plate", label, Fy, Fu, [pr], t=t))

    P = lambda x, l, v: ctx.at(xc + x, l, v)                         # noqa: E731
    to, ti, bo = L["to"], L["ti"], L["bo"]
    xf, xw = L["xf"], L["xw"]
    wv = float(op.weld_size)
    nm_o, nm_i, nm_w = {}, {}, {}
    for k, sg in ((0, 1.0), (1, -1.0)):                              # 0 = ala superior, 1 = ala inferior
        side_ = "S" if k == 0 else "I"
        vo = sg * d / 2.0
        nm_o[k] = f"Cubreplaca {tag}-{side_}"
        flat(nm_o[k], f"Cubreplaca exterior PL {to:g} × {bo:g} × {2 * xf:g}", -xf, xf, -bo / 2.0, bo / 2.0, vo, vo + sg * to, to)
        if L["inner"]:
            vi = sg * (d / 2.0 - tf)
            for j, sl in ((0, 1.0), (1, -1.0)):
                nm = f"Cubreplaca {tag}-{side_}{'a' if j == 0 else 'b'}"
                nm_i[(k, j)] = nm
                l0, l1 = sorted((sl * L["li0"], sl * L["li1"]))
                flat(nm, f"Cubreplaca interior PL {ti:g} × {L['bi']:.3g} × {2 * xf:g}", -xf, xf, l0, l1, vi, vi - sg * ti, ti)
        if L["fl_b"]:                                                # pernos de las alas: cabeza sobre la cubreplaca exterior, eje hacia el alma
            nb = 0
            for x in [-x_ for x_ in L["xs_f"]] + L["xs_f"]:
                for lat in (-L["gf"] / 2.0, L["gf"] / 2.0):
                    nb += 1
                    grip = [(nm_o[k], 0.0, to), (beam_of(x), to, to + tf)]
                    if L["inner"]:
                        grip.append((nm_i[(k, 0 if lat > 0 else 1)], to + tf, to + tf + ti))
                    b = _bolt(f"{tag}-F{side_}{nb}", P(x, lat, vo + sg * to), -sg * ctx.sy, L["db"], 0.0, grip[-1][2], grip, op.bolt_grade)
                    b.planes = 2 if L["inner"] else 1
                    ctx.bolts.append(b)
        else:                                                        # filetes: bordes largos de la exterior (y de las interiores) y su extremo, sobre cada viga
            for sx_, x0, x1 in ((-1.0, -xf, -xc), (1.0, xc, xf)):
                bm = beam_of(sx_)
                for sl in (1.0, -1.0):
                    ctx.welds.append(Weld(f"{nm_o[k]}-L{'+' if sx_ > 0 else '-'}{'a' if sl > 0 else 'b'}", nm_o[k], bm, tuple(map(float, P(x0, sl * bo / 2.0, vo))),
                                          tuple(map(float, P(x1, sl * bo / 2.0, vo))), tuple(map(float, ctx.sx * sl)), tuple(map(float, ctx.sy * sg)), wv, 70.0, tag))
                xe = x0 if sx_ < 0 else x1
                ctx.welds.append(Weld(f"{nm_o[k]}-T{'+' if sx_ > 0 else '-'}", nm_o[k], bm, tuple(map(float, P(xe, -bo / 2.0, vo))), tuple(map(float, P(xe, bo / 2.0, vo))),
                                      tuple(map(float, ctx.dir * sx_)), tuple(map(float, ctx.sy * sg)), wv, 70.0, tag))
                if L["inner"]:
                    vi = sg * (d / 2.0 - tf)
                    for j, sl in ((0, 1.0), (1, -1.0)):
                        nm = nm_i[(k, j)]
                        for edge, nrm in ((L["li1"], 1.0), (L["li0"], -1.0)):
                            ctx.welds.append(Weld(f"{nm}-L{'+' if sx_ > 0 else '-'}{'e' if nrm > 0 else 'i'}", nm, bm, tuple(map(float, P(x0, sl * edge, vi))),
                                                  tuple(map(float, P(x1, sl * edge, vi))), tuple(map(float, ctx.sx * sl * nrm)), tuple(map(float, -ctx.sy * sg)), wv, 70.0, tag))
    # ---- placas del alma
    Hw, tp = L["Hw"], L["tw"]
    for j, sl in ((0, 1.0), (1, -1.0)):
        nm = f"Placa alma {tag}-{'a' if j == 0 else 'b'}"
        nm_w[j] = nm
        l0, l1 = sorted((sl * tw / 2.0, sl * (tw / 2.0 + tp)))
        side(nm, f"Placa de alma PL {tp:g} × {Hw:.3g} × {2 * xw:g}", -xw, xw, -Hw / 2.0, Hw / 2.0, l0, l1, tp)
    if L["we_b"]:
        nb = 0
        for x in [-x_ for x_ in L["xs_w"]] + L["xs_w"]:
            for y in L["ys"]:
                nb += 1
                grip = [(nm_w[0], 0.0, tp), (beam_of(x), tp, tp + tw), (nm_w[1], tp + tw, 2 * tp + tw)]
                b = _bolt(f"{tag}-W{nb}", P(x, tw / 2.0 + tp, y), -ctx.sx, L["db"], 0.0, 2 * tp + tw, grip, op.bolt_grade)
                b.planes = 2
                ctx.bolts.append(b)
    else:
        for sx_, x0, x1 in ((-1.0, -xw, -xc), (1.0, xc, xw)):
            bm = beam_of(sx_)
            xe = x0 if sx_ < 0 else x1
            for j, sl in ((0, 1.0), (1, -1.0)):
                nm = nm_w[j]
                lw_ = sl * tw / 2.0
                for v, nv in ((Hw / 2.0, 1.0), (-Hw / 2.0, -1.0)):
                    ctx.welds.append(Weld(f"{nm}-L{'+' if sx_ > 0 else '-'}{'s' if nv > 0 else 'i'}", nm, bm, tuple(map(float, P(x0, lw_, v))), tuple(map(float, P(x1, lw_, v))),
                                          tuple(map(float, ctx.sy * nv)), tuple(map(float, ctx.sx * sl)), wv, 70.0, tag))
                ctx.welds.append(Weld(f"{nm}-T{'+' if sx_ > 0 else '-'}", nm, bm, tuple(map(float, P(xe, lw_, -Hw / 2.0))), tuple(map(float, P(xe, lw_, Hw / 2.0))),
                                      tuple(map(float, ctx.dir * sx_)), tuple(map(float, ctx.sx * sl)), wv, 70.0, tag))
    return L["gap"]


def _continuity(ctx, nd, tag, main_frame_, mshape, t, wsize=0.25, welds=None):
    """Placas de continuidad dentro de una columna I frente a las alas de la viga que llega a su ala (operacion «Placas de continuidad»)."""
    if mshape.kind != W_SHAPE:
        return []
    A, msx, msy = main_frame_
    d2 = (float(np.dot(ctx.dir, msx)), float(np.dot(ctx.dir, msy)))
    if abs(d2[1]) < 0.6 * max(math.hypot(*d2), 1e-9):       # no llega por la cara del ala (de lado a lo largo de d)
        return []
    t = max(float(t), 0.25)
    out = []
    Fy, Fu = _steel("ASTM A36", True)
    dm, tfm = ctx.shape.d, (ctx.shape.tf if ctx.shape.tf > 0 else 0.5)
    for k, lv in enumerate((dm / 2.0 - tfm / 2.0, -(dm / 2.0 - tfm / 2.0))):
        base = ctx.P0 + lv * ctx.sy                       # punto del eje principal a la altura de esa ala
        zc = float(np.dot(base, A))
        for j, sg in enumerate((1, -1)):
            x0, x1 = sg * mshape.tw / 2.0, sg * mshape.bf / 2.0
            y0, y1 = -(mshape.d / 2.0 - mshape.tf), (mshape.d / 2.0 - mshape.tf)
            poly = [(min(x0, x1), y0), (max(x0, x1), y0), (max(x0, x1), y1), (min(x0, x1), y1)]
            pr = Prism(poly=poly, o=tuple(map(float, A * (zc - t / 2.0))), U=tuple(map(float, msx)), V=tuple(map(float, msy)), w0=0.0, w1=t)
            nm = f"Continuidad {tag}-{k + 1}{j + 1}"
            out.append(Part(nm, "stiff", f"Placa de continuidad PL {t:g}", Fy, Fu, [pr], t=t))
            if welds is not None and ctx.main_name:                # cordones al alma y a la cara interna de las dos alas, por las dos caras de la placa
                zc_ = A * zc
                yin = mshape.d / 2.0 - mshape.tf
                for sz, nA in ((t / 2.0, A), (-t / 2.0, -A)):
                    base_ = A * (zc + sz)
                    for (pa, pb, nB_) in ((base_ + msx * x0 + msy * y0, base_ + msx * x0 + msy * y1, msx * sg),                    # contra el alma
                                          (base_ + msx * x0 + msy * y1, base_ + msx * x1 + msy * y1, -msy),                       # contra el ala superior
                                          (base_ + msx * x0 + msy * y0, base_ + msx * x1 + msy * y0, msy)):                       # contra el ala inferior
                        welds.append(Weld(f"{nm}-W{len(welds) + 1}", nm, ctx.main_name, tuple(map(float, pa)), tuple(map(float, pb)), tuple(map(float, nA * (1 if sz > 0 else 1))),
                                          tuple(map(float, nB_)), float(wsize), 70.0, f"C{tag}"))
    return out


def cope_prisms(shape, o, sx, sy, A, s0, s1, ct, cb, cl):
    """Viga I con corte (cope) en el extremo: alma como poligono con las muescas y alas acortadas.  Profundidades ct / cb y longitud cl en in."""
    d, bf, tf, tw = shape.d, shape.bf, shape.tf, shape.tw
    ct, cb, cl = max(ct, 0.0), max(cb, 0.0), max(cl, 0.0)
    # el alma va solo ENTRE las alas (las alas son prismas aparte): si el alma llegara hasta el borde exterior, sus caras coincidirían con las de las alas
    # (parpadeo y líneas de más en el visor, y volumen repetido en la malla); en la zona del corte sube o baja hasta la profundidad del corte
    top_in, bot_in = d / 2 - tf, -d / 2 + tf
    pts = []
    if cb > 0:
        pts += [(s0, -d / 2 + cb), (s0 + cl, -d / 2 + cb), (s0 + cl, bot_in)]
    else:
        pts += [(s0, bot_in)]
    pts += [(s1, bot_in), (s1, top_in)]
    if ct > 0:
        pts += [(s0 + cl, top_in), (s0 + cl, d / 2 - ct), (s0, d / 2 - ct)]
    else:
        pts += [(s0, top_in)]
    o = tuple(map(float, o))
    web = Prism(poly=[(float(a), float(b)) for a, b in pts], o=o, U=tuple(map(float, A)), V=tuple(map(float, sy)), w0=-tw / 2.0, w1=tw / 2.0)
    U, V = tuple(map(float, sx)), tuple(map(float, sy))
    st = s0 + (cl if ct > 0 else 0.0)
    sb = s0 + (cl if cb > 0 else 0.0)
    return [web,
            Prism(poly=[(-bf / 2, d / 2 - tf), (bf / 2, d / 2 - tf), (bf / 2, d / 2), (-bf / 2, d / 2)], o=o, U=U, V=V, w0=float(st), w1=float(s1)),
            Prism(poly=[(-bf / 2, -d / 2), (bf / 2, -d / 2), (bf / 2, -d / 2 + tf), (-bf / 2, -d / 2 + tf)], o=o, U=U, V=V, w0=float(sb), w1=float(s1))]


def _in_prism(pr, P, c=0.0):
    """Mascara de los puntos P (N, 3) que caen dentro del prisma `pr` (envolvente de su poligono) inflado en c (in)."""
    o, U, V = np.asarray(pr.o, float), np.asarray(pr.U, float), np.asarray(pr.V, float)
    W = np.cross(U, V)
    d = P - o
    u, v, w = d @ U, d @ V, d @ W
    inw = (w >= pr.w0 - c) & (w <= pr.w1 + c)
    if pr.circle is not None:
        return inw & (np.hypot(u, v) <= pr.circle[0] + c)
    poly = np.asarray(pr.poly, float)
    return inw & (u >= poly[:, 0].min() - c) & (u <= poly[:, 0].max() + c) & (v >= poly[:, 1].min() - c) & (v <= poly[:, 1].max() + c)


def auto_cope(shp, base, dirv, sx, sy, solids, c=0.5, step=0.25):
    """Corte (cope) minimo de una viga I para que sus alas y su alma libren los solidos `solids` (prismas del miembro principal) con una holgura `c`.
    `base` = punto donde empieza la viga (su extremo), `dirv` = hacia afuera; las coordenadas (x, y) de la seccion son (sx, sy).  -> (ct, cb, cl) en in."""
    pts, ys, ss = [], [], []
    ss_ = np.arange(step / 2.0, 18.0, step)
    for (x0, y0, x1, y1) in shp.rects():
        xs_ = np.arange(x0 + step / 2.0, x1, step) if x1 - x0 > step else np.array([(x0 + x1) / 2.0])
        ys_ = np.arange(y0 + step / 2.0, y1, step) if y1 - y0 > step else np.array([(y0 + y1) / 2.0])
        X, Y, S = np.meshgrid(xs_, ys_, ss_, indexing="ij")
        X, Y, S = X.ravel(), Y.ravel(), S.ravel()
        pts.append(base + np.outer(S, dirv) + np.outer(X, sx) + np.outer(Y, sy))
        ys.append(Y)
        ss.append(S)
    if not pts:
        return 0.0, 0.0, 0.0
    P, Y, S = np.vstack(pts), np.concatenate(ys), np.concatenate(ss)
    hit = np.zeros(len(P), bool)
    for pr in solids:
        hit |= _in_prism(pr, P, c)
    if not hit.any():
        return 0.0, 0.0, 0.0
    Yh, Sh = Y[hit], S[hit]
    top, bot = Yh[Yh > 0], Yh[Yh <= 0]
    up = lambda v: math.ceil(v / 0.25 - 1e-9) * 0.25            # noqa: E731
    ct = up(shp.d / 2.0 - float(top.min())) if len(top) else 0.0
    cb = up(float(bot.max()) + shp.d / 2.0) if len(bot) else 0.0
    ct = max(ct, up(shp.tf)) if ct > 0 else 0.0
    cb = max(cb, up(shp.tf)) if cb > 0 else 0.0
    cl = up(float(Sh.max()) + step / 2.0)
    return ct, cb, cl


def auto_cope_for(nd, m, op=None):
    """Cope automatico de la viga `m` (viga I que llega al principal con placa simple o doble angulo): (ct, cb, cl) o None si no hace falta o no aplica."""
    op = op or next((o for o in nd.operations if o.is_connection and o.member == m.name), None)
    if op is None or op.kind not in (OP_TAB, OP_DANG) or not getattr(op, "cope_auto", False) or tab_extra(nd, m, op) > 0:
        return None
    shp = shape_of(m.shape)
    if shp.kind != W_SHAPE or any(o.kind in (OP_COPE, OP_CUT) and (o.member == m.name or m.name in (o.targets or [])) for o in nd.operations):
        return None
    mshape = shape_of(nd.main_shape)
    A, msx, msy = main_frame(nd)
    lneg, lpos = nd.lengths()
    if lneg + lpos < 1.0:
        lneg = lpos = 24.0
    solids = section_prisms(mshape, (0, 0, 0), msx, msy, A, -lneg, lpos)
    info = attach_info(nd, m)
    if not info["touches"]:
        return None
    _, sx, sy = member_frame(m)
    ret = skew_retreat(shp, flat_support_normal(nd, m), info["dir"], sx, sy)                  # llega esviada: el extremo de la viga se retrasa
    ct, cb, cl = auto_cope(shp, info["Q"] + info["dir"] * (gap_eff(m) + ret), info["dir"], sx, sy, solids)
    return (ct, cb, cl) if (ct > 0 or cb > 0) else None


# ================================================================================================== cartelas (placa comun por plano)
def _clear_of_main(shp, start, dirv, sx, sy, ext, msx, msy) -> float:
    """Cuánto hay que retrasar un miembro (a lo largo de su eje) para que las esquinas de su sección no queden dentro de la sección del principal."""
    rects = outer_extent(shp)
    if isinstance(rects, tuple):                                  # redondo o libre: puntos del círculo / de la caja
        R = shp.d / 2.0 if rects[0] == "circle" else max(shp.d, shp.bf) / 2.0
        pts = [(R * math.cos(a), R * math.sin(a)) for a in np.linspace(0.0, 2.0 * math.pi, 24, endpoint=False)]
    else:                                                         # el contorno de cada rectángulo muestreado: el máximo no siempre está en una esquina
        pts = []
        for (x0, y0, x1, y1) in rects:
            nx, ny = max(int(math.ceil((x1 - x0) / 0.5)), 1), max(int(math.ceil((y1 - y0) / 0.5)), 1)
            for i in range(nx + 1):
                x = x0 + (x1 - x0) * i / nx
                pts += [(x, y0), (x, y1)]
            for j in range(1, ny):
                y = y0 + (y1 - y0) * j / ny
                pts += [(x0, y), (x1, y)]
    d2 = (float(np.dot(dirv, msx)), float(np.dot(dirv, msy)))
    best = 0.0
    for (a, b) in pts:
        P = start + sx * a + sy * b
        o2 = (float(np.dot(P, msx)), float(np.dot(P, msy)))
        r = ray_exit(ext, o2, d2)
        if r is not None and r > best:
            best = r
    return best + 0.1 if best > 1e-6 else best


def _hull(pts):
    """Envolvente convexa (Andrew) de puntos 2D."""
    P = sorted(set((round(p[0], 5), round(p[1], 5)) for p in pts))
    if len(P) <= 2:
        return P
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def _gusset_base_s(ctx, v):
    """`s` de la esquina de la base de la cartela en el borde `v` (en sy): sobre la cara plana del apoyo (empotrada EMBED) si se conoce, si no −EMBED."""
    try:
        fs = 0.0
        if ctx.sn is not None and abs(float(np.dot(unit(ctx.sx), ctx.sn))) < 0.02:      # solo si la cartela es perpendicular a la cara (sin esviaje en su plano)
            fs = float(ctx.face_s(0.0, v))
    except Exception:                                                         # noqa: BLE001
        fs = 0.0
    return fs - EMBED if -60.0 < fs < 0.0 else -EMBED


def _gusset_outline(ctx):
    """Puntos (3D, en el plano de la cartela) del contorno de la cartela de un miembro: base sobre el principal y punta bajo el miembro.
    Las medidas (largo, ancho de la base, ancho de la punta y corte de esquinas) se pueden fijar en la operación; 0 = automático."""
    m, shp, op = ctx.m, ctx.shape, ctx.op
    dm = max(min(shp.d if not shp.is_round else shp.d, 16.0), 4.0)
    hb = op.gus_hb if op.gus_hb > 0 else max(dm * 1.05, 7.0)
    hm = op.gus_hm if op.gus_hm > 0 else max(dm * 0.9, 5.0)
    if shp.kind == W_SHAPE and op.gus_hm <= 0:                    # la cartela va entre las alas del perfil I
        hm = min(hm, max(float(shp.d) - 2.0 * float(shp.tf) - 0.2, 2.0))
        if op.gus_hb <= 0:
            hb = min(hb, hm)                                          # sin ensanche: el traslape con el miembro queda entre sus alas
    if shp.kind == HSS_RECT and op.gus_hm <= 0:                  # un tubo con ranura: la cartela atraviesa sus paredes
        hm = max(hm, float(shp.d) + 1.0)
        hb = max(hb, hm)
    rows = max(1, int(op.n_bolts))
    s = max(op.bolt_s, VAL.min_spacing(op.bolt_size))
    ov = (rows - 1) * s + 3.0 + 1.0
    push = float(getattr(ctx, "push", 0.0))                      # el miembro inclinado se aleja del principal hasta que su sección no lo toque
    gl = max((2.0 if op.kind == OP_GUSSET else 6.0) + float(m.gap), 0.5) + push        # el desplazamiento del miembro sobre su eje (gap) mueve también sus pernos / su traslape
    tip = gl + (ov if op.kind == OP_GUSSET else 4.0)             # la cartela entra en el miembro (traslape): pernos o cordones
    if op.gus_L > 0:
        tip = max(op.gus_L, gl + 1.0)                            # largo de la cartela desde el apoyo; el miembro queda donde estaba
    cut = min(max(op.gus_cut, 0.0), hm / 2.0, max(tip, 0.1))
    yc = _open_plate(ctx, 0.0)[2] if not shp.is_hollow else 0.0       # la punta se centra en la pared del ángulo / canal que lleva los pernos
    # base: los bordes paralelos al miembro llegan hasta la cara del apoyo (con un miembro inclinado la base sigue la cara, sin picos que sobresalgan
    # por debajo del miembro ni escalones por encima)
    pts = [ctx.at(_gusset_base_s(ctx, -hb / 2.0), 0.0, -hb / 2.0), ctx.at(_gusset_base_s(ctx, hb / 2.0), 0.0, hb / 2.0)]
    if cut > 1e-6:
        pts += [ctx.at(tip - cut, 0.0, yc + hm / 2.0), ctx.at(tip, 0.0, yc + hm / 2.0 - cut), ctx.at(tip, 0.0, yc - hm / 2.0 + cut), ctx.at(tip - cut, 0.0, yc - hm / 2.0)]
    else:
        pts += [ctx.at(tip, 0.0, yc + hm / 2.0), ctx.at(tip, 0.0, yc - hm / 2.0)]
    return pts, gl, ov, hm


def _gusset_members(ctxs, nd, mdl=None):
    """Una cartela por plano: la envolvente de los contornos de los miembros que comparten plano (p. ej. las dos diagonales de una V)."""
    groups = []
    for c in ctxs:
        if c.op.kind not in GUSSET_OPS:
            continue
        n = unit(c.sx)
        for g in groups:
            if abs(float(np.dot(g["n"], n))) > 0.999 and abs(float(np.dot(g["n"], c.P0 - g["P0"]))) < 0.05:
                g["items"].append(c)
                break
        else:
            groups.append({"n": n, "P0": c.P0, "items": [c]})
    out = []
    main_part = next((q for q in mdl.parts if q.name == nd.main_name), None) if mdl is not None else None
    for g in groups:                                               # en un mismo plano, solo comparten cartela los miembros cuyos contornos se tocan (no los de lados opuestos del principal)
        if len(g["items"]) < 2:
            out.append(g)
            continue
        n = g["n"]
        ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = unit(np.cross(ref, n))
        e2 = np.cross(n, e1)
        polys = []
        for c in g["items"]:
            pts = [(float(np.dot(np.asarray(q) - g["P0"], e1)), float(np.dot(np.asarray(q) - g["P0"], e2))) for q in _gusset_outline(c)[0]]
            polys.append(PCLIP.ccw(_hull(pts)))
        comp = list(range(len(polys)))
        def find(i):
            while comp[i] != i:
                i = comp[i]
            return i
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                ci, cj = g["items"][i], g["items"][j]
                mid = (ci.Q + cj.Q) / 2.0 + 0.1 * (ci.dir + cj.dir) / 2.0
                if main_part is None or not bool(part_mask(main_part, mid[None, :])[0]):       # el principal no se interpone entre los dos apoyos: comparten cartela
                    comp[find(j)] = find(i)
        roots = {}
        for i, c in enumerate(g["items"]):
            roots.setdefault(find(i), []).append(c)
        for items in roots.values():
            out.append({"n": unit(items[0].sx), "P0": items[0].P0, "items": items})
    return out


def _slot_tube(part, c, u0, width, w_tip_s):
    """Abre en las paredes de un tubo rectangular (las que cruza el plano de la cartela) una ranura de ancho `width` centrada en el lateral `u0` desde el extremo
    de llegada hasta `w_tip_s` (distancia `s` del apoyo a lo largo del miembro).  Devuelve True si se abrió."""
    done = False
    new = []
    for pr in part.prisms:
        W = np.cross(np.asarray(pr.U, float), np.asarray(pr.V, float))
        ok = (pr.circle is None and len(pr.poly) == 4 and abs(float(np.dot(W, c.dir))) > 0.99 and abs(float(np.dot(np.asarray(pr.U, float), c.sx))) > 0.99
              and abs(float(np.dot(np.asarray(pr.V, float), c.sy))) > 0.99)
        if not ok:
            new.append(pr)
            continue
        xs = sorted(q[0] for q in pr.poly)
        ys = sorted(q[1] for q in pr.poly)
        x0, x1, y0, y1 = xs[0], xs[-1], ys[0], ys[-1]
        sgn = 1.0 if float(np.dot(np.cross(np.asarray(pr.U, float), np.asarray(pr.V, float)), c.dir)) > 0 else -1.0        # U y V siguen a sx y sy; u crece con sx
        ou = float(np.dot(np.asarray(pr.o, float) - c.Q, c.sx))                                                           # lateral del origen del prisma
        a, b = u0 - width / 2.0 - ou, u0 + width / 2.0 - ou                                                               # ranura en la coordenada u del prisma
        if not (x0 < a and b < x1) or (y1 - y0) > (x1 - x0) * 0.5:                                                         # solo las paredes anchas que cruza el plano
            new.append(pr)
            continue
        wtip = float(np.dot(c.Q + c.dir * w_tip_s - np.asarray(pr.o, float), W))
        lo, hi = (pr.w0, min(max(wtip, pr.w0), pr.w1)) if sgn > 0 else (min(max(wtip, pr.w0), pr.w1), pr.w1)
        if hi - lo < 1e-6:
            new.append(pr)
            continue
        import copy as _cp
        if not pr.holes and not pr.holes_extra and not pr.cut_cyls:
            # una sola pieza con muesca (contorno en el plano de la pared, extruido en su espesor): sin juntas entre trozos que se vean en el visor
            q = _cp.copy(pr)
            Wv = np.cross(np.asarray(pr.U, float), np.asarray(pr.V, float))
            q.V = tuple(map(float, Wv))                                  # U × W_viejo = −V_viejo: el espesor queda en −v
            w0_, w1_ = float(pr.w0), float(pr.w1)
            if sgn > 0:                                                  # la muesca va en el extremo w0 (lado de llegada)
                poly = [(x0, w0_), (a, w0_), (a, hi), (b, hi), (b, w0_), (x1, w0_), (x1, w1_), (x0, w1_)]
            else:
                poly = [(x0, w0_), (x1, w0_), (x1, w1_), (b, w1_), (b, lo), (a, lo), (a, w1_), (x0, w1_)]
            if (sgn > 0 and hi >= w1_ - 1e-6) or (sgn < 0 and lo <= w0_ + 1e-6):
                poly = None                                              # la ranura ocupa toda la pared: se usan las dos tiras
            if poly is not None:
                q.poly = PCLIP.ccw(poly)
                q.w0, q.w1 = -y1, -y0
                q.holes, q.holes_extra, q.cut_planes = [], [], list(pr.cut_planes)
                new.append(q)
                done = True
                continue
        rest = _cp.copy(pr)
        if sgn > 0:
            rest.w0 = hi
        else:
            rest.w1 = lo
        parts_ = [rest] if rest.w1 - rest.w0 > 1e-6 else []
        for (xa, xb) in ((x0, a), (b, x1)):
            q = _cp.copy(pr)
            q.poly = [(xa, y0), (xb, y0), (xb, y1), (xa, y1)]
            q.w0, q.w1 = lo, hi
            q.holes, q.holes_extra, q.cut_planes = [], [], list(pr.cut_planes)
            parts_.append(q)
        new += parts_
        done = True
    if done:
        part.prisms = new
    return done


def _prism_solid(pr):
    """(vértices, aristas) de un prisma como sólido (tubos y cilindros: anillos de 24 puntos en cada tapa)."""
    if pr.circle is not None:
        ro = pr.circle[0]
        V = [np.asarray(pr.to_global(ro * math.cos(a), ro * math.sin(a), w), float) for w in (pr.w0, pr.w1) for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)]
        E = [(k, (k + 1) % 24) for k in range(24)] + [(24 + k, 24 + (k + 1) % 24) for k in range(24)] + [(k, 24 + k) for k in range(24)]
        return V, E
    if len(pr.poly) < 3:
        return [], []
    m = len(pr.poly)
    V = [np.asarray(pr.to_global(u, v, w), float) for w in (pr.w0, pr.w1) for (u, v) in pr.poly]
    return V, [(k, (k + 1) % m) for k in range(m)] + [(m + k, m + (k + 1) % m) for k in range(m)] + [(k, m + k) for k in range(m)]


def _slab_sections(prisms, P0, n, e1, e2, lat, t, back=None):
    """Sección de un sólido (unión convexa de `prisms`) con la losa de la cartela [lat − t/2, lat + t/2]: {union, lo, hi} = polígonos convexos CCW en el plano
    de la cartela (e1, e2 desde P0): la envolvente de lo que cae dentro de la losa y las secciones con cada cara de la cartela (None si no la cruza).
    `back` = (dirección 2D, largo): el sólido se prolonga hacia atrás (una viga cuyo extremo queda separado del soporte)."""
    lo, hi = lat - t / 2.0, lat + t / 2.0
    pts = {"union": [], "lo": [], "hi": []}
    for pr in prisms:
        V, E = _prism_solid(pr)
        if not V:
            continue
        d = [float(np.dot(q - P0, n)) for q in V]
        for k, q in enumerate(V):
            if lo - 1e-9 <= d[k] <= hi + 1e-9:
                pts["union"].append(q)
            if abs(d[k] - lo) < 1e-9:
                pts["lo"].append(q)
            if abs(d[k] - hi) < 1e-9:
                pts["hi"].append(q)
        for (a, b) in E:
            da, db = d[a], d[b]
            if abs(db - da) < 1e-12:
                continue
            for plane, key in ((lo, "lo"), (hi, "hi")):
                tt = (plane - da) / (db - da)
                if 0.0 < tt < 1.0:
                    q = V[a] + tt * (V[b] - V[a])
                    pts[key].append(q)
                    pts["union"].append(q)
    out = {}
    for key, lst in pts.items():
        xy = [(float(np.dot(q - P0, e1)), float(np.dot(q - P0, e2))) for q in lst]
        if back is not None and xy:
            (bx, by), L = back
            xy += [(x + bx * L, y + by * L) for (x, y) in xy]
        poly = PCLIP.hull(xy) if len(xy) >= 3 else []
        out[key] = PCLIP.ccw(poly) if len(poly) >= 3 and abs(PCLIP.area(poly)) > 1e-6 else None
    return out


def _main_cut_polys(part, P0, n, e1, e2, lat, t):
    """Polígonos convexos (en el plano de la cartela: e1, e2 desde P0) que ocupa el miembro principal dentro del espesor de la cartela [lat − t/2, lat + t/2]."""
    out = []
    for pr in part.prisms:
        u = _slab_sections([pr], P0, n, e1, e2, lat, t)["union"]
        if u is not None:
            out.append(u)
    return out


def _gusset_supports(nd, mdl, group_names, P0, n, e1, e2, lat, t, floors=()):
    """Sólidos contra los que se recorta y se suelda la cartela: [{name, union, lo, hi, cut}].  El miembro principal (cada prisma por separado) y las vigas
    del nudo que cruzan la losa de la cartela (envolvente de la viga, prolongada hacia el principal si está en el plano de la cartela).
    `cut` = polígono con el que se resta: la intersección de las secciones en las dos caras de la cartela (la placa apoya sin hueco en la cara con la que
    queda oblicua); si no existe, la envolvente de la losa."""
    sup = []
    main_part = next((q for q in mdl.parts if q.name == nd.main_name), None)
    groups = [(nd.main_name, [pr]) for pr in main_part.prisms] if main_part is not None else []
    for q in mdl.parts:
        if q.kind == "beam" and q.name not in group_names and q.name != nd.main_name:
            m = nd.member_named(q.name)
            back = None
            if m is not None:
                dv = member_dir(m)
                ax = (float(np.dot(dv, e1)), float(np.dot(dv, e2)))
                if abs(float(np.dot(dv, n))) < 0.2 and math.hypot(*ax) > 0.9:
                    back = ((-ax[0] / math.hypot(*ax), -ax[1] / math.hypot(*ax)), 40.0)
            groups.append((q.name, q.prisms, back))
    for (fname, fpt, fnrm) in floors:                              # semiespacios (cara superior de la placa base): la cartela apoya en ellos
        secs = {}
        for key, plane in (("lo", lat - t / 2.0), ("hi", lat + t / 2.0)):
            a, b = float(np.dot(fnrm, e1)), float(np.dot(fnrm, e2))
            c0 = float(np.dot(fnrm, P0 + n * plane - np.asarray(fpt, float)))
            if math.hypot(a, b) < 1e-6:
                secs[key] = None
                continue
            p0 = (-c0 * a / (a * a + b * b), -c0 * b / (a * a + b * b))
            sq = [(-400.0, -400.0), (400.0, -400.0), (400.0, 400.0), (-400.0, 400.0)]
            poly = PCLIP._clip_halfplane(sq, p0, (p0[0] - b, p0[1] + a), True)
            secs[key] = PCLIP.ccw(poly) if len(poly) >= 3 else None
        if secs["lo"] is None or secs["hi"] is None:
            continue
        inter = PCLIP.intersect_convex(secs["lo"], secs["hi"])
        secs["union"] = secs["real"] = secs["lo"]
        secs["cut"] = PCLIP.ccw(inter) if inter else secs["lo"]
        secs["name"] = fname
        sup.append(secs)
    for item in groups:
        name, prs = item[0], item[1]
        back = item[2] if len(item) > 2 else None
        sec = _slab_sections(prs, P0, n, e1, e2, lat, t, back)
        if sec["union"] is None:
            continue
        sec["real"] = _slab_sections(prs, P0, n, e1, e2, lat, t)["union"] if back is not None else sec["union"]       # sin la prolongación hacia atrás
        inter = PCLIP.intersect_convex(sec["lo"], sec["hi"]) if sec["lo"] and sec["hi"] else []
        sec["cut"] = PCLIP.ccw(inter) if inter else sec["union"]
        sec["name"] = name
        sup.append(sec)
    return sup


def _clip_to_poly(a, b, poly, tol=0.02, step=0.05):
    """Tramo del segmento a–b que queda dentro (o a menos de `tol`) del polígono `poly`; None si ninguno."""
    L = math.dist(a, b)
    n = max(int(math.ceil(L / step)), 1)
    ts = [i / n for i in range(n + 1)
          if PCLIP._point_in_poly((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n), poly)
          or _dist_poly((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n), poly) <= tol]
    if not ts or (ts[-1] - ts[0]) * L < 0.2:
        return None
    return ((a[0] + (b[0] - a[0]) * ts[0], a[1] + (b[1] - a[1]) * ts[0]), (a[0] + (b[0] - a[0]) * ts[-1], a[1] + (b[1] - a[1]) * ts[-1]))


def _edge_offset(poly, a, b, nrm):
    """Distancia (con signo, en el sentido `nrm`) de la recta a–b a la arista paralela de `poly` más cercana que se solapa con ella; None si no hay."""
    d = (b[0] - a[0], b[1] - a[1])
    L = math.hypot(*d)
    if L < 1e-9:
        return None
    d = (d[0] / L, d[1] / L)
    best = None
    for i in range(len(poly)):
        p_, q_ = poly[i], poly[(i + 1) % len(poly)]
        e = (q_[0] - p_[0], q_[1] - p_[1])
        Le = math.hypot(*e)
        if Le < 1e-9 or abs(e[0] * d[1] - e[1] * d[0]) / Le > 1e-4:
            continue
        if (e[1] * nrm[0] - e[0] * nrm[1]) / Le < 0.5:                    # la arista debe mirar hacia `nrm` (polígono CCW: afuera = a la derecha)
            continue
        ta, tb = sorted(((p_[0] - a[0]) * d[0] + (p_[1] - a[1]) * d[1], (q_[0] - a[0]) * d[0] + (q_[1] - a[1]) * d[1]))
        if tb < -1e-6 or ta > L + 1e-6:
            continue
        s_ = (p_[0] - a[0]) * nrm[0] + (p_[1] - a[1]) * nrm[1]
        if best is None or abs(s_) < abs(best):
            best = s_
    return best


def _contact_on_outline(contact, outlines, step=0.25, tol=2e-3):
    """Tramos de los segmentos de contacto [(a, b, etiqueta)] que quedan sobre el contorno final de la cartela (otro recorte pudo quitar parte de ellos)."""
    out = []
    for a, b, tag in contact:
        L = math.dist(a, b)
        n = max(int(math.ceil(L / step)), 1)
        run = None
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            mid = (a[0] + (b[0] - a[0]) * (t0 + t1) / 2, a[1] + (b[1] - a[1]) * (t0 + t1) / 2)
            on = any(_dist_poly(mid, o_) < tol for o_ in outlines)
            if on and run is None:
                run = t0
            if (not on or i == n - 1) and run is not None:
                te = t1 if on else t0
                pt_on = lambda tt: any(_dist_poly((a[0] + (b[0] - a[0]) * tt, a[1] + (b[1] - a[1]) * tt), o_) < tol for o_ in outlines)     # noqa: E731
                lo_, hi_ = run, min(run + 1.0 / n, te)               # bordes afinados por bisección (el paso de 0.25 in dejaba el cordón pasado del contorno)
                if not pt_on(run):
                    for _ in range(20):
                        mm = (lo_ + hi_) / 2.0
                        lo_, hi_ = (lo_, mm) if pt_on(mm) else (mm, hi_)
                    run = hi_
                lo_, hi_ = max(te - 1.0 / n, run), te
                if not pt_on(te):
                    for _ in range(20):
                        mm = (lo_ + hi_) / 2.0
                        lo_, hi_ = (mm, hi_) if pt_on(mm) else (lo_, mm)
                    te = lo_
                out.append(((a[0] + (b[0] - a[0]) * run, a[1] + (b[1] - a[1]) * run), (a[0] + (b[0] - a[0]) * te, a[1] + (b[1] - a[1]) * te), tag))
                run = None
    return out


def _dist_poly(p, poly):
    best = 1e9
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        ab = (b[0] - a[0], b[1] - a[1])
        L2 = ab[0] ** 2 + ab[1] ** 2
        t = 0.0 if L2 < 1e-18 else min(1.0, max(0.0, ((p[0] - a[0]) * ab[0] + (p[1] - a[1]) * ab[1]) / L2))
        best = min(best, math.hypot(p[0] - a[0] - t * ab[0], p[1] - a[1] - t * ab[1]))
    return best


def _merge_segments(segs):
    """Une segmentos 2D consecutivos y colineales: [(a, b)] -> [(a, b)] (los cordones salen de a un tramo por arista del principal)."""
    segs = [(tuple(a), tuple(b)) for a, b in segs if math.dist(a, b) > 1e-6]
    out = []
    for a, b in segs:
        for k, (c, d) in enumerate(out):
            if math.dist(b, c) < 1e-6 or math.dist(a, d) < 1e-6 or math.dist(a, c) < 1e-6 or math.dist(b, d) < 1e-6:
                u1 = (b[0] - a[0], b[1] - a[1])
                u2 = (d[0] - c[0], d[1] - c[1])
                if abs(u1[0] * u2[1] - u1[1] * u2[0]) < 1e-6 * max(math.hypot(*u1) * math.hypot(*u2), 1e-9):
                    pts = [a, b, c, d]
                    ref = u2
                    pts.sort(key=lambda q: q[0] * ref[0] + q[1] * ref[1])
                    out[k] = (pts[0], pts[-1])
                    break
        else:
            out.append((a, b))
    return out


def _weld_member_to_gusset(c, gi, mdl, g, lat, t, n, e1, e2, hull, pi=0):
    """Miembro soldado a la cartela: cordones por los bordes de la cartela sobre el alma del miembro (perfil abierto) o por las ranuras de las paredes (tubo)."""
    _, gl, _ov, hm = _gusset_outline(c)
    tip = gl + 4.0
    if c.op.gus_L > 0:
        tip = max(c.op.gus_L, gl + 1.0)
    shp = c.shape
    wsz = float(c.op.weld_size)
    name = f"Cartela {gi + 1}"
    P0 = g["P0"]
    if _is_open(shp):
        tpl = [(P0 + e1 * x + e2 * y) for (x, y) in hull]
        sy_ = [(float(np.dot(q - c.Q, c.dir)), float(np.dot(q - c.Q, c.sy))) for q in tpl]
        k = 0
        for i in range(len(hull)):
            a, b = i, (i + 1) % len(hull)
            (sa, _ya), (sb, _yb) = sy_[a], sy_[b]
            lo, hi = min(sa, sb), max(sa, sb)
            if hi < gl - 1e-6 or lo > tip + 1e-6:
                continue
            if (_ya + _yb) / 2.0 < _open_plate(c, t)[3] - 0.3 or (_ya + _yb) / 2.0 > _open_plate(c, t)[4] + 0.3:          # solo los bordes de la cartela que quedan sobre el miembro (no los de contacto con el soporte)
                continue
            if abs(sb - sa) < 1e-6:
                if abs(sa - tip) > 0.05 or abs(sa - gl) < 1e-6:      # solo el borde de la punta
                    continue
                ta, tb = 0.0, 1.0
            else:
                ta, tb = (max(gl, lo) - sa) / (sb - sa), (min(tip, hi) - sa) / (sb - sa)
                ta, tb = max(0.0, min(1.0, ta)), max(0.0, min(1.0, tb))
                if ta > tb:
                    ta, tb = tb, ta
            _yo0, _yo1 = _open_plate(c, t)[3], _open_plate(c, t)[4]
            if abs(_yb - _ya) > 1e-9:                                # solo el tramo que cae sobre la pared del miembro (ángulo / canal: la cartela puede ser más ancha)
                tl, th = sorted(((_yo0 - _ya) / (_yb - _ya), (_yo1 - _ya) / (_yb - _ya)))
                ta, tb = max(ta, tl), min(tb, th)
                if ta >= tb:
                    continue
            pa, pb = hull[a], hull[b]
            qa = (pa[0] + (pb[0] - pa[0]) * ta, pa[1] + (pb[1] - pa[1]) * ta)
            qb = (pa[0] + (pb[0] - pa[0]) * tb, pa[1] + (pb[1] - pa[1]) * tb)
            if math.dist(qa, qb) < 0.3:
                continue
            ed = np.array([pb[0] - pa[0], pb[1] - pa[1]])
            nrm2 = np.array([ed[1], -ed[0]]) / max(float(np.linalg.norm(ed)), 1e-12)           # hacia afuera de la cartela (contorno CCW)
            nA = unit(e1 * nrm2[0] + e2 * nrm2[1])
            k += 1
            mdl.welds.append(Weld(f"{name}-M{c.m.name}{'' if pi == 0 else chr(96 + pi)}{k}", name, c.partname, tuple(map(float, P0 + e1 * qa[0] + e2 * qa[1] + n * (lat - (1.0 if lat >= 0 else -1.0) * t / 2.0))),
                                  tuple(map(float, P0 + e1 * qb[0] + e2 * qb[1] + n * (lat - (1.0 if lat >= 0 else -1.0) * t / 2.0))), tuple(map(float, nA)), tuple(map(float, n * (1.0 if lat >= 0 else -1.0))), wsz, 70.0, f"G{gi + 1}{c.m.name}"))
    elif shp.kind == HSS_RECT:
        u0 = float(np.dot(P0 + n * lat - c.Q, c.sx))
        for sy_sign in (1.0, -1.0):
            for sg in (1.0, -1.0):                                   # las dos caras de la cartela en la ranura de cada pared
                pa = c.Q + c.dir * gl + c.sx * (u0 + sg * t / 2.0) + c.sy * (sy_sign * shp.d / 2.0)
                pb = c.Q + c.dir * tip + c.sx * (u0 + sg * t / 2.0) + c.sy * (sy_sign * shp.d / 2.0)
                mdl.welds.append(Weld(f"{name}-M{c.m.name}{'a' if sy_sign > 0 else 'b'}{'1' if sg > 0 else '2'}", name, c.partname, tuple(map(float, pa)), tuple(map(float, pb)),
                                      tuple(map(float, c.sx * sg)), tuple(map(float, c.sy * sy_sign)), wsz, 70.0, f"G{gi + 1}{c.m.name}"))
        tp_ = next((q for q in mdl.parts if q.name == c.partname), None)
        if tp_ is not None:
            _slot_tube(tp_, c, u0, t + 0.12, tip)
    else:
        mdl.notes.append(f"{c.m.name}: la soldadura de la cartela a un miembro de esa sección no se dibuja.")


def _clean_poly(poly, tol=0.03):
    """Contorno simple: sin vértices repetidos, colineales ni picos de ancho casi nulo (esquirlas de la resta de polígonos)."""
    pts = [(float(a), float(b)) for a, b in poly]
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        out = []
        for q in pts:
            if not out or math.dist(q, out[-1]) > 0.05:
                out.append(q)
        if len(out) > 1 and math.dist(out[0], out[-1]) <= 0.05:
            out.pop()
        pts = out
        n = len(pts)
        for i in range(n):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
            ar = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0
            v1, v2 = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
            l1, l2 = math.hypot(*v1), math.hypot(*v2)
            ang = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / max(l1 * l2, 1e-12)))))
            if ar < tol or (ang < 25.0 and max(l1, l2) < 6.0) or (ang < 70.0 and max(l1, l2) < 1.2):                         # colineal, o pico agudo (esquirla)
                del pts[i]
                changed = True
                break
    return pts


def _segs_cross(p, q, r, s_):
    d = (q[0] - p[0]) * (s_[1] - r[1]) - (q[1] - p[1]) * (s_[0] - r[0])
    if abs(d) < 1e-12:
        return False
    t = ((r[0] - p[0]) * (s_[1] - r[1]) - (r[1] - p[1]) * (s_[0] - r[0])) / d
    u = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
    return 1e-6 < t < 1 - 1e-6 and 1e-6 < u < 1 - 1e-6


def _is_simple(poly):
    n = len(poly)
    return all(not _segs_cross(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n]) for i in range(n) for j in range(i + 2, n) if not (i == 0 and j == n - 1))


def _open_plate(c, t):
    """Perfil abierto contra la cartela: (lateral del centro de la cartela respecto del eje del miembro, espesor de la pared que se aprieta con los pernos,
    centro y extremos de esa pared a lo largo de sy).  I: la cartela junto al alma.  Ángulo / canal: la cartela contra la cara exterior del ala del ángulo /
    del alma del canal (el otro ala o las alas del canal quedan del lado contrario)."""
    shp = c.shape
    from ..shapes import ANGLE, CHANNEL
    if shp.kind in (ANGLE, CHANNEL):
        rects = list(shp.rects())
        web = max(rects, key=lambda r: (r[3] - r[1]) if (r[2] - r[0]) <= (r[3] - r[1]) else 0.0)
        others = [r for r in rects if r is not web]
        x0, x1, y0, y1 = web[0], web[2], web[1], web[3]
        if all(r[0] >= x0 - 1e-6 for r in others):
            xp = x0 - t / 2.0                                     # el resto del perfil sale hacia +x: la cartela va por el lado −x
        else:
            xp = x1 + t / 2.0
        return xp, x1 - x0, (y0 + y1) / 2.0, y0, y1
    return _halfw(shp) + t / 2.0, shp.tw, 0.0, -shp.d / 2.0, shp.d / 2.0


def _anchor_clash_notes(mdl, bpd, Ob, Fb, tpb):
    """Aviso cuando una cartela (o placa) que apoya en la placa base cae sobre la tuerca / arandela de un ancla: no hay espacio para apretarla."""
    from ..geometry import bolt_positions
    try:
        db = float(VAL.bolt_db(bpd.bolts.size))
    except Exception:                                                         # noqa: BLE001
        db = 0.75
    r = 1.0 * db + 0.25                    # radio de la arandela (≈ 2·d) más holgura de llave
    hz = 1.2 * db + 0.5                    # alto de tuerca y arandela sobre la placa
    ring = [(math.cos(a), math.sin(a)) for a in np.linspace(0.0, 2.0 * math.pi, 16, endpoint=False)]
    for q in mdl.parts:
        if q.kind not in ("gusset", "plate", "stiffener"):
            continue
        hits = []
        for k, (x, y) in enumerate(bolt_positions(bpd)):
            P = [Ob + Fb @ np.array([x + rr * cx, y + rr * cy, tpb + z]) for rr in (0.0, r * 0.5, r) for (cx, cy) in ring for z in (0.1, hz * 0.5, hz)]
            if bool(np.any(part_mask(q, np.asarray(P, float)))):
                hits.append(k + 1)
        if hits:
            mdl.notes.append(f"{q.name} cae sobre la tuerca {'de las anclas' if len(hits) > 1 else 'del ancla'} {', '.join(map(str, hits))} de la placa base: no queda espacio "
                             f"para apretarla. Mueva la cartela (altura de la diagonal), las anclas o use otro arreglo de anclas.")


def _split_pinched(poly, tol=1e-6):
    """Separa un contorno que pasa dos veces por el mismo vértice (dos trozos unidos por un punto, p. ej. un resto dentro del hueco entre las alas del
    soporte) en contornos independientes; se descartan los de área casi nula."""
    P = [tuple(map(float, q)) for q in poly]
    for i in range(len(P)):
        for j in range(i + 1, len(P)):
            if abs(P[i][0] - P[j][0]) < tol and abs(P[i][1] - P[j][1]) < tol:
                a, b = P[i:j], P[j:] + P[:i]
                return [q for q in _split_pinched(a, tol) + _split_pinched(b, tol)]
    return [PCLIP.ccw(P)] if len(P) >= 3 and abs(PCLIP.area(P)) > 1e-3 else []


def _build_gussets(ctxs, nd, mdl, floors=()):
    for gi, g in enumerate(_gusset_members(ctxs, nd, mdl)):
        n = g["n"]
        ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = unit(np.cross(ref, n))
        e2 = np.cross(n, e1)                               # e1×e2 = n
        t = max(max(c.t for c in g["items"]), 0.375)
        # desplazamiento lateral comun: junto al alma de los miembros abiertos; centrada si todos son huecos
        lats = [(1.0 if float(np.dot(c.sx, n)) >= 0 else -1.0) * _open_plate(c, t)[0] for c in g["items"] if _is_open(c.shape)]
        lat = max(lats, key=abs) if lats else 0.0
        for c in g["items"]:
            if _is_open(c.shape) and c.shape.kind != W_SHAPE and lat * (1.0 if float(np.dot(c.sx, n)) >= 0 else -1.0) * _open_plate(c, t)[0] < 0:
                mdl.notes.append(f"{c.m.name}: su ángulo / canal queda con la cartela del lado contrario del alma; gire el miembro 180° (giro del miembro) para que la cartela quede contra su cara exterior.")
        _A, msx, _msy = main_frame(nd)
        mshape = g["items"][0].mshape
        if _is_open(mshape) and abs(float(np.dot(n, msx))) > 0.99:       # el plano de la cartela coincide con el del alma del principal: se coloca a un lado
            lat = math.copysign(max(abs(lat), mshape.tw / 2.0 + t / 2.0), lat if lat != 0 else 1.0)
        pts2 = []
        for c in g["items"]:
            outline, *_ = _gusset_outline(c)
            for k_, p in enumerate(outline):
                p = np.asarray(p, float)
                if k_ < 2:                                         # esquina de la base bajo la placa base: se sube por el borde (paralelo al miembro) hasta la placa
                    for (_fn, fpt, fnrm) in floors:
                        fnrm = np.asarray(fnrm, float)
                        hq, dn = float(np.dot(p - np.asarray(fpt, float), fnrm)), float(np.dot(c.dir, fnrm))
                        if hq < 0.0 and dn > 1e-3 and abs(float(np.dot(fnrm, n))) < 0.2:
                            p = p - c.dir * (float(np.dot(p - c.Q, c.dir)) + EMBED)     # llega a la placa antes que a la cara: esquina de siempre (cartela de esquina)
                q = p - g["P0"]
                pts2.append((float(np.dot(q, e1)), float(np.dot(q, e2))))
        for (_fn, fpt, fnrm) in floors:                      # la cartela baja hasta la placa base: sus esquinas de la base se prolongan hasta su cara superior (cartela de esquina)
            fnrm = np.asarray(fnrm, float)
            for c in g["items"]:
                h = float(np.dot(c.Q - np.asarray(fpt, float), fnrm))
                low = min(float(np.dot(np.asarray(q_) - np.asarray(fpt, float), fnrm)) for q_ in _gusset_outline(c)[0])
                if -0.01 < h < 40.0 and low < 2.0 and abs(float(np.dot(fnrm, n))) < 0.2:       # solo si la cartela llega a la placa
                    hor = c.dir - fnrm * float(np.dot(c.dir, fnrm))
                    if float(np.linalg.norm(hor)) < 1e-6:
                        continue
                    hor = unit(hor)
                    for d_in in (0.1,):                        # bajo el apoyo del miembro, apenas dentro del soporte y de la placa (para que se suelde a los dos; sin
                        q = c.Q - fnrm * (h + 0.05) - hor * d_in - g["P0"]       # entrar más: un perfil I tiene hueco entre alas)
                        pts2.append((float(np.dot(q, e1)), float(np.dot(q, e2))))
                    # si el borde inferior (paralelo al miembro) llega a la cara del soporte cerca de la placa, la cartela baja hasta ella por la cara (sin
                    # dejar una ranura entre la cartela y la placa)
                    ol = _gusset_outline(c)[0]
                    hgt = lambda q_: float(np.dot(np.asarray(q_) - np.asarray(fpt, float), fnrm))
                    bl = min(ol[:2], key=hgt)
                    pfl = np.asarray(bl) + c.dir * EMBED                         # donde el borde inferior toca la cara
                    if hgt(pfl) < 4.0:
                        for d_in in (0.1,):
                            q = pfl - fnrm * (hgt(pfl) + 0.05) - hor * d_in - g["P0"]
                            pts2.append((float(np.dot(q, e1)), float(np.dot(q, e2))))
                        if hgt(pfl) > 0.0:                         # tramo apoyado sobre la placa (se suelda a ella), al menos 2 in desde la cara
                            q = pfl - fnrm * (hgt(pfl) + 0.05) + hor * max(hgt(pfl), 2.0) - g["P0"]
                            pts2.append((float(np.dot(q, e1)), float(np.dot(q, e2))))
        hull = _hull(pts2)
        for c in g["items"]:                                   # la cartela no entra en el apoyo más que EMBED detrás de su cara (en un perfil I no se cuela en el hueco entre alas)
            same = all(c2.sn is not None and float(np.dot(c2.sn, c.sn)) > 0.999 for c2 in g["items"])     # todos llegan a la misma cara
            if same and len(hull) >= 3 and c.sn is not None and abs(float(np.dot(unit(c.sx), c.sn))) < 0.02 and c.saddle is None:
                n2 = np.array([float(np.dot(c.sn, e1)), float(np.dot(c.sn, e2))])
                if float(np.linalg.norm(n2)) > 0.5:
                    n2 = n2 / float(np.linalg.norm(n2))
                    fq = c.Q + c.dir * float(c.face_s(0.0, 0.0)) - g["P0"]
                    a2 = np.array([float(np.dot(fq, e1)), float(np.dot(fq, e2))]) - n2 * EMBED
                    clipped = PCLIP._clip_halfplane([tuple(q) for q in hull], tuple(a2), (a2[0] + n2[1], a2[1] - n2[0]), True)
                    if len(clipped) >= 3 and abs(PCLIP.area(clipped)) > 1e-3:
                        hull = [tuple(map(float, q)) for q in PCLIP.ccw(clipped)]
        if len(hull) < 3:
            continue
        o = g["P0"] + n * (lat - t / 2.0)
        # la cartela no puede ocupar el espacio del miembro principal ni el de las vigas que cruzan su plano: se les resta su sección (en el espesor de la
        # cartela) y el borde de contacto se suelda al sólido
        pieces, contact = [(hull, [])], []
        sups = _gusset_supports(nd, mdl, {c.partname for c in g["items"]}, g["P0"], n, e1, e2, lat, t, floors)
        for (_fn, fpt, fnrm) in floors:                      # el extremo del soporte que apoya en la placa base: su recorte se prolonga 1 in bajo la placa (no queda un
            fnrm = np.asarray(fnrm, float)                     # borde común, degenerado, entre el recorte de la placa y el del soporte)
            if abs(float(np.dot(fnrm, n))) > 0.2:
                continue
            f2 = np.array([float(np.dot(fnrm, e1)), float(np.dot(fnrm, e2))])
            f2 = f2 / max(float(np.linalg.norm(f2)), 1e-12)
            fp = np.asarray(fpt, float) - g["P0"]
            h0 = float(np.dot(np.array([float(np.dot(fp, e1)), float(np.dot(fp, e2))]), f2))
            for sp in sups:
                if sp["name"] == _fn or not sp.get("cut"):
                    continue
                cutp = [tuple(map(float, q)) for q in sp["cut"]]
                low = [q for q in cutp if abs(float(np.dot(q, f2)) - h0) < 1e-3]
                if len(low) >= 2:
                    sp["cut"] = PCLIP.ccw(_hull(cutp + [(q[0] - f2[0], q[1] - f2[1]) for q in low]))
        for si, sp in enumerate(sups):
            nxt = []
            for (outer, holes) in pieces:
                try:
                    res = PCLIP.subtract(outer, sp["cut"])
                except Exception as _ex:                             # polígonos degenerados: se deja la pieza como está
                    res = [(outer, holes, [])]
                for (o2, h2, ct) in res:
                    nxt.append((o2, list(holes) + list(h2)))
                    contact += [(a_, b_, si) for (a_, b_) in ct]
            pieces = nxt
        clean = []
        for (outer, holes) in pieces:                           # contornos simples: sin esquirlas, picos ni vértices repetidos o colineales
            oc = _clean_poly(outer)
            if len(oc) < 3 or abs(PCLIP.area(oc)) < 0.5 or not _is_simple(oc):
                continue
            hc = [h_ for h_ in (_clean_poly(h) for h in holes) if len(h_) >= 3 and abs(PCLIP.area(h_)) >= 0.05 and _is_simple(h_)]
            clean.append((PCLIP.ccw(oc), hc))
        if clean:
            pieces = clean
        pieces = [(lp, hs) for (o_, hs) in pieces for lp in _split_pinched(o_)]      # contornos que se tocan en un vértice: trozos separados
        # trozos sueltos que quedan del otro lado del soporte (la base de la cartela atraviesa el ala): no son cartela; se conservan solo los que alcanzan la punta
        tips = []
        for c in g["items"]:
            outline, *_ = _gusset_outline(c)
            tp = (np.asarray(outline[-1]) + np.asarray(outline[-2])) / 2.0 - c.dir * 0.5 - g["P0"]
            tips.append((float(np.dot(tp, e1)), float(np.dot(tp, e2))))
        kept = [pc for pc in pieces if any(PCLIP._point_in_poly(tp, pc[0]) for tp in tips)]
        if kept:
            pieces = kept
        contact = _contact_on_outline(contact, [o_ for o_, _h in pieces])        # solo los tramos que siguen siendo borde de la cartela
        if not pieces:
            mdl.notes.append(f"Cartela {gi + 1}: queda toda dentro del miembro principal; revise su posición.")
            continue
        # cordones: por cada sólido, los tramos de contacto unidos; en cada cara de la cartela el cordón va sobre la arista de la sección de esa cara (si la
        # cartela llega oblicua a la cara del soporte, la placa se corta en bisel contra el plano de esa cara)
        welds_g, bevels = [], []
        for si, sp in enumerate(sups):
            cen = np.mean(np.asarray(sp["cut"], float), axis=0)
            for (a2, b2) in _merge_segments([(a_, b_) for (a_, b_, s_) in contact if s_ == si]):
                if sp["real"] is not sp["union"]:                     # solo donde el sólido existe de verdad (no en su prolongación hacia el soporte)
                    cl = _clip_to_poly(a2, b2, sp["real"])
                    if cl is None:
                        continue
                    a2, b2 = cl
                ed = np.asarray(b2, float) - np.asarray(a2, float)
                Le = float(np.linalg.norm(ed))
                if Le < 0.8 and any(math.dist(x_[0], x_[1]) >= 0.8 for x_ in [(a_, b_) for (a_, b_, s_) in contact if s_ == si]):
                    continue                                     # esquirlas de la base de la cartela contra el interior del ala: no se sueldan
                if Le < 0.2:
                    continue
                nrm2 = np.array([ed[1], -ed[0]]) / Le
                if float(np.dot(nrm2, (np.asarray(a2, float) + np.asarray(b2, float)) / 2.0 - cen)) < 0:
                    nrm2 = -nrm2                                     # hacia afuera del sólido = hacia la cartela
                offs = {}
                for sg, key in ((1.0, "hi"), (-1.0, "lo")):
                    off = _edge_offset(sp[key], a2, b2, nrm2) if sp.get(key) else None
                    offs[sg] = off if (off is not None and abs(off) < t * 4.0) else 0.0
                N3 = None
                if abs(offs[1.0] - offs[-1.0]) > 2e-3:               # cara oblicua: plano que contiene las dos aristas
                    qa = [g["P0"] + e1 * (a2[0] + nrm2[0] * offs[sg]) + e2 * (a2[1] + nrm2[1] * offs[sg]) + n * (lat + sg * t / 2.0) for sg in (1.0, -1.0)]
                    d3 = unit(e1 * ed[0] + e2 * ed[1])
                    N3 = np.cross(d3, qa[0] - qa[1])
                    if float(np.linalg.norm(N3)) > 1e-9:
                        N3 = unit(N3)
                        if float(np.dot(N3, e1 * nrm2[0] + e2 * nrm2[1])) < 0:
                            N3 = -N3
                        bevels.append(((a2, b2), qa[1], N3))
                    else:
                        N3 = None
                for sg in (1.0, -1.0):
                    A2 = (a2[0] + nrm2[0] * offs[sg], a2[1] + nrm2[1] * offs[sg])
                    B2 = (b2[0] + nrm2[0] * offs[sg], b2[1] + nrm2[1] * offs[sg])
                    welds_g.append((si, sg, A2, B2, N3 if N3 is not None else unit(e1 * nrm2[0] + e2 * nrm2[1])))
        prisms = []
        if len(pieces) > 1:
            mdl.notes.append(f"Cartela {gi + 1}: queda en {len(pieces)} trozos separados por el miembro principal.")
        for (outer, holes) in pieces:
            pr = Prism(poly=[tuple(map(float, q)) for q in outer], o=tuple(map(float, o)), U=tuple(map(float, e1)), V=tuple(map(float, e2)), w0=0.0, w1=t)
            pr.holes_extra = [list(map(tuple, hh)) for hh in holes]
            for ((a2, b2), pt, N3) in bevels:                        # bisel de las piezas que apoyan en esa arista (y quedan del lado exterior del plano)
                mid = ((a2[0] + b2[0]) / 2.0, (a2[1] + b2[1]) / 2.0)
                if _dist_poly(mid, outer) > 2e-3:
                    continue
                if all(float(np.dot(g["P0"] + e1 * q[0] + e2 * q[1] + n * (lat + w * t / 2.0) - pt, N3)) > -(t * 4.0) for q in outer for w in (1.0, -1.0)):
                    pr.cut_planes = list(pr.cut_planes) + [(tuple(map(float, pt)), tuple(map(float, -N3)))]
            prisms.append(pr)
        Fy, Fu = _steel(g["items"][0].op.plate_steel, True)
        names = "+".join(c.m.name for c in g["items"])
        mdl.parts.append(Part(f"Cartela {gi + 1}", "gusset", f"Cartela PL {t:g} ({names})", Fy, Fu, prisms, t=t))
        wsz = float(g["items"][0].op.weld_size)
        for k, (si, sg, A2, B2, nB) in enumerate(welds_g):
            P0_ = g["P0"] + e1 * A2[0] + e2 * A2[1] + n * (lat + sg * t / 2.0)
            P1_ = g["P0"] + e1 * B2[0] + e2 * B2[1] + n * (lat + sg * t / 2.0)
            mdl.welds.append(Weld(f"Cartela {gi + 1}-W{k // 2 + 1}{'a' if sg > 0 else 'b'}" + ("" if sups[si]["name"] == nd.main_name else f"-{sups[si]['name']}"),
                                  f"Cartela {gi + 1}", sups[si]["name"], tuple(map(float, P0_)), tuple(map(float, P1_)), tuple(map(float, n * sg)),
                                  tuple(map(float, nB)), wsz, 70.0, f"G{gi + 1}" + ("" if sups[si]["name"] == nd.main_name else f"-{sups[si]['name']}")))
        for c in g["items"]:
            if c.op.kind != OP_GUSSET:
                for pi_, (outer_, _h) in enumerate(pieces):         # los cordones siguen el contorno real de cada trozo (ya recortado contra el soporte)
                    _weld_member_to_gusset(c, gi, mdl, g, lat, t, n, e1, e2, PCLIP.ccw(outer_), pi_)
                continue
            m, shp = c.m, c.shape
            _, gl, ov, hm = _gusset_outline(c)
            rows = max(1, int(c.op.n_bolts))
            s = max(c.op.bolt_s, VAL.min_spacing(c.op.bolt_size))
            gauge = min(max(min(hm * 0.5, 6.0), 2.5), max(float(shp.d) - 2.5, 2.0))        # los pernos dentro del peralte del miembro
            slotted = False
            sgn_c = 1.0 if float(np.dot(c.sx, n)) >= 0 else -1.0                 # el eje lateral del miembro puede mirar al revés que la normal de la cartela
            yc_ = 0.0
            if _is_open(shp):
                _xp, tw_web, yc_, _y0, _y1 = _open_plate(c, t)
                s_g = 1.0 if lat >= 0 else -1.0
                grip = [(f"Cartela {gi + 1}", 0.0, t), (c.partname, t, t + tw_web)]
                p0, nut = sgn_c * (lat + s_g * t / 2.0), t + tw_web
            else:
                p0, nut = shp.bf / 2.0, shp.bf
                u0 = float(np.dot(g["P0"] + n * lat - c.Q, c.sx))
                tp_ = next((q for q in mdl.parts if q.name == c.partname), None)
                tipg = _gusset_outline(c)[1] + (ov if c.op.kind == OP_GUSSET else 0.0)
                if c.op.gus_L > 0:
                    tipg = c.op.gus_L
                if tp_ is not None and shp.kind == HSS_RECT and _slot_tube(tp_, c, u0, t + 0.12, tipg):
                    slotted = True
                    grip = [(c.partname, 0.0, shp.tw), (f"Cartela {gi + 1}", shp.bf / 2.0 - u0 - t / 2.0, shp.bf / 2.0 - u0 + t / 2.0), (c.partname, shp.bf - shp.tw, shp.bf)]
                else:
                    grip = [(c.partname, 0.0, shp.bf)]
            for i in range(rows):
                for k, sg in enumerate((1, -1)):
                    mdl.bolts.append(_bolt(f"{m.name}-B{i + 1}{k + 1}", c.at(gl + 1.5 + i * s, p0, yc_ + sg * gauge / 2.0), -c.sx * ((sgn_c * (1.0 if lat >= 0 else -1.0)) if _is_open(shp) else 1.0), c.db, 0.0, nut, grip, c.op.bolt_grade))


# ================================================================================================== modelo completo
def exit_dist(ext, o2, d2):
    """Distancia desde el punto de llegada hasta la cara del principal que toca el miembro, o None si no lo toca.  Un miembro que sigue el eje del
    principal (paralelo y sobre el) arranca en el propio punto de llegada: distancia 0."""
    if math.hypot(d2[0], d2[1]) > 1e-6:
        return ray_exit(ext, o2, d2)
    return 0.0 if math.hypot(o2[0], o2[1]) < 1e-6 else None


def attach_info(nd, m) -> dict:
    """Como llega un miembro al principal: punto de contacto Q, distancia s_ex desde el eje, cara ('ala' | 'alma' | 'cara') y direccion."""
    mshape = shape_of(nd.main_shape)
    A, msx, msy = main_frame(nd)
    dirv = member_dir(m)
    P0, o2 = attach_point(nd, m, (A, msx, msy))
    d2 = (float(np.dot(dirv, msx)), float(np.dot(dirv, msy)))
    s_ex = exit_dist(outer_extent(mshape), o2, d2)
    face = "cara"
    if s_ex is not None and mshape.kind == W_SHAPE:
        y = o2[1] + s_ex * d2[1]
        face = "ala" if abs(y) >= mshape.d / 2.0 - 1e-6 else "alma"
    return {"Q": P0 + dirv * (s_ex or 0.0), "s": s_ex, "face": face, "dir": dirv, "P0": P0, "main": mshape, "touches": s_ex is not None}


def _angles(v):
    """(azimut, elevacion) en grados de un vector."""
    v = unit(v)
    return (math.degrees(math.atan2(v[1], v[0])) % 360.0 if math.hypot(v[0], v[1]) > 1e-9 else 0.0), math.degrees(math.asin(max(-1.0, min(1.0, v[2]))))


def set_main(nd, name) -> list:
    """Designa como principal al miembro `name` (como el miembro de apoyo de IDEA StatiCa): el nudo se mueve al punto donde ese miembro llegaba al
    principal anterior, el miembro toma el lugar del principal (seccion, acero, eje y giro) y el principal anterior pasa a ser miembro conectado
    (dos miembros si pasaba por el nudo) con la misma geometria global.  El miembro designado pasa por el nudo y termina en el: queda del lado de
    donde venia.  Sus operaciones y sus cargas dejan de tener sentido (eran su conexion al principal anterior) y se descartan; las de los demas
    miembros se conservan.  Devuelve los avisos para el usuario."""
    m = nd.member_named(name)
    if m is None:
        return []
    notes = []
    old = copy.copy(nd)
    A, msx, msy = main_frame(nd)
    info = attach_info(nd, m)
    O_old = np.zeros(3)
    Pnew = info["P0"]
    s_ex = info["s"] or 0.0
    if not info["touches"]:
        notes.append(f"El eje de «{name}» no tocaba al principal anterior: el nudo se coloca en el punto de su posición ({m.pos:g}).")
    lneg, lpos = old.lengths()
    # ---- el principal anterior se vuelve miembro (o dos, si pasaba por el nudo)
    t_att = float(np.dot(info["P0"] - O_old, A))                      # altura del punto de llegada sobre el eje del principal anterior
    olds = []
    for sgn, ln in ((1.0, lpos), (-1.0, lneg)):
        if ln - sgn * t_att > 1e-6:                                    # queda cuerpo del principal anterior de ese lado del punto de llegada
            olds.append((sgn, ln))
    others = [x for x in nd.members if x is not m]
    new_members = []
    # ---- el miembro designado toma el lugar del principal
    nd.main_name, nd.main_shape, nd.main_steel = m.name, m.shape, m.steel
    nd.main_az, nd.main_el, nd.main_roll = m.az, m.el, m.roll
    nd.main_end = END_LABELS[2]
    nd.main_len_neg, nd.main_len_pos = 0.0, max(s_ex + gap_eff(m) + old.member_len(m), 1.0)
    A2, msx2, msy2 = main_frame(nd)
    frm2 = (A2, msx2, msy2)

    def rel(P):
        D = np.asarray(P, float) - Pnew
        return float(np.dot(D, A2)), float(np.dot(D, msy2)), float(np.dot(D, msx2))

    mshape2 = shape_of(nd.main_shape)
    ext2 = outer_extent(mshape2)
    new_sides = []
    for k, (sgn, ln) in enumerate(olds):
        t0 = float(np.dot(Pnew - O_old, A))                   # altura del punto de llegada sobre el eje del principal anterior
        P0 = O_old + A * t0
        dirv = sgn * A
        pos, off, off2 = rel(P0)
        d2 = (float(np.dot(dirv, msx2)), float(np.dot(dirv, msy2)))
        s2 = exit_dist(ext2, (off2, off), d2)
        if s2 is None:
            notes.append(f"El principal anterior ({old.main_name}) no toca al nuevo principal: no se conserva su lado {'+' if sgn > 0 else '−'}.")
            continue
        Lfree = ln - sgn * t0 - s2
        if Lfree < 1.0:
            continue
        az, el = _angles(dirv)
        new_members.append(Member(name="", shape=old.main_shape, steel=old.main_steel, az=az, el=el, pos=pos, off=off, off2=off2, L=Lfree, roll=old.main_roll, gap=-0.5))      # sin separación: toca al nuevo principal
        new_sides.append(sgn)
    for mm, sgn in zip(new_members, new_sides):               # un solo tramo conserva el nombre; dos llevan + y −
        mm.name = old.main_name if len(new_members) == 1 else f"{old.main_name}{'+' if sgn > 0 else '−'}"
    # ---- los demas miembros conservan su geometria global (nuevo origen y ejes)
    moved = []
    for x in others:
        io = attach_info(old, x)
        x.pos, x.off, x.off2 = rel(io["P0"])
        d2 = (float(np.dot(io["dir"], msx2)), float(np.dot(io["dir"], msy2)))
        s_new = exit_dist(ext2, (x.off2, x.off), d2)
        gap = (io["s"] or 0.0) + x.gap - (s_new or 0.0)                    # el extremo del miembro queda donde estaba
        if s_new is None:
            notes.append(f"«{x.name}» no toca al nuevo principal (su eje no cruza la sección); revise su posición.")
        if gap > 1e-6 and abs(gap - x.gap) > 1e-6:
            moved.append(x.name)
        x.gap = gap
    if moved:
        notes.append("Quedan separados del nuevo principal (retranqueo) para no cambiar su posición: " + ", ".join(moved)
                     + ". Acérquelos o cambie sus operaciones.")
    nd.members = new_members + others
    # ---- la placa base sigue al extremo libre donde estaba: la del miembro designado queda en su extremo (lado +); la del principal anterior pasa al tramo
    #      del lado donde estaba
    bop = nd.base_op()
    if bop is not None and bop.member == old.main_name:
        want = -1.0 if bop.end < 0 else 1.0                              # lado del eje del principal anterior
        tgt = next((x for x in new_members if float(np.dot(member_dir(x), A)) * want > 0.5), None)
        if tgt is None:
            nd.operations = [o for o in nd.operations if o is not bop]
            notes.append("Se descartó la placa base: el tramo del principal anterior donde estaba ya no existe.")
        else:
            bop.member, bop.end = tgt.name, -1
            notes.append(f"La placa base pasa a «{tgt.name}» (el mismo extremo libre).")
    elif bop is not None and bop.member == m.name:
        bop.end = 1
        notes.append("La placa base queda en el extremo libre del nuevo principal (lado +).")
    # ---- operaciones y cargas
    for nmx in (m.name,):
        dropped_ops = [o for o in nd.operations if o.member == nmx and o.kind != OP_BASE]
        dropped_loads = [x for x in nd.loads if x.member == nmx]
        nd.operations = [o for o in nd.operations if o.member != nmx or o.kind == OP_BASE]
        nd.loads = [x for x in nd.loads if x.member != nmx]
    if dropped_ops or dropped_loads:
        notes.append(f"Se descartaron {len(dropped_ops)} operación(es) y {len(dropped_loads)} carga(s) de «{m.name}»: eran su conexión al principal anterior; "
                     f"defínalas de nuevo en los miembros que ahora llegan a él.")
    if new_members:
        notes.append("El principal anterior pasa a ser miembro conectado: " + ", ".join(x.name for x in new_members) + " (sin operaciones ni cargas todavía).")
    return notes


def workplane_frame(o):
    """Cara (FaceFrame) del plano de trabajo de la operación: pasa por (x, y, z) y su normal tiene azimut `wp_az` y elevación `wp_el`."""
    from .ops import FaceFrame
    az, el = math.radians(o.wp_az), math.radians(o.wp_el)
    n = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = unit(np.cross(ref, n))
    L = max(float(o.wp_size), 1.0)
    return FaceFrame(np.array([o.wp_x, o.wp_y, o.wp_z], float) - e1 * L / 2.0, e1, n, L, L / 2.0, 0.0)


def resolve_aligns(nd, prj=None, iters=6):
    """Operaciones «Alinear cara»: mueve cada miembro conectado hasta que la cara elegida quede en el plano de la cara de referencia (o de un plano de trabajo),
    a la distancia `al_offset`.  Devuelve una copia del nudo con `pos`, `off`, `off2` y `gap` de esos miembros ajustados (y `_resolved` = True)."""
    import copy
    from .specs import OP_ALIGN
    aligns = [(i, o) for i, o in enumerate(nd.operations) if o.kind == OP_ALIGN]
    if not aligns or getattr(nd, "_resolved", False):
        return nd, []
    nd2 = copy.deepcopy(nd)
    work = copy.deepcopy(nd)
    work.operations = [o for o in work.operations if o.kind != OP_ALIGN]
    work._resolved = True
    notes = []
    A, msx, msy = main_frame(nd2)
    for i, o in aligns:
        mem = nd2.member_named(o.member)
        if mem is None or o.member == nd2.main_name:
            notes.append(f"Operación {i + 1} «Alinear cara»: elija un miembro conectado (el principal no se mueve).")
            continue
        wm = work.member_named(o.member)
        for _ in range(iters):
            mdl = build_nodo(work, prj=prj)
            reg = mdl.elems
            e, r = reg.get(o.member), reg.get(o.parent)
            if e is None or r is None or o.face not in e["faces"] or not (o.ref_face in r["faces"] or "Plano" in r["faces"]):
                notes.append(f"Operación {i + 1} «Alinear cara»: elija la cara del miembro y la referencia.")
                break
            ff = e["faces"][o.face]
            fr = r["faces"].get(o.ref_face) or r["faces"].get("Plano")
            n = unit(np.asarray(fr.N, float))
            delta = float(np.dot(np.asarray(ff.O, float) - np.asarray(fr.O, float), n)) - float(o.al_offset)
            if abs(delta) < 1e-4:
                break
            d = -delta * n
            dirv = member_dir(wm)
            dax = float(np.dot(d, dirv))
            dper = d - dax * dirv
            for mm in (mem, wm):
                mm.gap += dax
                mm.pos += float(np.dot(dper, A))
                mm.off2 += float(np.dot(dper, msx))
                mm.off += float(np.dot(dper, msy))
        else:
            notes.append(f"Operación {i + 1} «Alinear cara»: la cara no es paralela al plano de referencia; se alineó lo mejor posible.")
    nd2._resolved = True
    return nd2, notes


def build_model(prj, vals=None) -> Model3D:
    """Modelo 3D de la conexion.  `vals` = {"case": i} arma el modelo del analisis FEM del caso de carga i (miembros recortados, apoyo y cargas)."""
    from .specs import ATTR_OF
    nd = getattr(prj, ATTR_OF[prj.ctype])
    return build_nodo(nd, name=prj.element or prj.ctype, prj=prj, fem=vals if isinstance(vals, dict) else None)


FEM_LEN = 30.0        # (sin uso) el largo modelado lo fija Nodo.auto_len(): el mismo que se dibuja y se malla


def build_nodo(nd, name="Nudo", hardware=None, prj=None, fem=None) -> Model3D:
    """Modelo 3D del nudo: el miembro principal, los miembros conectados y el resultado de aplicar las operaciones en el orden de la lista.
    Con `fem` ({"case": i}) se agregan el apoyo del principal y las cargas del caso (analisis nodal)."""
    hw = True if fem is not None else (nd.show_hw if hardware is None else hardware)
    nd, align_notes = resolve_aligns(nd, prj)
    mdl = Model3D(name)
    mdl.notes += align_notes
    mshape = shape_of(nd.main_shape)
    A, msx, msy = main_frame(nd)
    lneg, lpos = nd.lengths()
    Fy, Fu = _steel(nd.main_steel)
    if lneg + lpos < 1.0:
        lneg = lpos = 24.0
    L_cap = None                                    # el modelo dibujado es el que se malla: sin recortes aparte para el FEM
    fem_ends = {}
    mdl.parts.append(Part(nd.main_name, "column", f"{nd.main_name} {mshape.label}", Fy, Fu,
                          section_prisms(mshape, (0, 0, 0), msx, msy, A, -lneg, lpos), t=mshape.tw, stub=True))
    ext = outer_extent(mshape)
    names = {m.name for m in nd.members}
    for o in nd.operations:
        if o.member not in names and not (o.kind == OP_BASE and o.member == nd.main_name) and not (o.kind in GENERIC_OPS and not o.member):
            mdl.notes.append(f"Operación «{o.kind}»: el miembro «{o.member}» no existe.")
    ctxs = []
    shapes_by_name = {}
    reg = {}                                            # elementos con caras para las operaciones generales: nombre -> {type, faces, part, t, Fy, Fu}
    reg[nd.main_name] = {"type": "miembro", "part": nd.main_name, "t": mshape.tw, "Fy": Fy, "Fu": Fu,
                         "faces": member_faces(mshape, A * (-lneg), A * lpos, A, msx, msy)}
    free_ends, frames = {}, {}                          # nombre -> (inicio, fin, direccion) y nombre -> marco de la seccion, para la placa base
    axes = []                                           # (nombre, inicio, fin, punto sobre el eje principal, posicion) de cada miembro conectado, para las cotas
    for i, m in enumerate(nd.member_order()):
        par = nd.parent_name(m) if nd.parent_name(m) in free_ends else ""              # miembro al que llega (ya armado: los padres van primero); "" = el principal
        if par:
            _ps, _pe, _pd = free_ends[par]
            sA, ssx, ssy, sshape, sO = np.asarray(_pd, float), frames[par][1], frames[par][2], shapes_by_name[par], np.asarray(_ps, float)
            sext = outer_extent(sshape)
        else:
            sA, ssx, ssy, sshape, sO, sext = A, msx, msy, mshape, np.zeros(3), ext
        shp = shape_of(m.shape)
        dirv = member_dir(m)
        _, sx, sy = member_frame(m)
        sn_m = None if par else flat_support_normal(nd, m)      # normal de la cara plana del principal en la que llega (None si no es plana o llega casi paralelo)
        P0, o2 = attach_point(nd, m, (sA, ssx, ssy))
        P0 = P0 + sO                                                # la posición se mide desde el inicio del miembro al que llega
        d2 = (float(np.dot(dirv, ssx)), float(np.dot(dirv, ssy)))
        s_ex = exit_dist(sext, o2, d2)
        if s_ex is None:
            mdl.notes.append(f"{m.name}: su eje no toca al miembro «{par or nd.main_name}» (revise el azimut, la elevación o la posición).")
            s_ex = 0.0
        Q = P0 + dirv * s_ex
        Lm = max(nd.member_len(m), 1.0)
        ops = nd.ops_of(m.name)
        conns = [o for o in ops if o.is_connection] if (hw and not par) else []
        if par and hw and any(o.is_connection for o in ops):
            mdl.notes.append(f"{m.name}: llega al miembro «{par}»; las conexiones de catálogo («{next(o.kind for o in ops if o.is_connection)}») solo se arman contra el principal: use placas, ángulos, pernos y soldaduras (operaciones generales).")
        conn_op = conns[0] if conns else None
        diag = abs(m.el) >= DIAG_MIN
        ctxs_m, mss = [], []
        align = None
        for k, cop in enumerate(conns or [None]):                 # cada operacion de conexion del miembro se arma en el orden de la lista
            c = _Ctx(m, cop, shp, P0, Q, dirv, sx, sy, sshape, sshape.d)
            c.sup_t = _support_wall(nd, m, sshape)
            c.partname = m.name
            c.main_name = "" if par else nd.main_name
            c.mfr = (sA, ssx, ssy)
            c.sn = sn_m
            tag = m.name if k == 0 else f"{m.name}.{k + 1}"
            kind = cop.kind if cop else None
            if cop is not None and kind in (OP_EP_FLUSH, OP_EP_EXT, OP_SEAT):
                to_main = bool(getattr(cop, "align_to", "")) and cop.align_to == nd.main_name
                fr = None if (kind == OP_SEAT and (to_main or not getattr(cop, "align_to", ""))) else aligned_frame(nd, m, cop, dirv, sx, sy)     # el asiento se apoya solo en la cara
                if fr is None and c.oblique and kind in (OP_EP_FLUSH, OP_EP_EXT):          # llega esviada o inclinada: la placa extrema se apoya en la cara del apoyo
                    d2_ = unit(sn_m)
                    up_ = sy - d2_ * float(np.dot(sy, d2_))
                    if np.linalg.norm(up_) < 1e-6:
                        up_ = sx - d2_ * float(np.dot(sx, d2_))
                    up_ = unit(up_)
                    fr = (d2_, unit(np.cross(up_, d2_)), up_)
                    mdl.notes.append(f"{m.name}: llega esviado al apoyo ({math.degrees(math.acos(min(float(np.dot(dirv, sn_m)), 1.0))):.0f}° respecto de la normal): "
                                     f"la placa extrema se apoya en la cara y la viga se corta en ángulo contra ella.")
                if fr is not None:                                 # la placa se alinea con otro elemento (p. ej. la cara de la columna) y no con el miembro conectado
                    c.dir, c.sx, c.sy = fr
                    c.aligned = True
                    if kind == OP_SEAT:
                        c.sn = None
                    align = (fr[0], k)
            if cop is not None and kind == OP_WELD and c.oblique:        # alas soldadas contra una cara esviada: el extremo de la viga se corta en ángulo contra ella
                align = (unit(sn_m), k)
                mdl.notes.append(f"{m.name}: llega esviado al apoyo ({math.degrees(math.acos(min(float(np.dot(dirv, sn_m)), 1.0))):.0f}° respecto de la normal): "
                                 f"la viga se corta en ángulo contra la cara y sus alas se sueldan a ella.")
            if cop is not None and sshape.is_round and s_ex is not None and shp.kind != 'GEN':
                rq_ = Q - sA * float(np.dot(Q, sA))
                if kind == OP_TAB and abs(float(np.dot(rq_, rq_)) - (sshape.d / 2.0) ** 2) < 0.05 * (sshape.d / 2.0) ** 2:
                    c.saddle = (sshape.d / 2.0, np.asarray(sA, float), np.asarray(rq_, float))        # placa simple sobre un tubo redondo: borde con silla
                    c.ret = _clear_of_main(shp, Q + dirv * gap_eff(m), dirv, sx, sy, sext, ssx, ssy)               # la viga no debe entrar en el tubo
                elif kind in (OP_DANG, OP_SEAT, OP_EP_FLUSH, OP_EP_EXT, OP_WELD):
                    mdl.notes.append(f"{m.name}: «{kind}» no se puede apoyar en un principal redondo (cara curva): se dibuja contra el plano tangente y queda separado del tubo; use placa simple (con silla) o una placa propia.")
            if cop is not None and kind in (OP_TAB, OP_DANG, OP_SEAT) and c.oblique and not c.aligned:
                c.ret = skew_retreat(shp, c.sn, dirv, sx, sy)
                if c.ret > 0.05:
                    mdl.notes.append(f"{m.name}: llega esviado al apoyo ({math.degrees(math.acos(min(float(np.dot(dirv, sn_m)), 1.0))):.0f}° respecto de la normal): "
                                     f"la placa se apoya en la cara y el extremo de la viga se retrasa {c.ret:.2f} in para librarla.")
            if cop is not None and kind in (OP_SEAT, OP_EP_FLUSH, OP_EP_EXT, OP_WELD) and c.oblique and sshape.kind == W_SHAPE and attach_info(nd, m).get("face") == "alma":
                mdl.notes.append(f"{m.name}: llega esviado al alma de «{nd.main_name}», dentro de sus alas: la viga choca con ellas y «{kind}» no se corta; use placa simple o doble ángulo (se cortan las alas de la viga) o «hasta el interior de las alas».")
            ms_k = None                                           # distancia que exige esta operacion desde Q hasta el inicio del miembro (sin el desplazamiento del usuario)
            if kind == OP_TAB:
                c.extra = tab_extra(nd, m, cop)
                c.dmain_axis = sA
                if c.extra > 0 and c.oblique:                      # la viga tambien debe librar los bordes de las alas del principal
                    c.ret = max(c.ret, _clear_of_main(shp, Q + dirv * (0.5 + c.extra), dirv, sx, sy, sext, ssx, ssy))
                _tab_geometry(c, tag)
                if c.extra > 0:
                    ms_k = 0.5 + c.extra + c.ret                  # la viga queda fuera de las alas del principal
            elif kind == OP_DANG:
                _dang_geometry(c, tag)
            elif kind == OP_SEAT:
                _seat_geometry(c, tag)
            elif kind == OP_EP_FLUSH:
                ms_k = _endplate_geometry(c, tag, False)
            elif kind == OP_EP_EXT:
                ms_k = _endplate_geometry(c, tag, True)
            elif kind == OP_WELD:
                ms_k = _weld_geometry(c, tag)
            elif kind == OP_SPLICE:
                ms_k = _splice_geometry(c, tag)
            elif kind in GUSSET_OPS:
                _, gl, ov, hm = _gusset_outline(c)
                ms_k = gl - float(m.gap)                          # la separación gap ya está en gl (la cartela se alarga con ella); más abajo se vuelve a sumar
            if ms_k is not None:
                mss.append(ms_k)
            ctxs_m.append(c)
        c = ctxs_m[0]
        rigid = any(c_.op.kind in (OP_EP_FLUSH, OP_EP_EXT, OP_WELD, OP_SPLICE) for c_ in ctxs_m if c_.op is not None)
        if rigid and abs(float(m.gap)) > 1e-9:
            mdl.notes.append(f"{m.name}: el desplazamiento sobre el eje no se aplica a la placa extrema ni a las alas soldadas (el miembro va soldado a la placa o al soporte).")
        ms = (max(mss) + (0.0 if rigid else float(m.gap))) if mss else gap_eff(m) + max(c_.ret for c_ in ctxs_m)
        if par:
            ms = float(m.gap)                                       # sin conexión de catálogo: el extremo empieza en la superficie del miembro (gap lo separa o lo hunde)       # el desplazamiento sobre el eje (m.gap) mueve el miembro hacia atrás (+) o hacia adelante (−)
        if any(c_.op.kind in GUSSET_OPS for c_ in ctxs_m if c_.op is not None):
            push = _clear_of_main(shp, Q + dirv * ms, dirv, sx, sy, sext, ssx, ssy)
            if push > 1e-6:                                         # la esquina de la sección del miembro inclinado penetra en el principal: se retrasa el miembro
                ms += push
                for c_ in ctxs_m:
                    c_.push = push
                    if c_.op is not None and c_.op.kind in GUSSET_OPS:
                        c_.op_gl_push = push
        tag = m.name
        for o in ops:
            if o.kind == OP_CONT and hw and not par:
                pl = _continuity(c, nd, tag, (sA, ssx, ssy), sshape, o.cont_t, o.weld_size, mdl.welds)
                if not pl:
                    mdl.notes.append(f"{m.name}: las placas de continuidad solo se dibujan en una columna I a la que llega el miembro por la cara del ala.")
                mdl.parts += pl
        acut = None
        if align is not None:                                       # extremo del miembro cortado por el plano de la placa alineada con otro elemento
            d2 = align[0]
            cth = float(np.dot(dirv, d2))
            if abs(cth) > 0.05 and cth < 0.9999:
                extra = (math.hypot(shp.d, shp.bf) / 2.0) * math.sqrt(max(1.0 - cth * cth, 0.0)) / abs(cth) + 0.5
                acut = (tuple(map(float, Q + d2 * ms)), tuple(map(float, -d2)))
                ms -= extra
                Lm += extra
        Fy_m, Fu_m = _steel(m.steel)
        cope = next((o for o in nd.operations if o.kind in (OP_COPE, OP_CUT) and (o.member == m.name or m.name in (o.targets or []))), None)
        if cope is not None and any(c_.extra > 0 for c_ in ctxs_m) and not (cope.kind == OP_CUT and cope.cut_at == "Fin"):
            mdl.notes.append(f"{m.name}: con la placa simple «hasta el interior de las alas» la viga no se corta; se ignora el corte del extremo.")
            cope = None
        if cope is not None and shp.kind == W_SHAPE and (cope.cope_top > 0 or cope.cope_bot > 0):
            if 0 < cope.cope_top < shp.tf or 0 < cope.cope_bot < shp.tf:
                mdl.notes.append(f"{m.name}: el corte es menos profundo que el espesor del ala ({shp.tf:g} in): el ala no queda eliminada.")
            if cope.kind == OP_CUT and cope.cut_at == "Fin":                  # corte en el extremo libre: se recorta el miembro visto desde su otro extremo
                end_pt = Q + dirv * (ms + Lm)
                prisms = cope_prisms(shp, end_pt, sx, -sy, -dirv, 0.0, Lm, cope.cope_bot, cope.cope_top, cope.cope_len)
            else:
                prisms = cope_prisms(shp, Q + dirv * ms, sx, sy, dirv, 0.0, Lm, cope.cope_top, cope.cope_bot, cope.cope_len)
        else:
            if cope is not None and shp.kind != W_SHAPE:
                mdl.notes.append(f"{m.name}: el corte solo se dibuja en perfiles I.")
            auto = auto_cope_for(nd, m, conn_op) if (conn_op is not None and cope is None) else None
            if auto is not None:
                ct_, cb_, cl_ = auto
                mdl.notes.append(f"{m.name}: corte automático para librar las alas de «{nd.main_name}» (superior {ct_:g} in, inferior {cb_:g} in, largo {cl_:g} in).")
                prisms = cope_prisms(shp, Q + dirv * ms, sx, sy, dirv, 0.0, Lm, ct_, cb_, cl_)
            else:
                prisms = section_prisms(shp, Q + dirv * ms, sx, sy, dirv, 0.0, Lm)
        mdl.parts.append(Part(m.name, "brace" if diag else "beam", f"{m.name} {shp.label}", Fy_m, Fu_m, prisms, t=shp.tw, stub=True))
        mdl.parts[-1].owner = m.name
        if acut is not None:
            for pr_ in mdl.parts[-1].prisms:
                pr_.cut_planes = list(pr_.cut_planes) + [acut]
        for c_ in ctxs_m:
            for p in c_.parts:
                p.owner = m.name
                mdl.parts.append(p)
            mdl.bolts += c_.bolts
            fix_weld_normals(c_.welds)
            mdl.welds += c_.welds
            mdl.notes += c_.notes
        end = Q + dirv * (ms + Lm)
        mdl.tags.append((tuple(map(float, end)), m.name))
        fem_ends[m.name] = (end, dirv, max(shp.d, shp.bf) / 2.0 + 1.0)
        axes.append((m.name, Q + dirv * ms, end, P0, 0.0 if par else float(m.pos)))
        free_ends[m.name], frames[m.name] = (Q + dirv * ms, end, dirv), (dirv, sx, sy)
        shapes_by_name[m.name] = shp
        reg[m.name] = {"type": "miembro", "part": m.name, "t": shp.tw, "Fy": Fy_m, "Fu": Fu_m, "faces": member_faces(shp, Q + dirv * ms, end, dirv, sx, sy)}
        ctxs.extend(ctxs_m)
    bop = nd.base_op()
    bp_place, bpd = None, None
    if bop is not None and prj is not None and hw:
        from . import baseplate as BP
        bp_place = BP.end_of_member(nd, bop, free_ends, frames)
        if bp_place is None:
            mdl.notes.append(f"Placa base: el miembro «{bop.member}» no existe o no tiene extremo libre de ese lado.")
        else:
            bpd = BP.derive(prj, nd)
    floors = []                                                  # caras superiores de la placa base: las cartelas apoyan en ellas (no se hunden en la placa)
    if bpd is not None:
        E, A_in, bsx, bsy = bp_place
        Ob, Fb = BP.plate_transform(bpd, E, A_in, bsx, bsy)
        floors.append(("Placa base", Ob + Fb @ np.array([0.0, 0.0, float(bpd.plate.tp)]), Fb[:, 2].copy()))
        mdl.base_xf = (np.asarray(Ob, float), np.asarray(Fb, float))
    _build_gussets(ctxs, nd, mdl, floors)
    if bpd is not None:
        E, A_in, bsx, bsy = bp_place
        if fem is None:
            mdl.extra += BP.plate_faces(bpd, E, A_in, bsx, bsy)
        else:
            mdl.base_fem = _fem_base_parts(mdl, nd, bpd, bp_place, bop)
        _col_part = BP.base_member(nd, bop)[0]
        for (wn, wa, wb, wp0, wp1, wnA, wnB, wsz, wkind, wgrp) in BP.weld_lines(bpd, E, A_in, bsx, bsy, (reg.get(_col_part) or {}).get("part", _col_part),
                                                                                  not str(getattr(bop, "col_weld", "")).startswith("No modelar")):
            if fem is not None:
                if not getattr(mdl, "base_fem", False):
                    continue
                if wa == "stiff":
                    wa = "Rigidizador " + wn.split()[1].split("-")[0]
                elif wb == "stiff":
                    wb = "Rigidizador " + wn.split()[1].split("-")[0]
            w_ = Weld(wn, wa, wb, wp0, wp1, wnA, wnB, float(wsz), 70.0, wgrp)
            w_.kind = wkind
            mdl.welds.append(w_)
        Ob, Fb = BP.plate_transform(bpd, E, A_in, bsx, bsy)
        tpb = float(bpd.plate.tp)
        Bw = float(bpd.plate.Dp if bpd.plate.shape == "Circular" else bpd.plate.B)
        Nw = float(bpd.plate.Dp if bpd.plate.shape == "Circular" else bpd.plate.N)
        Fy_b, Fu_b = _steel(bpd.plate.steel, True)
        reg["Placa base"] = {"type": "placa base", "part": "Placa base", "t": tpb, "Fy": Fy_b, "Fu": Fu_b, "faces": {
            "Cara superior": FaceFrame(Ob + Fb @ np.array([0.0, 0.0, tpb]) - Fb[:, 0] * Bw / 2.0, Fb[:, 0], Fb[:, 2], Bw, Nw / 2.0, tpb),
            "Cara inferior": FaceFrame(Ob - Fb[:, 0] * Bw / 2.0, Fb[:, 0], -Fb[:, 2], Bw, Nw / 2.0, tpb)}}
        circ = bpd.plate.shape == "Circular"
        out = []
        for w in mdl.welds:                                        # la cartela (o su cordón) apoya sobre la placa base: no debe sobresalir de sus bordes
            if w.B != "Placa base":
                continue
            for q in (w.p0, w.p1):
                loc = Fb.T @ (np.asarray(q, float) - Ob)
                off = math.hypot(loc[0], loc[1]) - Bw / 2.0 if circ else max(abs(loc[0]) - Bw / 2.0, abs(loc[1]) - Nw / 2.0)
                if off > 0.05:
                    out.append((w.A, off))
        for nm_ in sorted({a for a, _o in out}):
            mx = max(o for a, o in out if a == nm_)
            mdl.notes.append(f"{nm_} sobresale {mx:.1f} in del borde de la placa base: agrande la placa o reduzca la cartela.")
        _anchor_clash_notes(mdl, bpd, Ob, Fb, tpb)
    for nm_, (s_, e_, d_) in free_ends.items():
        reg[nm_]["ends"] = (s_, e_, d_)
        _d, _sx, _sy = frames[nm_]
        _shp = shapes_by_name[nm_]
        reg[nm_]["frame"] = (s_, _d, _sx, _sy, _shp)
        reg[nm_]["frame_full"] = (s_, e_, _d, _sx, _sy, _shp)
    reg[nd.main_name]["ends"] = (A * (-lneg), A * lpos, A)
    reg[nd.main_name]["frame"] = (np.zeros(3), A, msx, msy, mshape)
    reg[nd.main_name]["frame_full"] = (A * (-lneg), A * lpos, A, msx, msy, mshape)
    mdl.generic = OPS.build_generic(mdl, nd, reg, hw)
    _apply_trims(mdl, nd, reg, hw)
    mdl.elems = reg
    if fem is not None:
        _fem_setup(mdl, nd, fem, fem_ends, lneg, lpos, mshape, base=bool(getattr(mdl, 'base_fem', False)))
    _node_dims(mdl, A * (-lneg), A * lpos, axes)
    mdl.wire = {"node": [0.0, 0.0, 0.0],
                "lines": [{"name": nd.main_name, "kind": "principal", "a": [float(x) for x in A * (-lneg)], "b": [float(x) for x in A * lpos], "attach": None}]
                + [{"name": nm, "kind": "miembro", "a": [float(x) for x in p0], "b": [float(x) for x in e_], "attach": [float(x) for x in p0]} for (nm, _s, e_, p0, _pos) in axes]}
    return mdl


def _fem_base_parts(mdl, nd, bpd, bp_place, bop) -> bool:
    """Placa base dentro del modelo FEM del nudo (UN solo modelo): la placa con sus agujeros, los rigidizadores, el concreto bajo ella como apoyo elástico solo-compresión (resortes
    contra suelo fijo: el concreto NO se malla) y los anclajes como resortes axial (EA/L del largo embebido) y de cortante hacia un punto fijo.  Devuelve False (y deja una nota) si la
    placa no se puede incluir: entonces el nudo se analiza apoyado en el extremo del principal."""
    from . import baseplate as BP
    from .. import geometry as G
    from ..params3d import washer_radius
    from .fem.model3d import Part, Bolt, FaceSel, Support, poly_prism
    E, A_in, bsx, bsy = bp_place
    if bop.member != nd.main_name and bop.member:
        mdl.notes.append("La placa base va en un miembro conectado: se analiza apoyando el nudo en el extremo del principal (la placa no entra al FEM).")
        return False
    side = 1 if bop.end >= 0 else -1
    if side != (-1 if int(getattr(nd, "balance_end", -1)) < 0 else 1):
        mdl.notes.append("La placa base no está en el lado de apoyo del principal («lado que equilibra»): no entra al FEM; cambie el lado de equilibrio en las cargas.")
        return False
    Ob, Fb = BP.plate_transform(bpd, E, A_in, bsx, bsy)
    up = Fb[:, 2]
    ax_i = int(np.argmax(np.abs(up)))
    if abs(float(up[ax_i])) < 0.999:
        mdl.notes.append("La placa base está inclinada respecto de los ejes globales: no entra al FEM (se analiza apoyando el nudo en el extremo del principal).")
        return False

    def W(x, y, z):
        return Ob + Fb @ np.array([x, y, z], float)
    tp = float(bpd.plate.tp)
    g = bpd.bolts.geom()
    Fy, Fu = _steel(bpd.plate.steel, True)
    outl = [tuple(map(float, q)) for q in G.plate_outline(bpd)]
    if len(outl) > 3 and math.hypot(outl[0][0] - outl[-1][0], outl[0][1] - outl[-1][1]) < 1e-9:
        outl = outl[:-1]
    mdl.parts.append(Part("Placa base", "plate", "Placa base", Fy, Fu, [poly_prism(outl, Ob, Fb[:, 0], Fb[:, 1], 0.0, tp)], t=tp))
    # ---- concreto: NO se malla; apoyo elastico solo-compresion bajo la placa (resortes contra suelo fijo) y anclajes empotrados en su extremo embebido
    xs, ys = [q[0] for q in outl], [q[1] for q in outl]
    H = float(min(max(float(bpd.bolts.hef), 6.0), 36.0))                   # largo embebido del anclaje
    fc = float(bpd.conc.fc)
    Ec = 57.0 * math.sqrt(max(fc, 1.0) * 1000.0)                          # ACI 19.2.2.1: 57000·√f'c (psi) → ksi
    Lp = max(min(max(xs) - min(xs), max(ys) - min(ys)), 6.0)
    kv = Ec / Lp                                                          # modulo de balasto (kip/in3): del orden de E/(ancho de la placa)
    P = np.vstack([pr.corners() for pr in mdl.part("Placa base").prisms])
    lo, hi = P.min(axis=0), P.max(axis=0)
    c0 = float(W(0, 0, 0)[ax_i])
    lo[ax_i], hi[ax_i] = c0 - 0.05, c0 + 0.05
    mdl.grounds.append({"name": "Apoyo elástico del concreto", "part": "Placa base", "box": tuple(float(v) for i in range(3) for v in (lo[i], hi[i])),
                        "normal": tuple(float(-x) for x in up), "kv": float(kv)})
    # ---- anclajes: de la cara superior de la placa al empotramiento (resorte axial EA/L y de cortante)
    rw = float(washer_radius(bpd))
    for k, (bx, by) in enumerate(G.bolt_positions(bpd)):
        mdl.bolts.append(Bolt(f"Anclaje {k + 1}", tuple(float(v) for v in W(bx, by, tp)), tuple(float(-x) for x in up), float(g.db), float(g.dh), rw,
                              [("Placa base", 0.0, tp)], 0.0, tp + H, "A307", 1, True, H))
    # ---- rigidizadores
    st = bpd.stiff
    if st.enabled and st.count > 0 and not bpd.section.generic:
        Fys, Fus = _steel(st.steel, True)
        prof = [(float(q[0]), float(q[1])) for q in st.outline()[:-1]]
        for i, (x1, y1, x2, y2) in enumerate(G.stiffener_lines(bpd)):
            Ls = math.hypot(x2 - x1, y2 - y1)
            if Ls < 1e-6:
                continue
            ux, uy = (x2 - x1) / Ls, (y2 - y1) / Ls
            D = Fb @ np.array([ux, uy, 0.0], float)
            mdl.parts.append(Part(f"Rigidizador {i + 1}", "stiff", f"Rigidizador {i + 1}", Fys, Fus,
                                  [poly_prism(prof, W(x1, y1, tp), D, up, -float(st.t) / 2.0, float(st.t) / 2.0)], t=float(st.t)))
    if getattr(bpd.lug, "enabled", False):
        mdl.notes.append("La llave de corte no se modela en el FEM del nudo: el cortante lo toman los anclajes.")
    mdl.notes.append("Placa base dentro del FEM: el concreto no se malla; bajo la placa hay resortes solo-compresión (módulo de balasto = E/ancho, E = 57000·√f'c) y los anclajes son resortes "
                     "axiales (EA/L del largo embebido) y de cortante hacia un punto fijo (se verifican como pernos A307).")
    return True


def _saddle_trim(mdl, i, o, tgt, mem, oth, frc, part, es, hw):
    """Recorte «boca de pez»: el tubo redondo `part` se corta por el cilindro del tubo redondo `oth` (su extremo `es` = −1 inicio / +1 fin): cada generatriz del tubo se recorta donde
    cruza el cilindro, el extremo se alarga lo necesario para que la boca llegue al cilindro y la soldadura de contorno sigue la curva de intersección (queda sobre las dos superficies)."""
    from .fem.model3d import cyl_roots
    start_c, _end_c, d_c, _sx, _sy, shp_c = frc
    R = float(shp_c.d) / 2.0 + float(o.trim_gap)                                    # holgura positiva = separa; negativa = penetra
    cut = (tuple(map(float, start_c)), tuple(map(float, d_c)), float(R), int(es))
    th = 2.0 * math.pi * np.arange(48) / 48
    lines = []
    ok_any = False
    for pr in part.prisms:
        ro = float(pr.circle[0])
        u, v = ro * np.cos(th), ro * np.sin(th)
        s1, s2, ok = cyl_roots(pr, u, v, cut)
        if not ok.any():
            continue
        ok_any = True
        w0, w1 = (pr.w0, pr.w1) if pr.w0 <= pr.w1 else (pr.w1, pr.w0)
        if es < 0:
            need = float(w0 - s2[ok].min())                                          # el inicio debe quedar dentro del cilindro para todas las generatrices
            if need > 0:
                pr.w0 = w0 - min(need, 2.0 * R) - 0.05
        else:
            need = float(s1[ok].max() - w1)
            if need > 0:
                pr.w1 = w1 + min(need, 2.0 * R) + 0.05
        pr.cut_cyls = list(pr.cut_cyls) + [cut]
        s1, s2, ok = cyl_roots(pr, u, v, cut)
        wc = s2 if es < 0 else s1                                                    # w de la boca de cada generatriz
        a_c, d_u = np.asarray(cut[0], float), np.asarray(cut[1], float)
        d_u = d_u / max(float(np.linalg.norm(d_u)), 1e-12)
        pts = [np.asarray(pr.to_global(float(u[k]), float(v[k]), float(wc[k])), float) if ok[k] else None for k in range(len(th))]
        Uv, Vv = np.asarray(pr.U, float), np.asarray(pr.V, float)
        for k in range(len(th)):
            j = (k + 1) % len(th)
            if pts[k] is None or pts[j] is None:
                continue
            am = 0.5 * (th[k] + th[j]) if j > k else 0.5 * (th[k] + th[j] + 2.0 * math.pi)
            nA = math.cos(am) * Uv + math.sin(am) * Vv
            pm = 0.5 * (pts[k] + pts[j])
            rel = pm - a_c
            nB = rel - float(rel @ d_u) * d_u
            nB = nB / max(float(np.linalg.norm(nB)), 1e-12)
            lines.append((pts[k], pts[j], nA, nB, 0))
    if not ok_any:
        mdl.notes.append(f"Operación {i + 1}: el eje del tubo «{tgt}» no cruza el cilindro de «{o.parent}»; no se recorta.")
        return
    if o.trim_weld and hw:
        OPS.add_trim_weld(mdl, i, o, tgt, mem, o.parent, oth, lines, hw, None)


def _apply_trims(mdl, nd, reg, hw=True):
    """Recortes de un miembro contra otro elemento: plano de la cara del elemento (con holgura) o plano de inglete entre dos miembros."""
    from .specs import OP_TRIM, TRIM_MODES
    for i, o in enumerate(nd.operations):
        if o.kind != OP_TRIM:
            continue
        tgt = o.targets[0] if o.targets else ""
        mem = reg.get(tgt)
        if mem is not None and mem.get("type") in ("plate", "angulo"):            # un recorte de placa o ángulo ya se aplicó al armar la placa (plates.apply_trims)
            continue
        part = next((p for p in mdl.parts if p.name == (mem or {}).get("part")), None)
        if mem is None or part is None or mem.get("type") != "miembro" or "ends" not in mem:
            mdl.notes.append(f"Operación {i + 1} «{o.kind}»: elija el miembro que se recorta.")
            continue
        s_, e_, d_ = (np.asarray(x, float) for x in mem["ends"])
        P, away = (s_, d_) if o.trim_end == "Inicio" else (e_, -d_)          # punto del extremo y direccion hacia el interior del miembro
        if o.trim_mode == TRIM_MODES[2]:                                      # contra el volumen de otro elemento: se acorta el miembro hasta la caja del otro
            from . import plates as PL_
            oth = reg.get(o.parent)
            if oth is None or oth.get("part") is None or o.parent == tgt or oth.get("type") in ("plano", "placa base"):
                mdl.notes.append(f"Operación {i + 1}: elija el elemento (miembro, placa o ángulo) cuyo volumen recorta al miembro.")
                continue
            pieces = PL_.cutter_pieces(oth, mdl)
            es = -1.0 if o.trim_end == "Inicio" else 1.0
            frc = oth.get("frame_full")
            if (oth.get("type") == "miembro" and frc is not None and frc[5].is_round and all(pr.circle is not None for pr in part.prisms) and part.prisms):
                _saddle_trim(mdl, i, o, tgt, mem, oth, frc, part, es, hw)                     # tubo redondo contra tubo redondo: boca de pez (corte por el cilindro)
                continue
            res = [PL_.trim_prism_volume(pr, pieces, float(o.trim_gap), es) for pr in part.prisms]
            if not any(r[0] for r in res):
                mdl.notes.append(f"Operación {i + 1}: el volumen de «{o.parent}» " + ("no toca al miembro." if res and res[0][1] == "no toca" else "se llevaría todo el miembro; no se recorta."))
            if o.trim_weld and any(r[0] for r in res) and mem.get("frame_full") is not None:
                from types import SimpleNamespace
                pr0 = part.prisms[0]
                cap_pt = np.asarray(pr0.to_global(0.0, 0.0, pr0.w1 if es > 0 else pr0.w0) if pr0.circle is None else pr0.to_global(0.0, 0.0, pr0.w1 if es > 0 else pr0.w0), float)
                lines = OPS.member_contour_lines(mem["frame_full"], SimpleNamespace(N=tuple(d_), O=tuple(cap_pt)), None)
                lc, ffo = [], None
                for _nm, ffc in PL_.contact_faces(oth, d_, cap_pt):
                    lc += PL_.clip_to_region(lines, ffc, PL_.face_region(oth, ffc))
                    ffo = ffo or ffc
                OPS.add_trim_weld(mdl, i, o, tgt, mem, o.parent, oth, lc, hw, ffo)
            continue
        if o.trim_mode == TRIM_MODES[1]:
            oth = reg.get(o.parent)
            if oth is None or "ends" not in oth or oth.get("type") != "miembro" or o.parent == tgt:
                mdl.notes.append(f"Operación {i + 1}: el inglete necesita otro miembro (elemento al que se une).")
                continue
            s2, e2, d2 = (np.asarray(x, float) for x in oth["ends"])
            Q2, away2 = (s2, d2) if np.linalg.norm(s2 - P) <= np.linalg.norm(e2 - P) else (e2, -d2)
            n = away - away2
            if np.linalg.norm(n) < 1e-6:
                mdl.notes.append(f"Operación {i + 1}: los miembros son colineales; no hay inglete.")
                continue
            n = n / np.linalg.norm(n)
            pt, keep = P + away * 0.0, -n                                         # se conserva n·(x − P) ≥ 0  ->  (−n)·(x − P) ≤ 0
        else:
            par = reg.get(o.parent)
            if par is None or o.face not in par["faces"]:
                mdl.notes.append(f"Operación {i + 1}: elija el elemento y la cara contra la que se recorta.")
                continue
            ff = par["faces"][o.face]
            nn = np.asarray(ff.N, float)
            pt, keep = np.asarray(ff.O, float) + nn * float(o.trim_gap), -nn      # el miembro queda del lado exterior de la cara
        keep_n = np.asarray(keep, float)
        for pr in part.prisms:
            # el miembro se alarga por el extremo recortado hasta pasar el plano; luego el plano lo corta y cierra la sección con una tapa
            W = np.asarray(pr.W, float)
            if abs(float(W @ d_)) > 0.99:
                end_sign = -1.0 if o.trim_end == "Inicio" else 1.0                 # el extremo recortado está en w0 (inicio) o en w1 (fin)
                w_end = pr.w0 if end_sign < 0 else pr.w1
                if pr.circle is not None:                                           # cilindro o tubo redondo: se alarga igual, midiendo con puntos del borde del extremo
                    ro_ = float(pr.circle[0])
                    rim = [(ro_ * math.cos(a_), ro_ * math.sin(a_)) for a_ in [2 * math.pi * k_ / 24 for k_ in range(24)]]
                else:
                    rim = pr.poly
                rows = [np.asarray(pr.to_global(u, v, w_end), float) for (u, v) in rim]
                den = float(W @ -keep_n) * end_sign                                 # avance del extremo respecto de la normal exterior nn = −keep al alargar
                need = 0.0
                for c_ in rows:
                    sdist = float((c_ - np.asarray(pt, float)) @ -keep_n)               # > 0: la esquina está del lado que se conserva (fuera de la cara)
                    if den < -1e-6 and sdist > 0:
                        need = max(need, sdist / -den)
                need += 0.5 if need > 0 else 0.0
                if end_sign < 0:
                    pr.w0 -= need
                else:
                    pr.w1 += need
            pr.cut_planes = list(pr.cut_planes) + [(tuple(pt), tuple(keep))]
        if o.trim_weld and mem.get("frame_full") is not None:           # soldadura del contorno del miembro contra la cara del recorte
            from types import SimpleNamespace
            other = reg.get(o.parent) or {}
            ffp = SimpleNamespace(N=tuple(-keep_n), O=tuple(pt))
            lines = OPS.member_contour_lines(mem["frame_full"], ffp, None)
            from . import plates as PL_
            ffo = None
            if o.trim_mode == TRIM_MODES[1]:                                 # inglete: solo donde la sección del otro miembro toca el plano
                lines = PL_.miter_clip(lines, other, pt, -keep_n)
            else:                                                           # contra una cara: solo donde la cara tiene material
                ffo = (other.get("faces") or {}).get(o.face)
                if ffo is not None:
                    lines = PL_.clip_to_region(lines, ffo, PL_.face_region(other, ffo))
            OPS.add_trim_weld(mdl, i, o, tgt, mem, o.parent, other, lines, hw, ffo)


def _fem_setup(mdl, nd, fem, ends, lneg, lpos, mshape, base=False):
    """Zona refinada del analisis FEM, apoyo del miembro principal y cargas del caso de carga `fem['case']` (analisis nodal)."""
    from . import nodal
    cases = nodal.cases_of(nd)
    pts = [np.asarray(b.p, float) for b in mdl.bolts if not b.fix_nut] + [np.asarray(w.p0, float) for w in mdl.welds] + [np.asarray(w.p1, float) for w in mdl.welds]
    for p in mdl.parts:
        if not p.stub and not (base and p.name == "Placa base"):
            for pr in p.prisms:
                pts += list(pr.corners())
    if pts:
        P = np.asarray(pts)
        lo, hi = P.min(axis=0) - 3.0, P.max(axis=0) + 3.0
        r = max(mshape.d, mshape.bf) / 2.0 + 3.0
        r_lo, r_hi = np.full(3, -r), np.full(3, r)
        if base:                                                  # la placa base fija el fondo de la zona: no se invade el concreto
            r_lo[:], r_hi[:] = lo, hi
        lo, hi = np.minimum(lo, r_lo), np.maximum(hi, r_hi)
    else:
        lo, hi = np.full(3, -12.0), np.full(3, 12.0)
    mdl.zone = (float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]), float(lo[2]), float(hi[2]))
    i = int(fem.get("case", 0))
    if not cases:
        mdl.notes.append("Sin casos de carga: el análisis FEM necesita cargas (agréguelas en «Cargas»).")
        sups, lds = nodal.fem_conditions(nd, [], ends, lneg, lpos, mshape, support=not base)
    else:
        sups, lds = nodal.fem_conditions(nd, cases[min(i, len(cases) - 1)][1], ends, lneg, lpos, mshape, support=not base, app_pts=nodal.load_points(nd, mdl))
    mdl.supports += sups
    mdl.loads += lds


_PLANES = {"plan": (0, 1), "front": (0, 2), "side": (1, 2)}


def _dim_views(mdl, a, b, value, span, center, k=1.0):
    """Cota entre a y b en las vistas ortograficas (planta, frontal, lateral) donde el tramo se ve de verdad (no de punta); cada cota va en su plano,
    desplazada hacia afuera del conjunto.  `value` = valor real (in) que se rotula."""
    a, b, center = np.asarray(a, float), np.asarray(b, float), np.asarray(center, float)
    v = b - a
    n = float(np.linalg.norm(v))
    if n < 1e-6:
        return
    for view, (i, j) in _PLANES.items():
        pv = np.array([v[i], v[j]])
        pn = float(np.linalg.norm(pv))
        if pn < 0.35 * n or pn < 1.0:
            continue
        t = pv / pn
        o2 = np.array([-t[1], t[0]])
        mid = (a + b) / 2.0
        if float(o2 @ np.array([mid[i] - center[i], mid[j] - center[j]])) < 0:
            o2 = -o2
        off = np.zeros(3)
        off[i], off[j] = o2[0] * span * 0.07 * k, o2[1] * span * 0.07 * k
        mdl.dims.append((tuple(a), tuple(b), tuple(off), float(value), [view]))


def _node_dims(mdl, m0, m1, axes):
    """Cotas del nudo para el visor: largos del miembro principal a cada lado del nudo y largo y posicion de cada miembro conectado."""
    pts = [np.asarray(m0, float), np.asarray(m1, float)] + [np.asarray(q, float) for _n, s_, e_, _p, _pos in axes for q in (s_, e_)]
    P = np.array(pts)
    span = float(np.ptp(P, axis=0).max()) or 1.0
    center = P.mean(axis=0)
    o = np.zeros(3)
    for end in (m0, m1):
        L = float(np.linalg.norm(np.asarray(end, float)))
        if L > 1.0:
            _dim_views(mdl, o, end, L, span, center, 1.3)
    for _name, s_, e_, p0, pos in axes:
        _dim_views(mdl, s_, e_, float(np.linalg.norm(np.asarray(e_, float) - np.asarray(s_, float))), span, center)
        if abs(pos) > 1e-6:
            _dim_views(mdl, o, p0, abs(pos), span, center, 2.2)
