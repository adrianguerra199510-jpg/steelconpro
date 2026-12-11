# -*- coding: utf-8 -*-
"""Regresión de las pruebas de geometría del 10 y 11 de diciembre (SC-P01 … SC-P18): datos de entrada fuera de rango, caras inexistentes, tipologías, aceros por familia,
desplazamiento lateral, separación negativa, tubos y avisos de práctica.  Cada bloque cubre una falla del reporte.

    python3 selftest_geo_entrada.py        (código de salida ≠ 0 si algo falla)
"""
import copy
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from steelconpro import chat as C, api                                             # noqa: E402
from steelconpro.chat import ChatError                                             # noqa: E402
from steelconpro.conn import assembly as AS, geocheck as GC, specs as SP, typologies as T, validate as VAL   # noqa: E402
from steelconpro.conn.fem.model3d import Part, Prism                               # noqa: E402

FAIL = []
PLACA = SP.OP_PLATE


def check(ok, msg):
    if not ok:
        FAIL.append(msg)
        print(f"  FALLA: {msg}")


def nueva(tip="", par=None, nombre="T", unidades=""):
    s = C.Session(tempfile.mkdtemp())
    C.nuevo_proyecto(s, "P")
    C.nueva_conexion(s, nombre, tipologia=tip, parametros=par, unidades=unidades)
    return s


def rechaza(fn, *claves):
    """La llamada debe levantar ChatError y el mensaje contener todas las claves."""
    try:
        fn()
    except ChatError as e:
        txt = str(e)
        return all(k.lower() in txt.lower() for k in claves), txt
    return False, "no se rechazó"


def errores(s):
    g = C.revisar_geometria(s)
    return g["errores"], [h["texto"] for h in g["hallazgos"] if h["severidad"] == "error"]


# ============================================================================================== SC-P18: rangos de la operación
print("SC-P18  rangos de la operación")
s = nueva("col", {"n_braces": 1})
op0 = copy.deepcopy(s.nd.operations[0])
for campo, valor, clave in (("n_bolts", 0, "n_bolts"), ("n_bolts", -2, "n_bolts"), ("n_bolts", 2.5, "entero"), ("bolt_s", 0.5, "bolt_s"), ("plate_t", -0.5, "plate_t"),
                            ("plate_t", 0, "plate_t"), ("weld_size", -0.1, "weld_size"), ("gus_L", -3, "gus_L")):
    ok, txt = rechaza(lambda: C.modificar_operacion(s, 1, {campo: valor}), clave)
    check(ok, f"modificar_operacion({campo}={valor}) debía rechazarse con '{clave}': {txt[:90]}")
check(s.nd.operations[0] == op0, "una operación rechazada no debe cambiar nada")
r = C.modificar_operacion(s, 1, {"bolt_s": 3.5, "n_bolts": 4})
check(s.nd.operations[0].bolt_s == 3.5 and s.nd.operations[0].n_bolts == 4, "valores válidos se guardan")
ok, txt = rechaza(lambda: C.modificar_operacion(s, 1, {"bolt_size": "1-1/4", "bolt_s": 2.9}), "bolt_s", "3.00")
check(ok, f"el mínimo de separación depende del perno (1-1/4 in → 3.00 in): {txt[:90]}")
ok, txt = rechaza(lambda: C.agregar_operacion(s, SP.OP_TAB, {"member": "D1", "n_bolts": 0}), "n_bolts")
check(ok, f"agregar_operacion con n_bolts=0: {txt[:80]}")
# lo guardado fuera de rango (archivo o interfaz) es un ERROR del revisor, no un dibujo distinto
s = nueva("col", {"n_braces": 1})
o = s.nd.operations[0]
o.n_bolts, o.bolt_s, o.plate_t = 0, 0.5, -0.5
n, txts = errores(s)
check(n >= 3 and any("n_bolts" in t for t in txts) and any("bolt_s" in t for t in txts) and any("plate_t" in t for t in txts),
      f"revisar_geometria debe dar 3 errores de entrada (dio {n}): {txts}")
# el motor no corrige en silencio: lo dibujado es lo pedido (3 pernos a 3.5 in -> pasos de 3.5 in)
s = nueva("col", {"n_braces": 1})
o = s.nd.operations[0]
o.n_bolts, o.bolt_s = 3, 3.5
mdl = AS.build_model(s.p)
pts = [np.asarray(b.p, float) for b in mdl.bolts if b.tag.split("-")[0] == mdl.bolts[0].tag.split("-")[0]]
paso = sorted(float(np.linalg.norm(q - pts[0])) for q in pts[1:])
check(len(pts) >= 3 and any(abs(x - 3.5) < 0.05 for x in paso) and min(paso) > 2.0, f"separación dibujada = pedida (3.5 in): {paso[:2]}")
mins = VAL.min_spacing("3/4")
check(abs(mins - 1.8) < 0.01, f"mínimo 2.4·d del perno de 3/4 = 1.8 in (dio {mins})")

# ============================================================================================== SC-P16: cara inexistente
print("SC-P16  cara inexistente")
s = nueva("col", {"n_braces": 1})
n_ops = len(s.nd.operations)
ok, txt = rechaza(lambda: C.agregar_operacion(s, PLACA, {"name": "R1", "parent": s.nd.main_name, "face": "NOEXISTE", "pl_L": 10, "pl_W": 6, "plate_t": 0.5}), "NOEXISTE", "Ala superior")
check(ok, f"placa en una cara inexistente debe rechazarse y listar las caras: {txt[:100]}")
check(len(s.nd.operations) == n_ops and "R1" not in s.element_names(), "la placa rechazada no se agrega")
C.agregar_operacion(s, PLACA, {"name": "R2", "parent": s.nd.main_name, "face": "Ala superior", "pl_L": 10, "pl_W": 6, "plate_t": 0.5})
check("R2" in s.element_names() and errores(s)[0] == 0, "la placa en una cara válida se agrega sin errores")
ok, txt = rechaza(lambda: C.modificar_operacion(s, len(s.nd.operations), {"face": "NOEXISTE"}), "NOEXISTE")
check(ok, f"modificar la cara a una inexistente: {txt[:80]}")
op = s.nd.operations[-1]
op.face = "NOEXISTE"                                                  # dato guardado (archivo viejo): el revisor debe dar error
n, txts = errores(s)
check(n >= 1 and any("NOEXISTE" in t for t in txts), f"revisar_geometria debe dar error de validación con la cara inexistente (dio {n}: {txts})")

# ============================================================================================== SC-P01/P02: tipología «vigas»
print("SC-P01/P02  tipología vigas")
for ang in (25, 45, 60, 80):
    s = nueva("vigas", {"angle": ang})
    check(s.nd.main_el == 0.0, f"vigas angle={ang}: la viga principal debe quedar horizontal (elevación {s.nd.main_el})")
    check(errores(s)[0] == 0, f"vigas angle={ang}: 0 errores")
    check(sorted(abs(m.el) for m in s.nd.members) == [ang, ang], f"vigas angle={ang}: los otros miembros llevan el ángulo ({[m.el for m in s.nd.members]})")
s = nueva("vigas", {"angle": 45})
r = C.agregar_miembro(s, "M3", "W16X31", azimut=90, elevacion=0)
C.agregar_operacion(s, SP.OP_GUSSET, {"member": "M3"})
n, txts = errores(s)
check(n == 0, f"tercer miembro con cartela en la tipología vigas: 0 errores (dio {n}: {txts})")

# ============================================================================================== SC-P10: perfil inexistente y tubos redondos
print("SC-P10  perfil inexistente / tubo redondo")
for par, clave in (({"main_shape": "ZZ99X99"}, "ZZ99X99"), ({"brace_shape": "NOEXISTE"}, "NOEXISTE")):
    ok, txt = rechaza(lambda: nueva("vigas", par), clave, "catálogo")
    check(ok, f"tipología con perfil inexistente {par}: {txt[:90]}")
ok, txt = rechaza(lambda: nueva("col", {"col_shape": "W99X99"}), "W99X99")
check(ok, f"tipología col con columna inexistente: {txt[:90]}")
for sh in ("Pipe6STD", "HSS6.000X0.250"):
    ok, txt = rechaza(lambda: nueva("vigas", {"brace_shape": sh}), sh, "redondo")
    check(ok, f"tipología con {sh} como diagonal: {txt[:90]}")
s = nueva("col", {"n_braces": 1})
C.agregar_miembro(s, "P1", "Pipe6STD", azimut=90, elevacion=0)
ok, txt = rechaza(lambda: C.agregar_operacion(s, SP.OP_GUSSET, {"member": "P1"}), "redondo")
check(ok, f"cartela contra un tubo redondo: {txt[:90]}")
try:
    T.build_nodo("vigas", {"brace_shape": "Pipe6STD"})
    check(False, "T.build_nodo debe rechazar un tubo redondo con cartelas")
except ValueError:
    pass
try:
    T.build_nodo("vigas", {"brace_shape": "ZZ99"})
    check(False, "T.build_nodo debe rechazar un perfil inexistente")
except ValueError:
    pass
s.nd.operations.append(SP.Operation(kind=SP.OP_GUSSET, member="P1"))      # dato guardado
n, txts = errores(s)
check(n >= 1 and any("redondo" in t for t in txts), f"cartela contra Pipe guardada: error de validación (dio {n})")
# parámetros de la tipología: fuera de rango o desconocidos
for par, clave in (({"angle": 5}, "angle"), ({"angle": 120}, "angle"), ({"n_members": 7}, "n_members"), ({"bogus": 1}, "bogus"), ({"angle": "abc"}, "angle")):
    ok, txt = rechaza(lambda: nueva("vigas", par), clave)
    check(ok, f"parámetro de tipología inválido {par}: {txt[:90]}")

# ============================================================================================== SC-P06: acero según la familia
print("SC-P06  acero por familia")
esperado = {"Pipe6STD": "A53", "HSS6.000X0.250": "HSS red", "HSS6X6X1/4": "HSS rect", "L4X4X1/2": "A36", "C10X15.3": "A36", "W16X31": "A992", "WT9X25": "A992"}
s = nueva("col", {"n_braces": 1})
for k, (shp, clave) in enumerate(esperado.items()):
    C.agregar_miembro(s, f"X{k}", shp, azimut=45 * (k + 1), elevacion=0)
    st = s.nd.member_named(f"X{k}").steel
    check(clave in st, f"agregar_miembro({shp}): acero {st!r} debe corresponder a la familia ({clave})")
for shp, clave in esperado.items():
    s2 = nueva()
    C.definir_principal(s2, perfil=shp)
    check(clave in s2.nd.main_steel, f"definir_principal({shp}): acero {s2.nd.main_steel!r} ({clave})")
C.modificar_miembro(s, "X6", {"shape": "Pipe6STD"})
check("A53" in s.nd.member_named("X6").steel, "modificar_miembro cambia de familia: el acero la sigue")
C.agregar_miembro(s, "Y1", "L4X4X1/2", azimut=10, elevacion=0, acero="ASTM A572 Gr.50")
check(s.nd.member_named("Y1").steel == "ASTM A572 Gr.50", "un acero pedido explícitamente se respeta")
C.modificar_miembro(s, "Y1", {"shape": "L5X5X1/2"})
check(s.nd.member_named("Y1").steel == "ASTM A572 Gr.50", "cambiar de ángulo a ángulo no toca el acero elegido")
for lab in ("Pipe6STD", "HSS6X6X1/4", "L4X4X1/2", "HSS6.000X0.250"):
    nd = T.build_nodo("col", {"col_shape": "W14X90", "brace_shape": "HSS5X5X3/8"})
    check("HSS rect" in nd.members[0].steel, "tipología col: diagonal HSS en A500 rectangular")
check("HSS rect" in T.build_nodo("col", {"col_shape": "HSS10X10X1/2"}).main_steel, "tipología col: columna HSS en A500")

# ============================================================================================== SC-P07: desplazamiento lateral
print("SC-P07  desplazamiento lateral perpendicular")
for az, el in ((0, 0), (90, 0), (45, -30), (200, 20), (270, -45)):
    s = nueva()
    C.definir_principal(s, perfil="W14X90", elevacion=90)
    C.agregar_miembro(s, "B", "W16X31", azimut=az, elevacion=el, desplazamiento_lateral=0.0)
    b0 = AS.attach_point(s.nd, s.nd.member_named("B"))[0]
    C.modificar_miembro(s, "B", {"desplazamiento_lateral": 3.0})
    m = s.nd.member_named("B")
    b1 = AS.attach_point(s.nd, m)[0]
    dv = np.asarray(b1) - np.asarray(b0)
    d = AS.member_dir(m)
    check(abs(np.linalg.norm(dv) - 3.0) < 1e-6 and abs(float(dv @ d)) < 1e-6, f"az={az} el={el}: el desplazamiento lateral de 3 in debe ser perpendicular al miembro (mueve {np.linalg.norm(dv):.3f}, a lo largo {float(dv @ d):.3f})")
    j = C._member_json(m, s.nd)
    check(abs(j["desplazamiento_lateral"] - 3.0) < 1e-6, f"az={az}: la ficha informa el lateral pedido ({j['desplazamiento_lateral']})")
s = nueva()
C.definir_principal(s, perfil="W14X90", elevacion=90)
C.agregar_miembro(s, "V", "W16X31", azimut=0, elevacion=0, desplazamiento_lateral=2.0, desplazamiento=1.5)
v = s.nd.member_named("V")
check(abs(v.off2 + 2.0) < 1e-6 or abs(abs(v.off2) - 2.0) < 1e-6, f"viga al +X de columna vertical: el lateral va en off2 ({v.off2})")
ok, txt = rechaza(lambda: C.agregar_miembro(s, "W", "W16X31", desplazamiento_lateral="x"), "número")
check(ok, f"desplazamiento no numérico: {txt[:80]}")

# ============================================================================================== SC-P08: separación negativa
print("SC-P08  separación negativa")
s = nueva("col", {"n_braces": 1})
for v in (-0.6, -2.0, -50):
    ok, txt = rechaza(lambda: C.modificar_miembro(s, "D1", {"gap": v}), "gap", "-0.5")
    check(ok, f"gap={v} debe rechazarse: {txt[:90]}")
check(s.nd.member_named("D1").gap == 0.0, "el gap rechazado no se guarda")
C.modificar_miembro(s, "D1", {"gap": -0.5})
check(s.nd.member_named("D1").gap == -0.5, "gap = −0.5 (el miembro toca al principal) es válido")
ok, txt = rechaza(lambda: C.agregar_miembro(s, "Z", "W16X31", separacion=-3.0), "gap")
check(ok, f"agregar_miembro con separación −3: {txt[:80]}")
s.nd.member_named("D1").gap = -2.0                                    # dato guardado
n, txts = errores(s)
check(n >= 1 and any("gap" in t for t in txts), f"gap guardado por debajo del mínimo: error de validación (dio {n})")
check(AS.gap_eff(SP.Member(gap=-0.5)) == 0.0 and AS.gap_eff(SP.Member(gap=0.0)) == 0.5, "holgura fija 0.5 in documentada: gap_eff(0) = 0.5, gap_eff(−0.5) = 0")

# ============================================================================================== SC-P12: tubos
print("SC-P12  atravesar un tubo")
s = nueva("col", {"col_shape": "HSS10X10X1/2", "brace_shape": "HSS5X5X3/8", "n_braces": 1})
mdl = AS.build_model(s.p)
base = GC.summary(GC.check(mdl))
check(base["errors"] == 0, f"HSS con cartela apoyada: sin errores ({base})")
pl = Part(name="Cruza", kind="plate", label="Cruza PL 0.5", Fy=36, Fu=58, t=0.5,
          prisms=[Prism(poly=[(-3, -3), (3, -3), (3, 3), (-3, 3)], o=(3.0, 0.0, 20.0), U=(1, 0, 0), V=(0, 0, 1), w0=-0.25, w1=0.25)])
mdl.parts.append(pl)
iss = GC.check(mdl)
check(any(e["code"] == "atraviesa" and e["sev"] == "error" and "Cruza" in e["text"] for e in iss), "una placa que cruza la pared de un HSS sin ranura es un error 'atraviesa'")
mdl.parts.pop()
mdl.parts.append(Part(name="Apoya", kind="plate", label="Apoya PL 0.5", Fy=36, Fu=58, t=0.5,
                      prisms=[Prism(poly=[(-3, -3), (3, -3), (3, 3), (-3, 3)], o=(8.0, 0.0, 20.0), U=(1, 0, 0), V=(0, 0, 1), w0=-0.25, w1=0.25)]))
check(not any(e["code"] == "atraviesa" for e in GC.check(mdl)), "una placa apoyada por fuera del tubo no se marca")
# pernos que cruzan el interior vacío de un tubo: aviso
from steelconpro.conn.fem.model3d import Bolt                                      # noqa: E402
s = nueva()
C.definir_principal(s, perfil="HSS10X10X1/2")
mdl = AS.build_model(s.p)
nombre = s.nd.main_name
mdl.bolts.append(Bolt(tag="BX-1", p=(-8.0, 0.0, 10.0), axis=(1.0, 0.0, 0.0), db=0.75, dh=0.8125, rw=0.7, grip=[(nombre, 0.0, 16.0)], head_s=0.0, nut_s=16.0))
iss = GC.check(mdl)
check(any(e["code"] == "perno-tubo" and e["sev"] == "aviso" for e in iss), "un perno que cruza el vacío de un tubo da aviso")
# una diagonal que atraviesa el tubo de otro miembro (caso real del barrido): error
s = nueva("vigas", {"angle": 45, "brace_shape": "HSS5X5X3/8"})
C.agregar_miembro(s, "M3", "HSS5X5X3/8", azimut=90, elevacion=-60)
C.agregar_operacion(s, SP.OP_GUSSET, {"member": "M3"})
n, txts = errores(s)
check(n >= 1, f"miembro HSS atravesado por la viga principal: error (dio {n})")

# ============================================================================================== menores
print("Menores")
# placa simple de más de 20 in
s = nueva()
C.definir_principal(s, perfil="W14X90", elevacion=90)
C.agregar_miembro(s, "V1", "W24X55", azimut=0, elevacion=0)
C.agregar_operacion(s, SP.OP_TAB, {"member": "V1", "n_bolts": 9, "bolt_s": 3.0})
g = C.revisar_geometria(s)
check(any("20" in h["texto"] and "placa simple" in h["texto"].lower() for h in g["hallazgos"] if h["severidad"] == "aviso"), f"placa simple de más de 20 in: aviso ({[h['texto'][:60] for h in g['hallazgos']]})")
C.modificar_operacion(s, 1, {"n_bolts": 3})
g = C.revisar_geometria(s)
check(not any("placa simple" in h["texto"].lower() and "20" in h["texto"] for h in g["hallazgos"]), "placa simple corta: sin aviso")
# asiento sin ángulo superior
s = nueva()
C.definir_principal(s, perfil="W14X90", elevacion=90)
C.agregar_miembro(s, "V1", "W16X31", azimut=0, elevacion=0)
C.agregar_operacion(s, SP.OP_SEAT, {"member": "V1"})
g = C.revisar_geometria(s)
check(any("ángulo superior" in h["texto"] for h in g["hallazgos"] if h["severidad"] == "aviso"), "asiento sin ángulo superior: aviso de estabilidad")
# unidades del proyecto
s = nueva(unidades="Imperial")
C.nueva_conexion(s, "Segunda")
check(s.p.u_len == "in" and s.p.u_force == "kip", f"conexión nueva en un proyecto Imperial debe ser Imperial (quedó {s.p.u_len}, {s.p.u_force})")
s = nueva(unidades="SI")
C.nueva_conexion(s, "Segunda")
check(s.p.u_len == "mm", f"proyecto SI: la segunda conexión hereda SI ({s.p.u_len})")
C.nueva_conexion(s, "Tercera", unidades="Imperial")
check(s.p.u_len == "in", "unidades explícitas se respetan")

# ============================================================================================== plato base: altura 0, cartela y ranura (revisión del 11 de dic)
print("Plato base  altura 0 / forma de la cartela / ranura")
for h in (0.0, 20.0):
    s = nueva("base", {"h": h, "n_braces": 1})
    check(abs(s.nd.members[0].pos - h) < 1e-9, f"h={h}: la diagonal llega a la altura pedida desde la placa base (pos {s.nd.members[0].pos}); antes 0 se subía a 8 en silencio")
    mdl = AS.build_model(s.p)
    check(GC.summary(GC.check(mdl))["errors"] == 0, f"h={h}: sin errores de geometría")
    gus = next(p_ for p_ in mdl.parts if p_.kind == "gusset")
    pts = np.array([pr.to_global(u, v, w) for pr in gus.prisms for (u, v) in pr.poly for w in (pr.w0, pr.w1)])
    m = s.nd.members[0]
    d = AS.member_dir(m)
    sy = np.cross(d, [0.0, 1.0, 0.0]); sy = sy / np.linalg.norm(sy)
    wp = np.array([0.0, 0.0, h])                                                 # punto de trabajo: eje de la columna sobre la placa
    off = [float(np.dot(q - wp, sy)) for q in pts if q[2] > 0.05 and q[0] > 7.05]
    hw = max(abs(x) for x in off)
    check(hw < 4.0, f"h={h}: la cartela no sobresale por debajo/encima de la diagonal (máx. {hw:.2f} in del eje; ancho 7 in)")
    wl = sum(float(np.linalg.norm(np.subtract(w.p1, w.p0))) for w in mdl.welds if w.A == gus.name and w.B == s.nd.main_name) / 2.0
    check(wl > 9.0, f"h={h}: la cartela se suelda a la cara de la columna en toda su base ({wl:.2f} in)")
    if h == 0.0:
        check(pts[:, 2].min() > -1e-3 and pts[:, 2].min() < 0.15, f"h=0: la cartela baja hasta la placa base sin hundirse (z mín {pts[:, 2].min():.3f})")
    tubo = next(p_ for p_ in mdl.parts if p_.name == "D1")
    check(len(tubo.prisms) == 4, f"h={h}: las paredes ranuradas del tubo son una sola pieza con muesca (sin juntas en el visor): {len(tubo.prisms)} prismas")

# ============================================================================================== plato base: soldadura a la placa y aviso de anclas
print("Plato base  soldadura a la placa / tuerca de ancla")
s = nueva("base", {"h": 0.0, "n_braces": 1})
mdl = AS.build_model(s.p)
pb = [w for w in mdl.welds if w.A.startswith("Cartela") and w.B == "Placa base"]
check(pb and float(np.linalg.norm(np.subtract(pb[0].p1, pb[0].p0))) >= 2.0, f"h=0: la cartela se suelda a la placa base (≥ 2 in): {[(w.p0, w.p1) for w in pb]}")
g = C.revisar_geometria(s)
check(any(h_["severidad"] == "aviso" and "tuerca" in h_["texto"] for h_ in g["hallazgos"]), "h=0: el revisor avisa que la cartela cae sobre la tuerca de un ancla")
s = nueva("base", {"h": 20.0, "n_braces": 1})
g = C.revisar_geometria(s)
check(not any("tuerca" in h_["texto"] for h_ in g["hallazgos"]), "h=20: sin aviso de tuerca (la cartela queda lejos de las anclas)")

if FAIL:
    print(f"\nFALLAS ({len(FAIL)}):")
    for f in FAIL:
        print("  -", f)
    sys.exit(1)
print("\nTODAS LAS PRUEBAS DE ENTRADA Y GEOMETRÍA PASARON")
