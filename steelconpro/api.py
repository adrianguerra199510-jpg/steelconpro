# -*- coding: utf-8 -*-
"""API del motor para la aplicacion Electron: funciones que reciben y devuelven JSON (diccionarios), sin Qt.

El libro de un proyecto es una lista de conexiones; cada conexion es el diccionario de `Project` (`dataclasses.asdict`).  La aplicacion guarda el
documento y manda la conexion completa en cada llamada, asi el servidor no guarda estado salvo las cuentas largas (analisis FEM) y la cache de sus
resultados.  `server.py` las expone por HTTP local (POST /api/<funcion>).
"""
from __future__ import annotations
import base64
import hashlib
import copy
import datetime
import json
import math
import os
import shutil
import threading
import time
import traceback
import uuid
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import __version__
from . import materials as M
from . import units as UN
from . import model as MODEL
from .model import Project, new_connection, save_book, load_book
from .shapes import CATALOG
from .conn import assembly as AS, baseplate as BP, solve_conn, module_for
from .conn import specs as SP
from .conn.fem import scene as FS
from .scene3d import Scene, FLOATS


class ApiError(Exception):
    pass


# ================================================================================================== utilidades
def _prj(d) -> Project:
    p = Project.from_json(json.dumps(d))
    if p.ctype != SP.CT_NODE:
        from .conn.baseplate import unify
        p = unify(p)
    return p


def _dump(p: Project) -> dict:
    return json.loads(p.to_json())


def _b64(a) -> str:
    a = np.asarray(a, np.float32)
    return base64.b64encode(a.tobytes()).decode("ascii") if a.size else ""


def _rgb(hexcol):
    return FS._rgb(hexcol)


# ================================================================================================== informacion general
def app_info(_=None) -> dict:
    return {"version": __version__, "name": "SteelConPro"}


def constants(_=None) -> dict:
    """Datos fijos que la interfaz necesita para armar formularios: operaciones, calidades de pernos, textos del miembro principal, unidades y esquema de la placa base."""
    sch = json.load(open(Path(__file__).parent / "data" / "schema_baseplate.json", encoding="utf-8"))
    bolt_steels = [{"name": b.name, "Fnt": b.Fnt, "Fnv": b.Fnv} for b in M.bolt_grades()]
    return {
        "version": __version__,
        "ops": {"kinds": SP.OPERATIONS, "groups": SP.OP_GROUPS, "connection": list(SP.CONNECTION_OPS), "base": SP.OP_BASE},
        "op": {"TAB": SP.OP_TAB, "DANG": SP.OP_DANG, "SEAT": SP.OP_SEAT, "EP_FLUSH": SP.OP_EP_FLUSH, "EP_EXT": SP.OP_EP_EXT, "WELD": SP.OP_WELD, "SPLICE": SP.OP_SPLICE, "GUSSET": SP.OP_GUSSET,
               "GUSSET_W": SP.OP_GUSSET_W, "COPE": SP.OP_COPE, "CONT": SP.OP_CONT, "BASE": SP.OP_BASE, "PLATE": SP.OP_PLATE, "BOLTS": SP.OP_BOLTS, "FILLET": SP.OP_FILLET, "CUT": SP.OP_CUT, "HOLE": SP.OP_HOLE, "ANGLE": SP.OP_ANGLE, "TRIM": SP.OP_TRIM, "WORKPLANE": SP.OP_WORKPLANE, "BLOCK": SP.OP_BLOCK, "ALIGN": SP.OP_ALIGN},
        "orients": SP.PLATE_ORIENTS, "shapes": SP.PLATE_SHAPES, "attaches": SP.ATTACHES, "faces_i": SP.FACES_I, "faces_box": SP.FACES_BOX,
        "end_labels": SP.END_LABELS,
        "bolt_sizes": SP.SHEAR_BOLT_SIZES, "bolt_grades": [b["name"] for b in bolt_steels],
        "units": {"len": UN.LEN_UNITS, "force": UN.FORCE_UNITS, "stress": UN.STRESS_UNITS, "moment": UN.MOMENT_UNITS,
                  "sets": {k: list(v) for k, v in UN.DEFAULT_SETS.items()}},
        "steels": [{"name": m.name, "Fy": m.Fy, "Fu": m.Fu} for m in M.SHAPE_STEELS],
        "plate_steels": [{"name": m.name, "Fy": m.Fy, "Fu": m.Fu} for m in M.PLATE_STEELS],
        "electrodes": [{"name": m.name, "FEXX": m.FEXX} for m in M.ELECTRODES],
        "schema_baseplate": sch,
        "roles": SP.PLATE_ROLES, "openings": SP.OPENINGS, "weld_types": SP.WELD_TYPES, "weld_sides": SP.WELD_SIDES, "load_at": SP.LOAD_AT, "base_colwelds": SP.BASE_COLWELD, "weld_modes": SP.WELD_MODES, "hole_shapes": SP.HOLE_SHAPES,
        "trim_modes": SP.TRIM_MODES, "tab_modes": SP.TAB_MODES, "beam_conns": SP.BEAM_CONNS, "faces_angle": SP.FACES_ANGLE, "faces_block": SP.FACES_BLOCK,
        "fea": {"mesh_modes": MODEL.MESH3D_MODES, "weld_models": MODEL.WELD_MODELS, "weld_criteria": MODEL.WELD_CRITERIA},
        "seismic": {"systems": list(MODEL.SEIS_SYSTEMS), "sdc": list(MODEL.SDC_LIST), "omega0": _omega0(),
                    "service_kinds": ["D", "L", "S", "QEx", "QEy"], "combo_kinds": list(MODEL.COMBO_KINDS)},
    }


def _omega0():
    from . import seismic as SE
    return dict(SE.OMEGA0_DEFAULT)


# ================================================================================================== libros (archivos .scp)
def book_new(_=None) -> dict:
    p = new_connection()
    p.date = datetime.date.today().isoformat()
    p.element = "CN-01"
    return {"connections": [_dump(p)]}


def typologies(args=None) -> dict:
    """Tipologías de nudo para el diálogo de «Nueva conexión»: [{id, name, fields}].  Las plantillas fijas (T.FIXED, p. ej. el pórtico especial DG4) no van en
    ese diálogo sino como proyecto favorito del inicio; `all` las incluye (Claude Desktop)."""
    from .conn import typologies as T
    every = bool((args or {}).get("all"))
    return {"types": [{"id": k, "name": n, "fields": T.schema(k)} for k, n in T.TYPES if every or k not in T.FIXED]}


def _apply_typology(p, args):
    kind = args.get("typology") or ""
    if not kind:
        return
    from .conn import typologies as T
    p.node = T.build_nodo(kind, args.get("params") or {})
    if kind == "smf":                                                # altura del piso: cortante de la columna en la zona del panel (AISC 341 E3.6e)
        try:
            p.seis.H = float((args.get("params") or {}).get("H") or p.seis.H)
        except (TypeError, ValueError):
            pass
    if kind == "base":
        p.combo_list()
        p.apply_combo(0)


def connection_new(args=None) -> dict:
    args = args or {}
    p = new_connection()
    p.date = datetime.date.today().isoformat()
    for k in ("name", "u_len", "u_force", "u_stress", "u_moment"):
        if k in args:
            setattr(p, k, args[k])
    p.element = args.get("element") or f"CN-{int(args.get('n', 1)):02d}"
    _apply_typology(p, args)
    return _dump(p)


def book_load(args) -> dict:
    path = args["path"]
    book = load_book(path)
    from .model import LAST_SKIPPED
    return {"path": path, "connections": [_dump(p) for p in book], "skipped": [list(x) for x in LAST_SKIPPED]}


def book_save(args) -> dict:
    path = args["path"]
    book = [_prj(c) for c in args["connections"]]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    save_book(path, book)
    return {"path": path}


def normalize(args) -> dict:
    """Aplica las restricciones entre datos de la conexion; devuelve la conexion y los cambios hechos."""
    p = _prj(args["connection"])
    changes = p.normalize()
    return {"connection": _dump(p), "changes": changes}


# ================================================================================================== modelo de la conexion
def op_defaults(args) -> dict:
    from .conn import ops as OPS
    return OPS.defaults(args["kind"], args.get("role", ""))


def plate_edges(args) -> dict:
    """Bordes elegibles de la placa de una operacion (para elegir donde se suelda): [{index, length}]."""
    from .conn import plates as PL
    p = _prj(args["connection"])
    op = p.node.operations[int(args["index"])]
    try:                                                              # contorno ya recortado y con sus aberturas (los bordes que usan las soldaduras)
        geo = ((AS.build_model(p).elems or {}).get(op.name) or {}).get("geo")
        if geo is not None:
            return {"edges": PL.edge_lengths_geo(geo)}
    except Exception:
        pass
    return {"edges": PL.edge_lengths(op)}


def convert_connection(args) -> dict:
    """Convierte la conexión de un miembro (placa extrema) en operaciones generales editables.  Devuelve la conexión y los avisos."""
    from .conn import ops as OPS
    p = _prj(args["connection"])
    try:
        r = OPS.convert_to_pieces(p, args["member"])
    except ValueError as e:
        raise ApiError(str(e))
    return {"connection": _dump(p), "created": r["created"], "notes": r["notes"]}


def add_operation(args) -> dict:
    """Agrega una operacion a la conexion con sus valores tipicos (`params` los cambia).  Devuelve la conexion y el indice de la operacion nueva."""
    from .conn import ops as OPS
    p = _prj(args["connection"])
    o = OPS.add_operation(p.node, args["kind"], **(args.get("params") or {}))
    return {"connection": _dump(p), "index": next(i for i, x in enumerate(p.node.operations) if x is o), "name": o.name}


def delete_operation(args) -> dict:
    """Quita una operacion y, en cascada, las que dependen del elemento que crea (por ejemplo, una placa que rigidiza otra)."""
    from .conn import ops as OPS
    p = _prj(args["connection"])
    removed = OPS.delete_operation(p.node, int(args["index"]))
    return {"connection": _dump(p), "removed": [{"kind": o.kind, "name": o.name} for o in removed]}


def dependents(args) -> dict:
    p = _prj(args["connection"])
    nd = p.node
    return {"operations": nd.dependents(args["name"])}


def designate_main(args) -> dict:
    p = _prj(args["connection"])
    notes = AS.set_main(p.node, args["name"])
    return {"connection": _dump(p), "notes": notes}


def new_member(args) -> dict:
    from .conn import presets
    p = _prj(args["connection"])
    m = presets.new_member(p.node)
    return {"member": asdict(m)}


def nodal(args) -> dict:
    """Analisis nodal: equilibrio del nudo por caso de carga (acciones de los miembros, reaccion del principal) y las cargas que recibe la placa base."""
    from .conn import nodal as NOD
    p = _prj(args["connection"])
    return NOD.analysis(p, p.node)


def _geometry(p) -> dict:
    from .conn import geocheck as GC, validate as VAL
    pre = VAL.check_project(p)                                       # datos de entrada fuera de rango, caras inexistentes, avisos de práctica
    try:
        mdl = AS.build_model(p)
    except Exception as e:                                           # noqa: BLE001  (con datos inválidos el armado puede fallar: se informa junto con ellos)
        if not any(x["sev"] == "error" for x in pre):
            raise
        issues = pre + [{"sev": "error", "code": "entrada", "text": f"No se pudo armar el modelo con estos datos ({type(e).__name__}: {e}).", "parts": [], "at": None}]
        for x in issues:
            x["owners"] = []
        return {"issues": issues, "notes": [], **GC.summary(issues)}
    issues = pre + GC.check(mdl)
    for n in mdl.notes:                                              # cartela sobre la tuerca de un ancla: aviso del revisor
        if "tuerca" in n and "placa base" in n:
            issues.append({"sev": "aviso", "code": "ancla", "text": n, "parts": [n.split(" cae ")[0]], "at": None})
    order = {"error": 0, "aviso": 1}
    issues.sort(key=lambda e: (order.get(e["sev"], 2), e["code"]))
    owners = {part.name: getattr(part, "owner", "") for part in mdl.parts}
    for e in issues:
        e["owners"] = sorted({owners.get(n, "") for n in e["parts"]} - {""})
    return {"issues": issues, "notes": list(mdl.notes), **GC.summary(issues)}


def geometry_check(args) -> dict:
    """Revisión automática de la geometría del modelo armado: piezas que se cruzan, cordones que no tocan a sus piezas, pernos fuera de pieza o con agarre
    incompleto, piezas sueltas y prismas degenerados.  -> {issues: [{sev, code, text, parts, at, owners}], errors, warnings, ok, notes}"""
    return _geometry(_prj(args["connection"]))


def element_info(args) -> dict:
    """Elementos de la conexion a los que se puede hacer referencia (para elegir en los dialogos): miembros, placas de operaciones y caras."""
    from .conn import ops as OPS
    p = _prj(args["connection"])
    return OPS.elements(p)


def section_info(args) -> dict:
    s = CATALOG.get(args["label"])
    if s is None:
        raise ApiError(f"Perfil desconocido: {args['label']}")
    return _shape_json(s, full=True)


def _shape_json(s, full=False):
    d = {"label": s.label, "family": s.family, "kind": s.kind, "d": s.d, "bf": s.bf, "tf": s.tf, "tw": s.tw, "hollow": s.is_hollow, "round": s.is_round,
         "source": s.source}
    if full:
        d.update({"A": s.A, "Ix": s.Ix, "Iy": s.Iy, "Zx": s.Zx, "Zy": s.Zy, "Sx": s.Sx, "Sy": s.Sy, "rects": s.rects(), "pieces": s.pieces() if s.kind == "GEN" else None})
    return d


def catalog_families(args=None) -> dict:
    free = bool((args or {}).get("free", True))
    fams = CATALOG.families(free=free)
    return {"families": [{"id": f, "label": f} for f in fams]}


def catalog_shapes(args) -> dict:
    labs = CATALOG.by_family(args["family"]) if args.get("family") else CATALOG.all_labels() if hasattr(CATALOG, "all_labels") else []
    q = (args.get("q") or "").strip().lower()
    out = []
    for lab in labs:
        if q and q not in lab.lower():
            continue
        s = CATALOG.get(lab)
        if s is not None:
            out.append(_shape_json(s))
        if len(out) >= int(args.get("limit", 400)):
            break
    return {"shapes": out}


def catalog_search(args) -> dict:
    """Busca un perfil por texto en todas las familias."""
    q = (args.get("q") or "").strip().lower()
    out = []
    for fam in CATALOG.families(free=True):
        for lab in CATALOG.by_family(fam):
            if q in lab.lower():
                s = CATALOG.get(lab)
                out.append(_shape_json(s))
                if len(out) >= int(args.get("limit", 60)):
                    return {"shapes": out}
    return {"shapes": out}


# ================================================================================================== geometria 3D para el visor
def _faces_scene(faces, rgb, alpha, edges=True, group="g"):
    sc = Scene()
    sc.group = group
    sc.add_faces(faces, rgb, alpha, edges=edges)
    return sc


def _scene_to_json(sc, name, kind, extra=None):
    """Arreglos (x y z nx ny nz r g b a) de una escena de una pieza: triangulos opacos y translucidos y lineas de aristas (float32 en base64)."""
    def cat(lst):
        return np.concatenate(lst).astype(np.float32) if lst else np.zeros((0, FLOATS), np.float32)
    d = {"name": name, "kind": kind, "o": _b64(cat(sc.opaque)), "t": _b64(cat(sc.trans)), "l": _b64(cat(sc.lines))}
    if extra:
        d.update(extra)
    return d


WELD_COLORS = {"filete": "#c00000", "cjp": "#7a1f1f", "pjp": "#e4572e"}
WELD_LABELS = {"filete": "Soldadura", "cjp": "Soldadura CJP", "pjp": "Soldadura PJP"}


def _weld_kind(w) -> str:
    """'filete' | 'cjp' | 'pjp' (el tipo lo pone la operacion en `Weld.kind`, que no es un campo del dataclass)."""
    k = str(getattr(w, "kind", "") or "")
    return "cjp" if k.startswith("CJP") else "pjp" if k.startswith("PJP") else "filete"


def mesh(args) -> dict:
    """Modelo 3D de la conexion: una malla por pieza (miembros, placas, angulos), los pernos, las soldaduras y la placa base, mas etiquetas y cotas."""
    p = _prj(args["connection"])
    mdl = AS.build_model(p)
    parts, pts = [], []
    for part in mdl.parts:
        faces = []
        for pr in part.prisms:
            faces += [[tuple(map(float, q)) for q in f] for f in pr.faces()]
        pts += [q for f in faces for q in f]
        sc = _faces_scene(faces, _rgb(FS.COLORS.get(part.kind, FS.COLORS["other"])), 1.0 if part.kind != "support" else 0.55)
        parts.append(_scene_to_json(sc, part.name, part.kind, {"label": part.label, "owner": getattr(part, "owner", ""), "closed": True}))
    for w in mdl.welds:
        pr = FS.weld_prism(w)
        faces = [[tuple(map(float, q)) for q in f] for f in pr.faces()]
        wk = _weld_kind(w)
        sc = _faces_scene(faces, _rgb(WELD_COLORS[wk]), 1.0, edges=False)
        parts.append(_scene_to_json(sc, w.name or "Soldadura", "weld", {"label": WELD_LABELS[wk], "closed": True, "wkind": wk}))
    shank, head = [], []
    for b in mdl.bolts:
        f = FS._bolt_faces(b)
        shank += [[tuple(map(float, q)) for q in fc] for fc in f["shank"]]
        head += [[tuple(map(float, q)) for q in fc] for fc in f["head"]]
    if shank or head:
        sc = Scene()
        sc.add_faces(shank, _rgb("#2f4b7c"), 1.0, edges=False)
        sc.add_faces(head, _rgb("#44546a"), 1.0, edges=True)
        parts.append(_scene_to_json(sc, "Pernos", "bolt", {"label": f"{len(mdl.bolts)} pernos", "closed": True}))
    plane_labels = []
    for part in mdl.parts:                                        # volúmenes restados (Part.cuts): fantasmas translúcidos para ver qué se quita
        for k, ct in enumerate(getattr(part, "cuts", None) or []):
            cf = [[tuple(map(float, q)) for q in f] for f in ct.faces()]
            if cf:
                sc = _faces_scene(cf, _rgb("#c2185b"), 0.28, edges=True)
                parts.append(_scene_to_json(sc, f"{part.name}·resta{k + 1}", "cut", {"label": f"Volumen restado de {part.name}", "owner": getattr(part, "owner", ""), "closed": True}))
    for tag, faces, color, alpha in mdl.extra:
        fl = [[tuple(map(float, q)) for q in f] for f in faces]
        pts += [q for f in fl for q in f]
        sc = _faces_scene(fl, _rgb(color), alpha, edges=tag != "conc")
        if tag.startswith("plane:"):
            for f in fl:                                          # contorno azul marcado y nombre del plano: se distingue de las piezas (translúcido, sin espesor)
                if len(f) >= 3:
                    sc.add_polyline(list(f) + [f[0]], (0.1, 0.45, 0.85), 1.0)
                    c = np.mean(np.asarray(f, float), axis=0)
                    plane_labels.append({"pos": list(map(float, c)), "text": "Plano " + tag.split(":", 1)[1]})
            parts.append(_scene_to_json(sc, tag.split(":", 1)[1], "plane", {"label": "Plano de trabajo " + tag.split(":", 1)[1], "owner": ""}))
        else:
            parts.append(_scene_to_json(sc, f"Placa base · {tag}", "base_" + tag, {"label": "Placa base", "owner": "op:base", "closed": True}))
    P = np.asarray(pts, float).reshape(-1, 3)
    lo, hi = (P.min(axis=0).tolist(), P.max(axis=0).tolist()) if len(P) else ([0, 0, 0], [1, 1, 1])
    dims = [{"a": list(map(float, a)), "b": list(map(float, b)), "off": list(map(float, off)),
             "value": float(val) if not isinstance(val, str) else val, "views": list(views)} for a, b, off, val, views in mdl.dims]
    labels = [{"pos": list(map(float, pos)), "text": text} for pos, text in mdl.tags] + plane_labels
    return {"parts": parts, "dims": dims, "labels": labels, "notes": mdl.notes, "bounds": [lo, hi], "unit": "in", "wire": getattr(mdl, "wire", None) or None}


def thumbnail(args) -> dict:
    """Imagen PNG (base64) de la primera conexion para las tarjetas del inicio."""
    import io
    p = _prj(args["connection"])
    w, h = int(args.get("w", 360)), int(args.get("h", 240))
    mdl = AS.build_model(p)
    sc = FS.scene_model(mdl, loads=False, tags=False)
    im = FS.render_scene_image(sc, 24.0, 50.0, (w, h), ss=2, margin=0.05)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return {"png": base64.b64encode(buf.getvalue()).decode("ascii")}


# ================================================================================================== verificacion
NODE_FEM: dict = {}             # (firma del nudo, caso) -> FemResult del analisis FEM solido del nudo (desactivado: el analisis es el modelo de placas)
FEM_CACHE: dict = {}            # firma del proyecto de la placa base de una combinacion -> (Fem3D, resultado crudo)
JOBS: dict = {}


def _fem_map(prj: Project) -> dict:
    if prj.node.base_op() is None:
        return {}
    bp = BP.derive(prj, prj.node)
    out = {}
    for i in range(len(bp.combo_list())):
        q = bp.with_combo(i)
        e = FEM_CACHE.get(q.sig3d())
        if e is not None:
            out[i] = e[0]
    return out


CATEGORIES = ["Miembros", "Placas", "Pernos", "Soldaduras", "Anclajes y concreto", "Otras"]
_CAT_START = [("anclaje", 4), ("llave", 4), ("aplastamiento del concreto", 4), ("perno", 2), ("separacion", 2), ("distancia", 2), ("detallado", 2),
              ("soldadura", 3), ("cateto", 3), ("tamano", 3), ("metal base", 3), ("placa", 1), ("angulo", 1), ("cartela", 1), ("espesor", 1),
              ("rigidizador", 1), ("asiento", 1), ("alma", 0), ("zona del panel", 0), ("seccion", 0), ("miembro", 0), ("perfil", 0), ("pandeo", 0), ("viga", 0), ("columna", 0),
              ("ala", 0)]
_CAT_HAS = [("perno", 2), ("soldad", 3), ("filete", 3), ("anclaj", 4), ("concreto", 4), ("placa", 1), ("angulo", 1), ("cartela", 1), ("viga", 0),
            ("columna", 0), ("alma", 0), ("miembro", 0)]


def _categorize(ch):
    """Categoria (Miembros, Placas, Pernos, Soldaduras, Anclajes y concreto, Otras) y componente de una verificacion de formulas cerradas: la
    categoria sale del titulo (lo que se verifica) y el componente es la operacion que la produce."""
    import re
    import unicodedata
    if getattr(ch, "cat", ""):
        return
    t = re.sub(r"^\[[^\]]*\]\s*", "", ch.title or "")
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
    cat = None
    for k, i in _CAT_START:
        if t.startswith(k):
            cat = CATEGORIES[i]
            break
    if cat is None:
        cat = next((CATEGORIES[i] for k, i in _CAT_HAS if k in t), "Otras")
    ch.cat, ch.comp, ch.src = cat, getattr(ch, "group", "") or "Otras verificaciones", "formula"


def _check_json(us, ch):
    from . import report
    dv, cv, ul = report.ck_vals(us, ch)
    return {"key": ch.key, "title": ch.title, "group": getattr(ch, "group", ""), "demand": dv, "capacity": cv, "unit": ul, "ratio": ch.ratio, "ok": ch.ok,
            "skip": ch.skip, "ref": ch.ref, "note": ch.note, "cat": getattr(ch, "cat", ""), "comp": getattr(ch, "comp", ""), "src": getattr(ch, "src", "")}


def _node_sig(p: Project) -> str:
    """Firma de lo que define el analisis FEM del nudo: miembros, operaciones, cargas y opciones del FEM (no el nombre ni las unidades)."""
    d = {"node": asdict(p.node), "fea": {k: v for k, v in asdict(p.fea).items() if k in ("plastic", "plastic_limit", "mesh3d", "mesh3d_mode", "weld_peak_factor", "ccx_path", "contacts", "weld_model", "weld_criterion", "weld_plastic_limit", "weld_mesh")}}
    if p.node.base_op() is not None:                                    # la placa base (con su concreto y anclajes) está en el modelo FEM
        d["base"] = {k: asdict(getattr(p, k)) for k in ("plate", "bolts", "stiff", "lug", "conc", "section", "welds") if hasattr(p, k)}
    return hashlib.md5(json.dumps(d, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _node_fem(p: Project) -> dict:
    """{caso: (ShellResult, ShellCase)} vigentes del analisis del modelo de placas del nudo."""
    sig = _node_sig(p)
    return {i: v for (sg, i), v in NODE_SHELL.items() if sg == sig}


def _members_of(p: Project):
    return [p.node.main_name] + [m.name for m in p.node.members]


def _fem_node_checks(p: Project):
    """Verificaciones de los componentes (miembros, placas, pernos, soldaduras, anclajes) con los resultados del modelo de placas: por
    componente se conserva la verificacion del caso de carga que gobierna."""
    from .conn import nodal as NOD
    from .conn.fem import shellchecks as SCK
    names = [c for c, _l in NOD.cases_of(p.node)]
    best, warns = {}, []
    res = _node_fem(p)
    for i, (R, case) in sorted(res.items()):
        nm = names[i] if i < len(names) else f"Caso {i + 1}"
        for c in SCK.checks(R, case, case.mdl, _members_of(p), p.units()):
            if c.key not in best or c.ratio > best[c.key][0].ratio:
                best[c.key] = (c, nm)
        for n in R.notes + ([R.msg] if R.msg else []):
            w = f"Análisis de placas ({nm}): {n}"
            if w not in warns:
                warns.append(w)
    out = []
    multi = len(res) > 1
    for c, nm in best.values():
        if multi:
            c.note = (c.note + "; " if c.note else "") + f"caso {nm}"
        c.group = f"FEM — {c.comp}"
        out.append(c)
    return out, warns


def _geo_summary(p) -> dict:
    try:
        g = _geometry(p)
        return {"errors": g["errors"], "warnings": g["warnings"], "ok": g["ok"]}
    except Exception as e:                                             # la revisión no debe impedir el cálculo
        return {"errors": 0, "warnings": 0, "ok": True, "failed": str(e)}


def verify(args) -> dict:
    p = _prj(args["connection"])
    R = solve_conn(p, fem_map=_fem_map(p))
    fc, fw = _fem_node_checks(p)
    for c in fc:
        c.src = "fem"
    R.checks += fc
    R.warnings += fw
    for c in R.checks:
        _categorize(c)
    us = p.units()
    nd = p.node
    gov = R.governing
    ops = []
    for i, o in enumerate(nd.operations):
        ops.append({"index": i, "kind": o.kind, "member": o.member, "name": o.name})
    return {
        "ok": bool(R.ok), "max_ratio": R.max_ratio, "governing": gov.title if gov else "",
        "checks": [_check_json(us, c) for c in R.checks], "warnings": list(R.warnings), "combos": list(R.combo_rows or []), "combo_gov": R.combo_gov,
        "memory": R.rec.to_html() if R.rec is not None else "", "operations": ops, "has_fem": bool(_fem_map(p)),
        "node_fem": sorted(_node_fem(p)), "geometry": _geo_summary(p), "categories": CATEGORIES,
    }


# ================================================================================================== analisis FEM de la placa base (trabajos largos)
def fem_start(args) -> dict:
    from . import mesh3d
    from .rep3d import make_fem
    p = _prj(args["connection"])
    if p.node.base_op() is None:
        raise ApiError("La conexion no tiene la operacion de placa base.")
    bp = BP.derive(p, p.node)
    todo = []
    for i in range(len(bp.combo_list())):
        q = bp.with_combo(i)
        if q.sig3d() not in FEM_CACHE:
            todo.append((i, bp.combos[i].name, q))
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "state": "running", "messages": [], "done": False, "error": "", "total": len(todo), "finished": 0, "cancel": None}
    JOBS[jid] = job
    if not todo:
        job.update(state="done", done=True)
        return {"job": jid}
    from .mesh3d import CancelToken
    tok = CancelToken()
    job["cancel"] = tok
    folder_base = Path(args.get("folder") or os.path.join(os.path.expanduser("~"), "SteelConPro", "fem"))
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    def run():
        try:
            for k, (i, name, q) in enumerate(todo):
                pre = f"Combinacion {k + 1} de {len(todo)}: {name}\n" if len(todo) > 1 else ""
                res, msg = mesh3d.full_3d(q, str(folder_base / f"{p.element or 'placa'}_{stamp}" / f"comb{i + 1}"), "modelo3d",
                                          progress=lambda m, pre=pre: job["messages"].append(pre + m), cancel=tok)
                if res is None:
                    job.update(state="cancelled" if str(msg).startswith(mesh3d.CANCELADO) else "error", error=str(msg), done=True)
                    return
                fem = make_fem(q, res)
                fem.sig = q.sig3d()
                FEM_CACHE[q.sig3d()] = (fem, res)
                job["finished"] = k + 1
            job.update(state="done", done=True)
        except Exception as e:                                                  # noqa: BLE001
            job.update(state="error", error=f"{type(e).__name__}: {e}", done=True)
            job["trace"] = traceback.format_exc()

    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


NODE_SHELL: dict = {}           # (firma del nudo, caso) -> (ShellResult, ShellCase) del analisis del modelo de placas


def _shell_mesh(p, mdl, folder, tok, say, f=1.0):
    """Malla de placas del modelo (Gmsh en proceso hijo).  -> (job dict, ShellMesh, ruta npz, notas) o (None, mensaje)."""
    from . import mesh3d
    from .conn.fem import shellmesh as SM
    plates, notes = SM.build_plates(mdl)
    params = SM.shell_params(p.fea, mdl, f)
    jf = Path(folder) / "placas_job.json"
    npz = Path(folder) / "placas_malla.npz"
    if npz.exists():
        npz.unlink()
    SM.write_job(plates, params, str(jf))
    say("Mallando las placas con Gmsh ...")
    rc, out, state = mesh3d._run_proc(mesh3d._self_cmd() + ["--meshs", str(jf), str(npz)], tok, 300)
    if state == "cancelado":
        return None, mesh3d.CANCELADO
    if not npz.exists():
        return None, "Gmsh no generó la malla de placas.\n\n" + str(out)[-2000:]
    return (json.loads(jf.read_text(encoding="utf-8")), SM.ShellMesh(str(npz)), str(npz), list(notes)), ""


def fem_node_start(args) -> dict:
    """Analisis del modelo de placas del nudo (CalculiX) para cada caso de carga (o los de `cases`): malla una vez y resuelve cada caso."""
    from .conn import nodal as NOD
    from .conn.fem import shellccx as SC, shellpost as SPo
    from . import mesh3d
    p = _prj(args["connection"])
    cases = NOD.cases_of(p.node)
    if not cases:
        raise ApiError("El nudo no tiene casos de carga: agréguelos en «Cargas» (el análisis aplica las cargas del análisis nodal).")
    sig = _node_sig(p)
    want = [int(i) for i in args.get("cases", range(len(cases))) if 0 <= int(i) < len(cases)]
    todo = [i for i in want if (sig, i) not in NODE_SHELL or args.get("force")]
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "state": "running", "messages": [], "done": False, "error": "", "total": len(todo), "finished": 0, "cancel": None}
    JOBS[jid] = job
    if not todo:
        job.update(state="done", done=True)
        return {"job": jid}
    tok = mesh3d.CancelToken()
    job["cancel"] = tok
    base = Path(args.get("folder") or os.path.join(os.path.expanduser("~"), "SteelConPro", "fem"))
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = base / f"{p.element or 'nudo'}_{stamp}"
    members = _members_of(p)

    def run():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            say = lambda m: job["messages"].append(m)                                           # noqa: E731
            say("Armando el modelo de placas ...")
            mdl0 = AS.build_model(p, {"case": todo[0]})
            got, err = _shell_mesh(p, mdl0, folder, tok, say)
            if got is None:
                job.update(state="cancelled" if err == mesh3d.CANCELADO else "error", error=err, done=True)
                return
            jd, sm, npz, mnotes = got
            for k, i in enumerate(todo):
                pre = f"Caso {k + 1} de {len(todo)}: {cases[i][0]}\n" if len(todo) > 1 else ""
                mdl = mdl0 if i == todo[0] else AS.build_model(p, {"case": i})
                case = SC.ShellCase(mdl, sm, jd, {"phi_y": 0.9})
                ok, msg, info = SC.solve(case, str(folder / f"caso{i + 1}"), "placas", getattr(p.fea, "ccx_path", ""), tok,
                                         lambda m, pre=pre: say(pre + m), plastic=bool(getattr(p.fea, "plastic", True)))
                if not ok:
                    job.update(state="cancelled" if msg == mesh3d.CANCELADO else "error", error=msg, done=True)
                    return
                say(pre + "Leyendo resultados ...")
                R = SPo.postprocess(case, info, members, cases[i][0])
                R.msg, R.folder, R.sig = msg, str(folder), sig
                R.notes = list(dict.fromkeys(R.notes + mnotes))
                NODE_SHELL[(sig, i)] = (R, case)
                NODE_MESH[(sig, i)] = {"npz": npz, "model": mdl, "notes": list(mdl.notes) + mnotes}
                job["finished"] = k + 1
            job.update(state="done", done=True)
        except Exception as e:                                                  # noqa: BLE001
            job.update(state="error", error=f"{type(e).__name__}: {e}", done=True)
            job["trace"] = traceback.format_exc()

    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


NODE_MESH = {}                                                      # (firma, caso) -> {"npz": ruta, "stats": {...}}: mallas del nudo ya generadas


def fem_mesh_start(args) -> dict:
    """Genera solo la malla (Gmsh) del nudo para un caso de carga, para verla en el visor antes de resolver."""
    from .conn.fem import driver
    from .conn import nodal as NOD
    p = _prj(args["connection"])
    i = int(args.get("case", 0))
    sig = _node_sig(p)
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "state": "running", "messages": [], "done": False, "error": "", "cancel": None}
    JOBS[jid] = job
    if (sig, i) in NODE_MESH and not args.get("force") and Path(NODE_MESH[(sig, i)]["npz"]).exists():
        job.update(state="done", done=True)
        return {"job": jid}
    if not NOD.cases_of(p.node):
        raise ApiError("El nudo no tiene casos de carga: agregue al menos uno en «Cargas» (el modelo FEM lleva apoyos y cargas).")
    from .mesh3d import CancelToken
    from . import mesh3d
    tok = CancelToken()
    job["cancel"] = tok
    base = Path(args.get("folder") or os.path.join(os.path.expanduser("~"), "SteelConPro", "fem"))
    folder = base / f"{p.element or 'nudo'}_malla" / f"caso{i + 1}"

    def run():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            job["messages"].append("1/3  Armando el modelo 3D ...")
            fea = p.fea
            f = float(args.get("coarsen", 1.0))
            mdl = AS.build_model(p, {"case": i})
            from .conn.fem import shellmesh as SM
            job["messages"].append("2/3  Reduciendo cada pieza a su placa (superficie media) ...")
            plates, notes = SM.build_plates(mdl)
            params = SM.shell_params(fea, mdl, f)
            jf = folder / "placas_job.json"
            npz = folder / "placas_malla.npz"
            if npz.exists():
                npz.unlink()
            SM.write_job(plates, params, str(jf))
            job["messages"].append("3/3  Mallando las placas con Gmsh ...")
            rc, out, state = mesh3d._run_proc(mesh3d._self_cmd() + ["--meshs", str(jf), str(npz)], tok, 300)
            if state == "cancelado":
                job.update(state="cancelled", error=mesh3d.CANCELADO, done=True)
                return
            if not npz.exists():
                job.update(state="error", error="Gmsh no genero la malla de placas.\n\n" + str(out)[-2000:], done=True)
                return
            NODE_MESH[(sig, i)] = {"npz": str(npz), "model": mdl, "notes": list(mdl.notes) + list(notes)}
            job.update(state="done", done=True)
        except Exception as e:                                                  # noqa: BLE001
            job.update(state="error", error=f"{type(e).__name__}: {e}", done=True)
            job["trace"] = traceback.format_exc()

    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def fem_mesh_scene(args) -> dict:
    """Escena de la malla de placas (cascarones) del modelo para el visor: cada placa con sus elementos y aristas."""
    from .conn.fem.model3d import COLORS
    from .conn.fem.shellmesh import ShellMesh
    from .scene3d import Scene
    p = _prj(args["connection"])
    i = int(args.get("case", 0))
    ent = NODE_MESH.get((_node_sig(p), i))
    if ent is None or not Path(ent["npz"]).exists():
        raise ApiError("No hay una malla vigente de ese caso: genérela primero (los cambios en el nudo o en las opciones la invalidan).")
    sm = ShellMesh(ent["npz"])
    mdl = ent["model"]
    kinds = {pt.name: pt.kind for pt in mdl.parts}
    only = args.get("part", "all")
    sc = Scene()
    pts, stats, total_e = [], {}, 0
    for k, part in enumerate(sm.parts):
        n_el = len(sm.tri[k]) + len(sm.quad[k])
        total_e += n_el
        st = stats.setdefault(part, {"id": part, "label": part, "elements": 0})
        st["elements"] += n_el
        if only != "all" and part != only:
            continue
        faces = sm.polygons(k)
        if not faces:
            continue
        pts += [q for fc in faces for q in fc]
        sc.group = "mesh_" + part
        sc.add_faces(faces, FS._rgb(COLORS.get(kinds.get(part, "other"), COLORS["other"])), 1.0, edges=True, all_edges=True)
    sc.group = "other"
    sc.pts = pts
    d = {"parts": [_scene_to_json(sc, "Malla", "fem")], "message": ""}
    P = np.asarray(pts, float).reshape(-1, 3) if pts else np.zeros((1, 3))
    d["bounds"] = [P.min(axis=0).tolist(), P.max(axis=0).tolist()]
    d["mesh"] = {"nodes": int(len(sm.node_ids)), "elements": total_e, "parts": list(stats.values()), "shells": True}
    d["parts_list"] = [{"id": "all", "label": "Todo el conjunto"}] + [{"id": k["id"], "label": f"{k['label']} ({k['elements']:,} elem.)"} for k in stats.values()]
    return d


def fem_node_scene(args) -> dict:
    """Escena de resultados del modelo de placas para el visor: campo por elemento (von Mises en las caras, deformacion plastica o desplazamiento),
    sobre la deformada (`scale` = factor; < 0 = automatico)."""
    from .conn.fem import shellpost as SPo
    p = _prj(args["connection"])
    i = int(args.get("case", 0))
    ent = NODE_SHELL.get((_node_sig(p), i))
    if ent is None:
        raise ApiError("No hay un análisis vigente de ese caso: calcule primero (los cambios en el nudo lo invalidan).")
    R, _case = ent
    us = p.units()
    scale = float(args.get("scale", -1.0))
    if scale < 0:
        scale = SPo.auto_scale(R)
    field = args.get("field", "vm")
    if field not in [k for k, _l in SPo.FIELDS]:
        field = "vm"
    sc = SPo.scene(R, us, field=field, scale=scale, part=args.get("part", "all"))
    d = {"parts": [_scene_to_json(sc, "Resultados", "fem")], "message": sc.message}
    cb = sc.cbar
    if cb is not None:
        d["cbar"] = {"colors": np.asarray(cb["colors"], float).tolist(), "vmin": float(cb["vmin"]), "vmax": float(cb["vmax"]), "title": sc.title, "note": ""}
    P = np.asarray(sc.pts, float).reshape(-1, 3) if len(sc.pts) else np.zeros((1, 3))
    d["bounds"] = [P.min(axis=0).tolist(), P.max(axis=0).tolist()]
    d["summary"] = {"nodes": int(R.n_nodes), "elems": int(R.n_elems), "umax": float(R.umax), "vmmax": float(R.vmmax), "peeqmax": float(R.peeqmax),
                    "plastic": bool(R.plastic), "scale": scale, "msg": R.msg, "notes": list(R.notes)}
    parts = sorted({q for q in R.plate_part})
    d["parts_list"] = [{"id": "all", "label": "Todo el conjunto"}] + [{"id": k, "label": k} for k in parts]
    d["fields"] = [{"id": k, "label": v} for k, v in SPo.FIELDS]
    return d


def mcp_desktop(args=None) -> dict:
    """Estado de la conexion con Claude Desktop (servidor MCP de SteelConPro en su configuracion); con `install` la agrega o actualiza usando la
    carpeta de trabajo `root` de la aplicacion."""
    from . import mcp_server
    args = args or {}
    if args.get("install"):
        r = mcp_server.install_desktop(root=args.get("root") or None)
        return {**mcp_server.desktop_status(), "installed_now": True, **r}
    return mcp_server.desktop_status()


def job_status(args) -> dict:
    j = JOBS.get(args["job"])
    if j is None:
        raise ApiError("Trabajo desconocido.")
    return {k: v for k, v in j.items() if k != "cancel"} | {"message": j["messages"][-1] if j["messages"] else ""}


def job_cancel(args) -> dict:
    j = JOBS.get(args["job"])
    if j is not None and j.get("cancel") is not None:
        j["cancel"].cancel()
    return {"ok": True}


BASE_MESH = {}                                                      # sig3d -> (Result3D con la malla, proyecto de la combinacion)


def fem_base_mesh_start(args) -> dict:
    """Genera solo la malla (Gmsh) de la placa base para una combinacion, para verla en el visor."""
    from . import mesh3d
    from .view3d import Result3D, read_mesh_inp, skin, classify_parts
    p = _prj(args["connection"])
    if p.node.base_op() is None:
        raise ApiError("La conexion no tiene la operacion de placa base.")
    q = BP.derive(p, p.node).with_combo(int(args.get("combo", 0)))
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "state": "running", "messages": [], "done": False, "error": "", "cancel": None}
    JOBS[jid] = job
    sig = q.sig3d()
    if sig in BASE_MESH and not args.get("force"):
        job.update(state="done", done=True)
        return {"job": jid}
    tok = mesh3d.CancelToken()
    job["cancel"] = tok
    base = Path(args.get("folder") or os.path.join(os.path.expanduser("~"), "SteelConPro", "fem"))
    folder = base / f"{p.element or 'placa'}_malla_base"

    def run():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            lc = mesh3d.mesh_size_for(q)
            job["messages"].append("1/2  Escribiendo la geometria solida ...")
            geo = str(folder / "malla.geo")
            mesh3d.export_3d(q, geo, lc)
            job["messages"].append(f"2/2  Mallando con Gmsh (elemento de {lc:.2f} in) ...")
            ok, out, mesh_inp = mesh3d.run_gmsh(geo, cancel=tok)
            if tok.cancelled:
                job.update(state="cancelled", done=True)
                return
            if not ok:
                job.update(state="error", error="Gmsh no genero la malla.\n\n" + out[-2000:], done=True)
                return
            mesh3d._strip_shells(mesh_inp)
            nodes, elems = read_mesh_inp(mesh_inp)
            r = Result3D()
            r.nodes, r.elems, r.tris, r.ok = nodes, elems, skin(elems), True
            r.n_nodes, r.n_elems = len(nodes), len(elems)
            r.parts = classify_parts(r, q)
            BASE_MESH[sig] = (r, q)
            job.update(state="done", done=True)
        except Exception as e:                                                  # noqa: BLE001
            job.update(state="error", error=f"{type(e).__name__}: {e}", done=True)
            job["trace"] = traceback.format_exc()

    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def fem_base_mesh_scene(args) -> dict:
    """Escena de la malla de la placa base (piel de cada pieza con todas sus aristas)."""
    from .view3d import PART_LABELS
    from .conn.fem.model3d import COLORS
    from .scene3d import Scene
    p = _prj(args["connection"])
    q = BP.derive(p, p.node).with_combo(int(args.get("combo", 0)))
    ent = BASE_MESH.get(q.sig3d())
    if ent is None:
        raise ApiError("No hay una malla vigente de esa combinacion: genérela primero (los cambios en la placa base la invalidan).")
    res = ent[0]
    kl = q.units().fl
    colors = {"plate": COLORS["plate"], "column": COLORS["column"], "stiff": COLORS["stiff"], "lug": "#a6a6a6", "washer": "#d9d9d9"}
    only = args.get("part", "all")
    xf = None
    if args.get("world"):                                           # en el marco del nudo (para mezclarla con la malla del nudo)
        xf = AS.build_model(p).base_xf
    sc = Scene()
    pts = []
    for key, tris in res.parts.items():
        if only != "all" and key != only:
            continue
        faces = [[tuple(np.asarray(res.nodes[n], float) / kl) for n in t] for t in tris]
        if xf is not None:
            faces = [[tuple(xf[0] + xf[1] @ np.asarray(q, float)) for q in fc] for fc in faces]
        pts += [c for f in faces for c in f]
        sc.group = "mesh_" + key
        sc.add_faces(faces, FS._rgb(colors.get(key, "#bbbbbb")), 1.0, edges=True, all_edges=True)
    sc.group = "other"
    sc.pts = pts
    d = {"parts": [_scene_to_json(sc, "Malla", "fem")], "message": ""}
    P = np.asarray(pts, float).reshape(-1, 3) if pts else np.zeros((1, 3))
    d["bounds"] = [P.min(axis=0).tolist(), P.max(axis=0).tolist()]
    d["mesh"] = {"nodes": int(res.n_nodes), "elements": int(res.n_elems), "parts": []}
    d["parts_list"] = [{"id": "all", "label": "Todo el conjunto"}] + [{"id": k, "label": PART_LABELS.get(k, k)} for k in res.parts]
    return d


def fem_scene(args) -> dict:
    """Escena (mallas con color por vertice) del campo de resultados del analisis FEM de la placa base, para el visor."""
    from . import scene3d
    p = _prj(args["connection"])
    bp = BP.derive(p, p.node)
    i = int(args.get("combo", 0))
    q = bp.with_combo(i)
    e = FEM_CACHE.get(q.sig3d())
    if e is None:
        raise ApiError("No hay un analisis FEM vigente de esa combinacion: corralo primero.")
    fem, raw = e
    sc = scene3d.scene_results(raw, q, field=args.get("field", "vm"), scale=float(args.get("scale", 0.0)), part=args.get("part", "all"))
    cb = sc.cbar
    d = {"parts": [_scene_to_json(sc, "Resultados", "fem")], "message": sc.message, "unit": q.units().L}
    if cb is not None:
        d["cbar"] = {"colors": np.asarray(cb["colors"], float).tolist(), "vmin": float(cb["vmin"]), "vmax": float(cb["vmax"]), "title": cb.get("title", ""), "note": cb.get("note", "")}
    P = np.asarray(sc.pts, float).reshape(-1, 3) if len(sc.pts) else np.zeros((1, 3))
    d["bounds"] = [P.min(axis=0).tolist(), P.max(axis=0).tolist()]
    d["summary"] = {"nodes": int(raw.n_nodes), "elems": int(raw.n_elems), "umax": float(raw.umax), "vmmax": float(raw.vmmax), "msg": fem.msg or ""}
    d["parts_list"] = [{"id": k, "label": v} for k, v in __import__("steelconpro.view3d", fromlist=["PART_LABELS"]).PART_LABELS.items()]
    return d


# ================================================================================================== informes y exportacion
def report(args) -> dict:
    from . import report as R
    from .conn import save_figures
    import tempfile
    p = _prj(args["connection"])
    res = solve_conn(p, fem_map=_fem_map(p))
    fc, fw = _fem_node_checks(p)                       # resultados del analisis del modelo de placas (si esta vigente)
    res.checks += fc
    res.warnings += fw
    from .conn import nodal as NOD
    names = [c for c, _l in NOD.cases_of(p.node)]
    res.shells = [((names[i] if i < len(names) else f"Caso {i + 1}"), R, case) for i, (R, case) in sorted(_node_fem(p).items())]     # malla, esfuerzos y deformadas del reporte
    figs = save_figures(p, res, tempfile.mkdtemp(prefix="scp_"))
    fmt = args.get("format", "pdf")
    path = args["path"]
    if fmt == "pdf":
        R.export_pdf(p, res, path, figs, bool(args.get("detail", True)))
    else:
        R.export_docx(p, res, path, figs, bool(args.get("detail", True)))
    return {"path": path}


def save_png(args) -> dict:
    """Guarda una imagen enviada por la interfaz como data URL (captura del visor 3D)."""
    data = args["data"].split(",", 1)[-1]
    Path(args["path"]).write_bytes(base64.b64decode(data))
    return {"path": args["path"]}


def export_step(args) -> dict:
    from .conn.fem import driver
    p = _prj(args["connection"])
    driver.export_step(p, None, args["path"])
    return {"path": args["path"]}


# ================================================================================================== biblioteca de secciones (Section Designer)
def section_templates(_=None) -> dict:
    from . import sections as SEC
    return {"templates": [{"name": n, "params": [{"key": k, "label": lb, "default": v, "length": k not in SEC.LENGTH_PARAMS} for k, lb, v in spec]}
                          for n, (spec, _fn) in SEC.TEMPLATES.items()]}


def section_build(args) -> dict:
    from . import sections as SEC
    comps = SEC.build_template(args["template"], **(args.get("values") or {}))
    return section_analyze({"components": comps})


def section_analyze(args) -> dict:
    """Propiedades exactas y contornos (para dibujar) de una lista de componentes (rectangulo, circulo, anillo, poligono)."""
    from . import sections as SEC
    comps = args["components"]
    bad = [SEC.valid_comp(c) for c in comps]
    props = SEC.section_props([c for c, b in zip(comps, bad) if not b]) if any(not b for b in bad) else None
    outlines = []
    for c, b in zip(comps, bad):
        if b:
            outlines.append(None)
            continue
        o = SEC.comp_outline(c)
        outlines.append([[list(map(float, q)) for q in ring] for ring in o] if o and isinstance(o[0], (list, tuple)) and o and isinstance(o[0][0], (list, tuple)) else
                        [[list(map(float, q)) for q in o]])
    return {"components": comps, "errors": bad, "props": props, "outlines": outlines,
            "overlap": SEC.overlap_area([c for c, b in zip(comps, bad) if not b]) if props else 0.0}


def section_save(args) -> dict:
    from . import shapes as SH
    name = args["name"].strip()
    if not name:
        raise ApiError("La seccion necesita un nombre.")
    sh = SH.make_general(name, args["components"])
    CATALOG.add_free(sh, replace=args.get("replace", ""))
    CATALOG.save_user()
    return {"shape": _shape_json(sh, full=True)}


def section_delete(args) -> dict:
    CATALOG.remove(args["label"])
    CATALOG.save_user()
    return {"ok": True}


def section_components(args) -> dict:
    from . import sections as SEC
    s = CATALOG.get(args["label"])
    if s is None:
        raise ApiError("Perfil desconocido.")
    return section_analyze({"components": SEC.comps_of_shape(s)})


# ================================================================================================== biblioteca de materiales
def materials_get(_=None) -> dict:
    um = M.user_materials()
    return {"user": um,
            "all": {"steel": [{"name": m.name, "Fy": m.Fy, "Fu": m.Fu, "E": m.E, "nu": m.nu, "rho": m.rho, "extra": M.is_extra("steel", m.name)} for m in M.SHAPE_STEELS],
                    "bolt": [{"name": b.name, "Fnt": b.Fnt, "Fnv": b.Fnv, "note": b.note, "extra": M.is_extra("bolt", b.name)} for b in M.bolt_grades()],
                    "electrode": [{"name": m.name, "FEXX": m.FEXX, "extra": M.is_extra("electrode", m.name)} for m in M.ELECTRODES],
                    "anchor": [{"name": m.name, "Fy": m.Fy, "Fu": m.Fu, "dmax": m.dmax, "ductile": m.ductile, "extra": M.is_extra("anchor", m.name)} for m in M.ANCHOR_STEELS],
                    "concrete": [{"name": m.name, "fc": m.fc, "lam": m.lam, "extra": M.is_extra("concrete", m.name)} for m in M.CONCRETES]}}


def materials_save(args) -> dict:
    M.save_user_materials(args["user"])
    return materials_get()


# ================================================================================================== espacio de trabajo de proyectos (pantalla de inicio)
def _ws_meta_path(root: Path) -> Path:
    return root / ".steelconpro" / "meta.json"


def _ws_meta(root: Path) -> dict:
    f = _ws_meta_path(root)
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {"favorites": [], "recent": []}


def _ws_save_meta(root: Path, meta: dict):
    f = _ws_meta_path(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")


def _safe(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root.resolve() not in p.parents and p != root.resolve():
        raise ApiError("Ruta fuera del espacio de trabajo.")
    return p


def _examples_dir():
    import sys
    for base in (Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", "") else None, Path(__file__).resolve().parent.parent):
        if base is not None and (base / "ejemplos").is_dir():
            return base / "ejemplos"
    return None


def ws_default(_=None) -> dict:
    """Carpeta de trabajo por omision (Documentos/SteelConPro; SCP_WORKSPACE la cambia).  La primera vez se llena con los proyectos de ejemplo."""
    root = Path(os.environ.get("SCP_WORKSPACE") or Path.home() / "Documents" / "SteelConPro")
    first = not root.exists()
    root.mkdir(parents=True, exist_ok=True)
    ex = _examples_dir()
    if first and ex is not None:
        dst = root / "Ejemplos"
        dst.mkdir(exist_ok=True)
        for f in sorted(ex.glob("*.scp")):
            shutil.copy2(str(f), str(dst / f.name))
    return {"root": str(root)}


def _thumb_for(path: Path, root: Path):
    """PNG (base64) de la primera conexion de un proyecto, en cache junto al proyecto segun su fecha."""
    tdir = root / ".steelconpro" / "thumbs"
    tag = hashlib.md5(str(path).encode("utf-8")).hexdigest()[:12]
    key = f"{tag}_{int(path.stat().st_mtime)}.png"
    f = tdir / key
    if f.exists():
        return base64.b64encode(f.read_bytes()).decode("ascii")
    try:
        book = load_book(str(path))
        out = thumbnail({"connection": _dump(book[0]), "w": 360, "h": 220})["png"]
    except Exception:
        return ""
    tdir.mkdir(parents=True, exist_ok=True)
    for old in tdir.glob(f"{tag}_*.png"):
        old.unlink(missing_ok=True)
    f.write_bytes(base64.b64decode(out))
    return out


FIXED_FAVORITES = [("smf", "Plantillas/Pórtico especial - placa extrema precalificada DG4.scp", "Pórtico especial: placa extrema precalificada (AISC DG4)")]


def _ws_seed_favorites(root: Path, meta: dict) -> dict:
    """Plantillas fijas del inicio: la primera vez que se lista un espacio de trabajo se crea cada una como proyecto y se marca como favorito.  Se anota en
    meta["seeded"]: si el usuario la borra o la quita de favoritos, no se vuelve a crear."""
    seeded = meta.setdefault("seeded", [])
    changed = False
    for kind, rel, title in FIXED_FAVORITES:
        if kind in seeded:
            continue
        path = root / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            p = new_connection()
            p.name = title
            p.date = datetime.date.today().isoformat()
            p.element = "SMF-01"
            _apply_typology(p, {"typology": kind, "params": {}})
            save_book(str(path), [p])
        fav = meta.setdefault("favorites", [])
        if rel not in fav:
            fav.append(rel)
        seeded.append(kind)
        changed = True
    if changed:
        _ws_save_meta(root, meta)
    return meta


def ws_list(args) -> dict:
    """Carpetas y proyectos (.scp) del espacio de trabajo: nombre, carpeta, fecha, numero de conexiones y si es favorito."""
    root = Path(args["root"])
    root.mkdir(parents=True, exist_ok=True)
    meta = _ws_meta(root)
    try:
        meta = _ws_seed_favorites(root, meta)
    except Exception:                                              # noqa: BLE001 — una plantilla que no se pudo crear no impide listar
        pass
    folders, projects = [], []
    for d in sorted(root.rglob("*")):
        rel = d.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if d.is_dir():
            folders.append({"path": str(rel).replace(os.sep, "/"), "name": d.name, "parent": str(rel.parent).replace(os.sep, "/") if str(rel.parent) != "." else ""})
        elif d.suffix.lower() in (".scp", ".pbase"):
            st = d.stat()
            n, names, ok = 0, [], None
            try:
                data = json.loads(d.read_text(encoding="utf-8"))
                cons = data.get("conexiones") if isinstance(data, dict) else None
                n = len(cons) if cons is not None else 1
                names = [str(c.get("element", "")) for c in (cons or [data])][:6]
            except Exception:
                pass
            r = str(rel).replace(os.sep, "/")
            projects.append({"path": r, "name": d.stem, "folder": str(rel.parent).replace(os.sep, "/") if str(rel.parent) != "." else "", "modified": st.st_mtime,
                             "size": st.st_size, "connections": n, "elements": names, "favorite": r in meta.get("favorites", []),
                             "thumb": _thumb_for(d, root) if args.get("thumbs", True) else ""})
    return {"root": str(root), "folders": folders, "projects": projects, "recent": meta.get("recent", [])}


def ws_create_project(args) -> dict:
    root = Path(args["root"])
    folder = _safe(root, args.get("folder", ""))
    folder.mkdir(parents=True, exist_ok=True)
    name = "".join(ch for ch in args["name"].strip() if ch not in '\\/:*?"<>|') or "Proyecto"
    path = folder / f"{name}.scp"
    k = 2
    while path.exists():
        path = folder / f"{name} ({k}).scp"
        k += 1
    p = new_connection()
    p.name = args["name"].strip() or "Proyecto"
    p.date = datetime.date.today().isoformat()
    p.element = "CN-01"
    for kk in ("u_len", "u_force", "u_stress", "u_moment"):
        if kk in args:
            setattr(p, kk, args[kk])
    _apply_typology(p, args)
    save_book(str(path), [p])
    return {"path": str(path), "rel": str(path.relative_to(root)).replace(os.sep, "/")}


def ws_create_folder(args) -> dict:
    root = Path(args["root"])
    d = _safe(root, (args.get("parent", "") + "/" + args["name"]).strip("/"))
    d.mkdir(parents=True, exist_ok=True)
    return {"ok": True}


def ws_rename(args) -> dict:
    root = Path(args["root"])
    src = _safe(root, args["path"])
    new = args["name"].strip()
    if not new:
        raise ApiError("Nombre vacio.")
    dst = src.with_name(new + (src.suffix if src.is_file() else ""))
    if dst.exists():
        raise ApiError("Ya existe uno con ese nombre.")
    src.rename(dst)
    meta = _ws_meta(root)
    old = args["path"]
    meta["favorites"] = [str(dst.relative_to(root)).replace(os.sep, "/") if f == old else f for f in meta.get("favorites", [])]
    _ws_save_meta(root, meta)
    return {"path": str(dst.relative_to(root)).replace(os.sep, "/")}


def ws_move(args) -> dict:
    root = Path(args["root"])
    src = _safe(root, args["path"])
    dst_dir = _safe(root, args.get("folder", ""))
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if dst.exists():
        raise ApiError("Ya existe uno con ese nombre en la carpeta de destino.")
    shutil.move(str(src), str(dst))
    return {"path": str(dst.relative_to(root)).replace(os.sep, "/")}


def ws_duplicate(args) -> dict:
    root = Path(args["root"])
    src = _safe(root, args["path"])
    dst = src.with_name(src.stem + " (copia)" + src.suffix)
    k = 2
    while dst.exists():
        dst = src.with_name(f"{src.stem} (copia {k})" + src.suffix)
        k += 1
    shutil.copy2(str(src), str(dst))
    return {"path": str(dst.relative_to(root)).replace(os.sep, "/")}


def ws_delete(args) -> dict:
    root = Path(args["root"])
    p = _safe(root, args["path"])
    if p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink()
    return {"ok": True}


def ws_favorite(args) -> dict:
    root = Path(args["root"])
    meta = _ws_meta(root)
    fav = meta.setdefault("favorites", [])
    if args["path"] in fav:
        fav.remove(args["path"])
    else:
        fav.append(args["path"])
    _ws_save_meta(root, meta)
    return {"favorite": args["path"] in fav}


def ws_touch(args) -> dict:
    """Marca un proyecto como abierto recientemente."""
    root = Path(args["root"])
    meta = _ws_meta(root)
    rec = [x for x in meta.get("recent", []) if x != args["path"]]
    meta["recent"] = ([args["path"]] + rec)[:30]
    _ws_save_meta(root, meta)
    return {"ok": True}


def ws_import(args) -> dict:
    """Copia un archivo de proyecto (.scp / .pbase) al espacio de trabajo."""
    root = Path(args["root"])
    src = Path(args["source"])
    folder = _safe(root, args.get("folder", ""))
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / (src.stem + ".scp")
    k = 2
    while dst.exists():
        dst = folder / f"{src.stem} ({k}).scp"
        k += 1
    save_book(str(dst), load_book(str(src)))              # abre como conexion de nudo (placas base antiguas incluidas)
    return {"path": str(dst.relative_to(root)).replace(os.sep, "/")}


# ================================================================================================== plantillas del usuario
def tpl_list(_=None) -> dict:
    from . import templates as TPL
    return {"templates": TPL.list_templates(SP.CT_NODE)}


def tpl_save(args) -> dict:
    from . import templates as TPL
    p = _prj(args["connection"])
    path = TPL.save_template(p, args["name"], args.get("desc", ""), bool(args.get("loads", True)))
    return {"path": path}


def tpl_load(args) -> dict:
    from . import templates as TPL
    p = TPL.load_template(args["path"])
    return {"connection": _dump(p)}


def tpl_delete(args) -> dict:
    from . import templates as TPL
    TPL.delete_template(args["path"])
    return {"ok": True}


# ================================================================================================== registro de funciones

# ================================================================================================== diseno sismico (ASCE 7-05 / AISC 341-22 / ACI 318-19 17.10)
def seismic_generate(args) -> dict:
    """Genera en el nudo los casos factorizados de ASCE 7-05 desde los casos marcados como servicio (D, L, S, QEx, QEy).  Devuelve la conexion y cuantos genero."""
    from . import seismic as SE
    p = _prj(args["connection"])
    n = SE.generate_node_cases(p)
    return {"connection": _dump(p), "count": n}


def seismic_info(args) -> dict:
    """Datos para la ventana Sismo: limites por capacidad (AISC 341-22 D2.6) del miembro que lleva la placa base (o del principal), Ry, Ωo por sistema."""
    from . import seismic as SE
    from .conn import baseplate as BP
    p = _prj(args["connection"])
    nd = p.node
    q = BP.derive(p, nd) if nd.base_op() is not None else p
    if nd.base_op() is None:
        q = copy.deepcopy(p)
        q.section.label, q.section.steel = nd.main_shape, nd.main_steel
    lim = SE.capacity_limits(q)
    return {"limits": {k: lim[k] for k in ("Mx", "My", "Vx", "Vy")}, "Ry": lim["Ry"], "member": f"{q.section.label} ({q.section.steel})",
            "omega0": SE.OMEGA0_DEFAULT, "systems": list(MODEL.SEIS_SYSTEMS), "sdc": list(MODEL.SDC_LIST),
            "service_kinds": list(SE.SERVICE_KINDS)}


EXPORTED = {k: v for k, v in dict(globals()).items() if callable(v) and not k.startswith("_") and getattr(v, "__module__", "") == __name__ and not isinstance(v, type)}
