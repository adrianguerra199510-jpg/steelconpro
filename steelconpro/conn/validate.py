# -*- coding: utf-8 -*-
"""Validación de los DATOS de entrada de una conexión (rangos y referencias), antes de armar el modelo 3D.

El motor de ensamble corrige en silencio algunos valores (`max(1, n_bolts)`, `max(bolt_s, 2.4·db)`, `max(gap + 0.5, 0)`...): lo que se guarda no es lo que se dibuja y el
revisor geométrico, que solo ve el modelo ya armado, no se entera.  Este módulo es la única fuente de los rangos válidos y se usa en tres sitios:

    · el chat / MCP (`chat.py`) rechaza el valor fuera de rango con un mensaje que dice qué corregir (`op_problems`, `member_problems`);
    · `check_project(prj)` revisa los datos ya guardados (archivos viejos, la interfaz) y devuelve hallazgos con el formato del revisor geométrico, que `api.geometry_check`
      suma a los suyos: un dato fuera de rango es un error, no un dibujo distinto del pedido;
    · las tipologías (`typologies.py`) validan sus perfiles y el tipo de sección contra el mismo catálogo.

Los límites del dibujo (holgura mínima, separación mínima de pernos) están aquí y el ensamble los importa, para que el mínimo que se valida sea el que se dibuja.
"""
from __future__ import annotations
import math

from .specs import (Operation, Member, OP_TAB, OP_DANG, OP_SEAT, OP_GUSSET, OP_GUSSET_W, OP_PLATE, OP_BOLTS, OP_ANGLE, OP_HOLE, OP_FILLET, OP_BASE,
                    GUSSET_OPS, SHEAR_BOLT_SIZES)

GAP_MIN = -0.5            # in: separación mínima del miembro al principal.  El ensamble deja 0.5 in de holgura fija entre el extremo del miembro y la cara del soporte
                          # (`assembly.gap_eff` = max(0.5 + gap, 0)): con gap = −0.5 el miembro toca al principal; por debajo el motor lo ignoraba.
GAP_MAX = 240.0
OFFSET_MAX = 240.0        # in: |off|, |off2|, |pos|
SEPARATION_FACTOR = 2.4  # mínimo que el motor dibuja (el mismo 3·d·0.8 que usaba antes en silencio; los ejemplos DG4 usan 3 in con pernos de 1-1/4); AISC J3.3 pide 2⅔·d
TAB_MAX_H = 20.0          # in: la placa simple de más altura queda fuera de la práctica de AISC Parte 10 (se avisa)
N_MAX = 30                # pernos por fila / filas

# campos de Operation por tipo de restricción (solo se revisa el que existe y se usa)
INT_MIN1 = ("n_bolts", "n_cols", "rows", "cols")            # al menos 1 (el motor lo corregía con max(1, n))
POSITIVE = ("plate_t", "weld_size", "pl_L", "pl_W", "hole_D", "hole_L", "hole_W", "blk_L", "blk_W", "blk_H", "cont_t")   # > 0
NONNEG = ("tab_H", "tab_W", "ep_w", "ep_h", "ep_g", "ep_ext", "dang_lo", "dang_la", "dang_H", "seat_Lh", "seat_Lv", "seat_W", "gus_L", "gus_hb", "gus_hm",
          "gus_cut", "cope_top", "cope_bot", "cope_len", "trim_gap", "seat_stiff_t")                       # ≥ 0 (0 = automático)
PLATE_T_MAX = 6.0         # in
WELD_MAX = 1.5            # in
DIM_MAX = 480.0           # in: cualquier dimensión de placa o bloque
SPACING = ("bolt_s", "bolt_g")

LABELS = {"n_bolts": "número de pernos", "n_cols": "columnas de pernos", "rows": "filas de pernos", "cols": "columnas de pernos", "bolt_s": "separación entre filas de pernos",
          "bolt_g": "separación entre columnas de pernos", "plate_t": "espesor de la placa", "weld_size": "cateto de la soldadura", "pl_L": "largo de la placa",
          "pl_W": "ancho de la placa", "gap": "separación del miembro al principal"}


def bolt_db(label) -> float:
    from fractions import Fraction
    try:
        txt = str(label).replace("-", " ").strip()
        return float(sum(Fraction(x) for x in txt.split()))
    except (ValueError, ZeroDivisionError):
        return 0.75


def min_spacing(bolt_size) -> float:
    """Separación mínima entre centros de pernos (in) que acepta el motor: 2.4·d (AISC J3.3 pide 2⅔·d; la diferencia la señala el revisor)."""
    return SEPARATION_FACTOR * bolt_db(bolt_size)


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _fmt(x: float) -> str:
    return f"{x:g}"


# ====================================================================================================== operaciones
def op_problems(op: Operation, only=None) -> list:
    """Mensajes de los campos de la operación fuera de rango.  `only`: nombres de campo a revisar (None = todos los que usa el tipo)."""
    out = []
    names = set(only) if only is not None else None

    def want(k):
        return names is None or k in names

    for k in INT_MIN1:
        if want(k) and hasattr(op, k):
            v = _num(getattr(op, k))
            if v is None or v < 1 or v > N_MAX or abs(v - round(v)) > 1e-9:
                out.append(f"«{k}» ({LABELS[k]}) debe ser un entero entre 1 y {N_MAX}; se recibió {getattr(op, k)!r}.")
    ms = min_spacing(op.bolt_size)
    for k in SPACING:
        if want(k) and hasattr(op, k):
            v = _num(getattr(op, k))
            if v is None or v < ms - 1e-9 or v > 60.0:
                out.append(f"«{k}» ({LABELS[k]}) debe estar entre {ms:.2f} in (2.4·d del perno de {op.bolt_size} in, el mínimo que el motor dibuja) y 60 in; se recibió {getattr(op, k)!r}. "
                           "El dibujo no cambia el valor en silencio: corríjalo.")
    for k in POSITIVE:
        if want(k) and hasattr(op, k):
            v = _num(getattr(op, k))
            hi = PLATE_T_MAX if k in ("plate_t", "cont_t") else WELD_MAX if k == "weld_size" else DIM_MAX
            if v is None or v <= 0 or v > hi:
                what = LABELS.get(k, k)
                out.append(f"«{k}» ({what}) debe ser mayor que 0 y no pasar de {_fmt(hi)} in; se recibió {getattr(op, k)!r}.")
    for k in NONNEG:
        if want(k) and hasattr(op, k):
            v = _num(getattr(op, k))
            if v is None or v < 0 or v > DIM_MAX:
                out.append(f"«{k}» debe estar entre 0 (automático) y {_fmt(DIM_MAX)} in; se recibió {getattr(op, k)!r}.")
    if want("bolt_size") and op.bolt_size not in SHEAR_BOLT_SIZES and op.bolt_size not in ("1/2", "5/8", "3/4", "7/8", "1", "1-1/8", "1-1/4", "1-3/8", "1-1/2"):
        out.append(f"«bolt_size» = «{op.bolt_size}» no es un diámetro de perno del catálogo ({', '.join(SHEAR_BOLT_SIZES)}).")
    return out


def face_problems(op: Operation, elements: list) -> list:
    """La cara pedida debe existir en el elemento padre (si no, la placa o los pernos desaparecen sin aviso)."""
    out = []
    byname = {e["name"]: e for e in elements}
    pairs = []
    if op.kind in (OP_PLATE, OP_BOLTS, OP_ANGLE, OP_HOLE) and op.parent:
        pairs.append((op.parent, op.face, "parent"))
    if op.kind == OP_FILLET:
        pairs += [(t[0], t[1], "weld_to") for t in (op.weld_to or []) if len(t) >= 2 and t[1]]
    for name, face, field_ in pairs:
        e = byname.get(name)
        if e is None:
            out.append(f"«{field_}» = «{name}» no existe; elementos: {list(byname)}.")
        elif face and face not in (e.get("faces") or []):
            out.append(f"La cara «{face}» no existe en «{name}»; caras de «{name}»: {e.get('faces') or []}.")
    return out


# ====================================================================================================== miembros
def member_problems(m: Member, only=None, catalog=True) -> list:
    out = []
    names = set(only) if only is not None else None

    def want(k):
        return names is None or k in names

    if want("gap"):
        v = _num(m.gap)
        if v is None or v < GAP_MIN - 1e-9 or v > GAP_MAX:
            out.append(f"«gap» (separación del miembro «{m.name}» al principal) debe estar entre {_fmt(GAP_MIN)} in (el miembro toca al principal; el motor deja 0.5 in de holgura "
                       f"fija entre el extremo y la cara) y {_fmt(GAP_MAX)} in; se recibió {m.gap!r}. Un valor menor se ignoraba al dibujar.")
    if want("el"):
        v = _num(m.el)
        if v is None or abs(v) > 90.0 + 1e-9:
            out.append(f"«el» (elevación de «{m.name}») debe estar entre −90° y 90°; se recibió {m.el!r}.")
    for k in ("az", "roll"):
        if want(k):
            v = _num(getattr(m, k))
            if v is None or abs(v) > 360.0 + 1e-9:
                out.append(f"«{k}» de «{m.name}» debe estar entre −360° y 360°; se recibió {getattr(m, k)!r}.")
    for k in ("pos", "off", "off2"):
        if want(k):
            v = _num(getattr(m, k))
            if v is None or abs(v) > OFFSET_MAX:
                out.append(f"«{k}» de «{m.name}» debe estar entre −{_fmt(OFFSET_MAX)} y {_fmt(OFFSET_MAX)} in; se recibió {getattr(m, k)!r}.")
    if catalog and want("shape"):
        from ..shapes import CATALOG
        if CATALOG.get(m.shape) is None:
            out.append(f"El perfil «{m.shape}» de «{m.name}» no está en el catálogo (use buscar_perfil).")
    if catalog and want("steel"):
        from .. import materials as M
        if m.steel not in [x.name for x in M.SHAPE_STEELS] and m.steel not in [x.name for x in M.PLATE_STEELS]:
            out.append(f"El acero «{m.steel}» de «{m.name}» no está en el catálogo de materiales.")
    return out


# ====================================================================================================== proyecto completo
def _issue(sev, code, text, parts=()):
    return {"sev": sev, "code": code, "text": text, "parts": [p for p in parts if p], "at": None}


def _has_top_angle(nd, seat) -> bool:
    """¿Hay un ángulo (operación Ángulo) que se apoya en el miembro del asiento o lo toca?  Es el ángulo superior de estabilidad de AISC Parte 10."""
    return any(x.kind == OP_ANGLE and (x.parent == seat.member or seat.member in (x.targets or [])) for x in nd.operations)


def round_member_ops(nd) -> list:
    """Operaciones de cartela cuyo miembro es un tubo redondo (Pipe / HSS circular): el motor no sabe armar la cartela contra ese perfil."""
    from ..shapes import CATALOG
    out = []
    for o in nd.operations:
        if o.kind in GUSSET_OPS:
            m = nd.member_named(o.member)
            shp = CATALOG.get(m.shape) if m is not None else None
            if shp is not None and shp.is_round:
                out.append((o, m))
    return out


def check_project(prj) -> list:
    """Hallazgos del dato guardado (formato de `geocheck.check`): rangos, referencias y avisos de práctica.  Son errores salvo los marcados como aviso."""
    from . import ops as OPS
    from ..shapes import CATALOG
    nd = prj.node
    out = []
    mains = Member(name=nd.main_name, shape=nd.main_shape, steel=nd.main_steel, el=nd.main_el, az=nd.main_az, roll=nd.main_roll)
    for t in member_problems(mains, only=("shape", "steel", "el")):
        out.append(_issue("error", "entrada", t, [nd.main_name]))
    for m in nd.members:
        for t in member_problems(m):
            out.append(_issue("error", "entrada", t, [m.name]))
    try:
        elements = OPS.elements(prj)["elements"]
    except Exception:                                                   # noqa: BLE001  (un modelo roto lo cuenta el ensamble)
        elements = []
    for i, o in enumerate(nd.operations):
        tag = o.name or o.member or o.kind
        for t in op_problems(o):
            out.append(_issue("error", "entrada", f"Operación {i + 1} «{tag}»: {t}", [tag]))
        for t in face_problems(o, elements):
            out.append(_issue("error", "entrada", f"Operación {i + 1} «{tag}»: {t}", [tag]))
        if o.kind == OP_TAB:
            h = float(o.tab_H) if float(o.tab_H) > 0 else (max(int(o.n_bolts), 1) - 1) * float(o.bolt_s) + 2 * 1.25
            if h > TAB_MAX_H:
                out.append(_issue("aviso", "practica", f"Placa simple «{tag}» de {h:.1f} in de altura (más de {TAB_MAX_H:g} in): AISC Parte 10 limita el uso de la placa simple "
                                  "a 12 filas de pernos y su diseño de excentricidad a los casos tabulados; verifique la estabilidad de la placa y considere otra conexión.", [tag]))
        if o.kind == OP_SEAT and not _has_top_angle(nd, o):
            out.append(_issue("aviso", "practica", f"Asiento «{tag}» sin ángulo superior: el asiento de ángulo solo soporta el cortante; AISC Parte 10 pide un ángulo superior "
                              "(o placa) que estabilice el ala de la viga. Agréguelo como operación de ángulo.", [tag]))
    for o, m in round_member_ops(nd):
        out.append(_issue("error", "entrada", f"«{m.name}» es un tubo redondo ({m.shape}): la cartela (atornillada o soldada) no se arma contra tubos redondos; use un perfil "
                          "HSS rectangular, un perfil W o un ángulo.", [m.name]))
    return out
