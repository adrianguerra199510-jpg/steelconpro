<p align="center"><img src="steelconpro/data/logo.png" width="420" alt="SteelConPro"></p>

# SteelConPro 1.1

Diseño y verificación de **conexiones de acero** con **un solo tipo de conexión**, que se arma por operaciones. Es una **aplicación de escritorio Electron** (interfaz web local) que usa
el motor de cálculo en Python como servicio local; el visor 3D es three.js.

| Elemento | Qué es |
|---|---|
| **Miembros** | cualquier número (columnas, vigas, diagonales; cualquier sección y ángulo); **uno es el principal, que usted designa** (el que recibe a los demás, como el miembro de apoyo de IDEA StatiCa) |
| **Operaciones** | las de conexión (placa simple, doble ángulo, asiento, placa extrema, alas soldadas, cartelas), **placa** (refuerzo soldado o atornillado, cartela o rigidizador, de forma rectangular, triangular, trapecio, circular, ranurada, con esquina recortada o polígono libre, con abertura circular, rectangular o que rodea a un miembro; también sobre el **extremo** de un miembro, sobre la cara de un miembro, de la placa base o de **otra placa**), **pernos**, **soldadura de filete** (por bordes de la placa, con inicio y largo, filete/CJP/PJP, o **contorno de un miembro** contra una cara), **ángulo** como pieza (soldado o atornillado), **huecos y ranuras**, **recorte de un miembro** contra la cara de otro elemento o en **inglete**, **corte de elementos**, corte del extremo, placas de continuidad y **placa base** (anclajes ACI 318-19, llave de corte, rigidizadores, soldadura; cálculo cerrado y análisis 3D por elementos finitos sólido con Gmsh + CalculiX) |
| **Cargas y análisis** | **análisis nodal** (equilibrio del nudo por caso de carga; de él salen las cargas de la placa base), verificación por código (AISC 360-22, AISC DG1, ACI 318), vista 3D, memoria de cálculo; análisis FEM 3D de la placa base |

**No hay un módulo de placa base aparte** ni «tipologías» de nudo: se crea una conexión, se le agregan miembros y las operaciones que se necesiten, y el tipo de nudo lo define lo que usted arma.
Los archivos y plantillas de placa base de las versiones anteriores abren como una conexión con la operación *Placa base* (mismos resultados).

Normas: **AISC 360-22**, **AISC 358/341** donde aplique; placa base: **AISC Design Guide 1 (2ª Ed.)** y **ACI 318-19 Cap. 17**.

> **Cambio de nombre (1.1).** El programa antes tenía otro nombre y otra numeración de versiones; la de SteelConPro empieza en 1.1. Los proyectos se guardan como `.scp`; los archivos `.pbase` y el
> formato de libro de las versiones anteriores se siguen abriendo (al guardar quedan como `.scp`).

**Unidades configurables**: longitud en in / ft / mm / cm / m, fuerza en kip / lbf / kN / N / tonf / kgf, momento y esfuerzo por separado, para cada proyecto (clic en el título del proyecto).
Se aplican a las entradas, a los resultados y a los reportes. El cálculo interno siempre corre en in-kip-ksi. Los proyectos nuevos arrancan en **mm, kN, MPa, kN·m** (o en el conjunto que se elija al crearlos).

## Pantalla de inicio (proyectos)

Como el panel de proyectos de Terrastruct: los proyectos son archivos `.scp` en una **carpeta de trabajo** (por omisión `Documentos\SteelConPro`; se cambia abajo a la izquierda) y se organizan en **carpetas**
(anidadas), con **favoritos**, **recientes**, búsqueda, orden (más recientes, nombre) y vista en tarjetas con **miniatura 3D** o en lista. Desde cada tarjeta se abre, renombra, duplica, mueve a una carpeta,
marca como favorito, muestra en el explorador o elimina. *Nuevo proyecto* pide nombre, carpeta y unidades y abre una conexión en blanco; *Abrir archivo* importa un `.scp` o `.pbase` a la carpeta de trabajo.
La primera vez, la carpeta `Ejemplos` trae los proyectos de ejemplo. También están aquí las bibliotecas de **secciones** (con Section Designer), **materiales** y **plantillas**.

## Editor

Barra superior: volver al inicio, nombre del proyecto y **pestañas de conexiones** (un proyecto puede tener varias; clic derecho para renombrar, duplicar o eliminar), deshacer / rehacer (`Ctrl+Z` / `Ctrl+Y`),
bibliotecas, informe (PDF, Word, STEP) y **Calcular**. El proyecto se guarda solo (y con `Ctrl+S`). A la izquierda el **árbol**: *Miembros* (★ = principal), *Operaciones* (con la barra de D/C de cada una; las que dependen de una placa
cuelgan de ella) y *Cargas*. Al centro el **visor 3D** (Iso / Planta / Frontal / Lateral, ajustar, cotas, etiquetas, mostrar herrajes, guardar imagen); clic en una pieza la selecciona en el árbol. A la derecha, **Resultados**, **Memoria** y,
si hay placa base, **FEM**.

**Cada operación se edita en su propia ventana.** Al elegir *Agregar operación* se crea la operación con valores típicos y se **abre su ventana**; los cambios se ven en vivo en el 3D y en los resultados, *Cancelar* los revierte y
*Agregar* / *Aceptar* los conserva. Doble clic en una operación del árbol la vuelve a abrir.

- **Placa**: función (*Refuerzo*, *Cartela* o *Rigidizador*), **elemento al que se une** (un miembro, la placa base u otra placa creada antes) y **cara**; orientación (paralela a la cara o perpendicular, transversal o
  longitudinal), forma (rectangular, triangular o con esquina recortada), largo, ancho, posición y giro, espesor y acero; **unión soldada** (cateto y contorno) o **atornillada** (diámetro, calidad, filas, columnas y separaciones).
  Una placa nueva es un elemento al que otras operaciones pueden unirse: *una placa que rigidiza otra placa* es una placa cuyo elemento padre es la primera. Al borrar una placa se borran en cascada las que dependen de ella (se avisa antes).
- **Pernos**: elemento y cara de partida, **elementos que atraviesan** (se marcan en la lista), diámetro, calidad, filas, columnas, separaciones y posición.
- **Soldadura de filete**: se marcan **qué placas se sueldan** (cordón de filete adicional entre cada placa y la cara a la que está unida).
- **Corte de elementos / corte del extremo**: se marcan **los miembros que se cortan**, el extremo, las profundidades superior e inferior y el largo del corte.
- **Placa base**: miembro y extremo, y todos sus datos en pestañas (*Cargas*, *Orientación*, *Placa*, *Pernos*, *Llave de corte*, *Rigidizadores*, *Soldadura*, *Concreto*, *Elementos finitos*). El perfil es el del miembro que la lleva.

Las operaciones generales (placa, pernos, soldadura) se verifican con las **fuerzas de diseño que usted escriba en la operación** (cortante y tracción): placa (fluencia y rotura en tracción, fluencia por cortante, esbeltez del rigidizador),
pernos (separación, distancia al borde, cortante, tracción, aplastamiento y desgarramiento por capa) y soldadura (cateto mínimo y máximo, resistencia). Con las fuerzas en cero solo se comprueban las condiciones geométricas.

### Cargas y análisis nodal

Una conexión es **un nodo** con el miembro principal y cualquier número de miembros que llegan a él. En *Cargas* se escribe, por caso de carga, la **acción de cada miembro sobre el nudo** en su extremo junto al nudo, en sus ejes
locales (x a lo largo del miembro hacia afuera del nudo, N > 0 = tracción; z el peralte; y = z × x), y opcionalmente una **carga externa en el nudo** (miembro «Carga externa», ejes globales: N = Fx, Vy = Fy, Vz = Fz, T = Mx, My, Mz).
El miembro principal puede dar sus cargas en un lado; **la acción del principal en el otro lado (el *lado que equilibra*) no se escribe: se calcula** por equilibrio de fuerzas y de momentos del nudo
(`R = −(Σ F + F externa)`, `M = −(Σ (M + r × F) + M externo)`, con los momentos respecto del cruce de ejes y `r` el punto donde cada miembro llega al eje del principal). La pestaña **Nudo** del editor muestra, por caso, las acciones
en ejes globales, la reacción del principal en sus ejes locales y comprueba que ΣF = ΣM = 0.

**Placa base**: si el nudo tiene casos de carga, las combinaciones de la placa base **salen del análisis nodal** (un caso = una combinación): la carga sobre la placa es la opuesta a la reacción del apoyo sobre el miembro, trasladada
del nudo al centro de la placa (Pu, Mux, Muy, Vux, Vuy en los ejes del miembro, girados con la *Rotación* de la placa; Mux > 0 tracciona el lado +Y, Muy > 0 el lado +X). Sin casos de carga se usan las combinaciones escritas en la operación.
Esto vale para la placa base en el lado que equilibra del principal, en el lado dado del principal y en un miembro conectado (en éste, el brazo se mide hasta el extremo libre dibujado, sin el retranqueo de los herrajes).
Los miembros conectados se verifican con las cargas que usted escribió; las operaciones generales (placa, pernos, soldadura) siguen usando las fuerzas de diseño de su propia ventana.

### Resultados por operación

La pestaña **Resultados** agrupa las verificaciones **por operación** (`n. operación — elemento`), cada grupo con su barra de D/C (verde < 0.80, ámbar hasta 1.00, rojo arriba); los grupos que no cumplen se abren solos,
y al elegir una operación en el árbol se lleva al grupo correspondiente. Arriba, el veredicto y las tarjetas de D/C máximo, qué gobierna y número de verificaciones; si cambia cualquier dato aparece *Desactualizado* hasta que termina el recálculo.
La pestaña **Memoria** trae el desarrollo de las ecuaciones. En modo por lotes: `python run.py archivo.scp --pdf memoria.pdf`.

**Qué verifica** (AISC 360-22, motores de fórmulas cerradas): placa simple (pernos con excentricidad por centro instantáneo de rotación, aplastamiento, fluencia, rotura y bloque
de cortante, flexión, soldadura, tamaño de filetes, alma de la viga), doble ángulo, asiento, placa extrema a ras o extendida (columna I por el ala), fuerza del ala en alas
soldadas CJP, cartelas (pernos, aplastamiento, ancho de Whitmore, bloque de cortante, fluencia y rotura del miembro, soldaduras) y placa base completa (DG1 + ACI 318-19 + FEM opcional).

**Qué no verifica** (aparece como *NO EVALUADO*, hay que revisarlo aparte): reparto de fuerzas de la cartela (UFM), pandeo del miembro en compresión, flexión local del ala y alma de la columna (J10), placas de continuidad,
pandeo local del alma por el corte; las operaciones de conexión con miembros que no son perfiles I; el análisis de una cartela en compresión es simplificado. **Las operaciones generales usan las fuerzas que usted escribe: el programa
no las obtiene de un análisis de la conexión (no hay CBFEM).** El análisis FEM sólido existe solo para la placa base. No hay operación de *huecos* (agujeros libres): los de los pernos se consideran en sus verificaciones, pero no se dibujan en las placas.
La soldadura entre elementos une placas con la cara a la que están unidas; no une dos miembros cualesquiera.

### Diseño sísmico (ASCE 7-05 / AISC 341-22 / ACI 318-19 17.10)

Botón **Diseño sísmico** (icono de onda) en la sección *Cargas* del árbol. Por conexión:

1. **Sitio y sistema**: SDC (A–F), sistema (SMF, IMF, OMF, SCBF, OCBF, EBF, columna de gravedad o no detallado R = 3), Ωo (ASCE 7-05 Tabla 12.2-1, propuesto según
   el sistema), ρ, SDS, f1 (factor de L, 2.3.2 excepción 1), Ry (0 = AISC 341-22 Tabla A3.2 según el acero) y H (altura del piso). Se muestran los límites
   1.1·Ry·Fy·Z y 2·Ry·Fy·Z/H del miembro que lleva la placa base.
2. **Tipo de cada caso de carga**: escriba en *Cargas* los casos de **servicio** (sin factorar) por miembro y márquelos como D, L, S, QEx o QEy. Los casos de
   servicio no se diseñan.
3. **Generar combinaciones**: crea en el nudo, para todos los miembros, los casos factorizados de ASCE 7-05 (el equilibrio es lineal):
   gravedad (2.3.2, opcional) `1.4D`, `1.2D + 1.6L + 0.5S`, `1.2D + 1.6S + f1·L`; sísmicas (12.4.2.3) `(1.2 + 0.2·SDS)·D + ρ·QE + f1·L + 0.2·S` y
   `(0.9 − 0.2·SDS)·D + ρ·QE`; con sobrerresistencia (12.4.3.2) las mismas con `Ωo·QE`. ±QE en cada dirección y, si se marca, 100 % + 30 % (12.5).
   Se llaman `G#`, `E#` y `Ω#`; al regenerar se reemplazan (los casos escritos a mano se conservan).

**Placa base** (cada combinación lleva su tipo y su parte sísmica, que sale del caso virtual de solo E):
- AISC 341-22 D2.6: en las combinaciones Ω el momento y el cortante de la placa se limitan a 1.1·Ry·Fy·Z (si la base es empotrada) y 2·Ry·Fy·Z/H
  (se marcan "lim. D2.6"); la memoria trae los límites.
- ACI 318-19 17.10 (solo SDC C a F): fracción sísmica de la tracción y del cortante; si la de tracción pasa del 20 % (17.10.5.1) se aplica **0.75 a los modos de
  concreto en tracción** (arrancamiento, extracción, desprendimiento lateral y adherencia, 17.10.5.4); **el cortante no se reduce** (17.10.6); τcr × 0.8 y
  τuncr × 0.4 en adherencia. Opcional, **anclaje dúctil** (17.10.5.3(a)): acero dúctil, Nua/(1.2·Nsa) ≥ relación del concreto, estiramiento ≥ 8·da
  (camisa + mortero + stand-off + tp) y futa/fya ≥ 1.3 (F1554 Gr.105 no cumple salvo rosca recalcada). Barras U/Omega solo Gr.60/80 (17.10.4).
- Avisos: adhesivo sin calificación ACI 355.4, concreto no fisurado, parte sísmica > 20 % sin combinaciones Ωo, soldaduras de demanda crítica (A3.4b),
  fuerzas de las riostras (D2.6a/b), 12.5.4. Sección **S. REQUISITOS SÍSMICOS** en la memoria.
- Sin casos del nudo, las combinaciones escritas en la operación de placa base tienen la columna **Tipo** (—, E, Ωo); una E/Ωo escrita a mano se toma 100 % sísmica.
- La casilla anterior "Diseño sísmico (ACI 17.10, factor 0.75)" de la pestaña Concreto se quitó: los archivos que la tenían abren con el diseño sísmico activo y sus
  casos marcados como sísmicos.

Ejemplo: `ejemplos/SIS-01_portico_SMF_placa_base.scp`. Próximas partes: conexiones de riostras SCBF/OCBF/EBF (AISC 341 F1–F3) y placas extremas precalificadas
(AISC 358 Cap. 6).

## Biblioteca de secciones y Section Designer

*Bibliotecas > Secciones* (o desde la pantalla de inicio) lista todas las secciones: catálogo AISC (1 660 perfiles), personalizadas y libres, con búsqueda por familia y propiedades. *Nueva sección* abre el **Section Designer**:

- **Plantillas**: perfil I armado con alas distintas, I con cubreplacas, cajón soldado, canal, doble canal, te, ángulo, doble ángulo, tubo, barra maciza, cruz, polígono regular…
- **Componentes** de cualquier forma: rectángulo (con giro), círculo, tubo y polígono (vértices pegables desde Excel); se editan por campos y se ven en el dibujo (clic para seleccionar). Duplicar y quitar.
- **Propiedades en vivo** (A, anchos, Ix, Iy, J, Sx, Sy, Zx, Zy, rx, ry y peso), con aviso si hay componentes superpuestos (se contarían dos veces).
- Un perfil estándar se abre como copia editable; la sección se guarda en la familia *Libre* y los proyectos que la usan la llevan dentro.

## Biblioteca de materiales

*Bibliotecas > Materiales*: **aceros**, **pernos de conexión** (Fnt y Fnv de AISC Tabla J3.2), **electrodos**, **varillas de anclaje** y **concretos**. Los de la biblioteca (AISC / ASTM / ACI) no se editan; los propios se agregan,
quedan en todas las listas y cada proyecto lleva dentro los que usa.

## Plantillas

*Bibliotecas > Plantillas de conexión*: guarda la conexión actual (miembros, operaciones y, si se quiere, cargas) con un nombre y la aplica a otra conexión (se puede deshacer). Cada plantilla es un `.json` en la carpeta de datos con las secciones y materiales propios que usa.

## Visor 3D

El visor usa three.js (WebGL) con sombreado plano de dos caras y aristas vivas, órbita con el ratón, etiquetas HTML y cotas en las unidades del proyecto. El programa arranca maximizado; hay tema claro y oscuro (abajo a la izquierda en la pantalla de inicio).
Los herrajes del 3D son representaciones con proporciones razonables (placas, ángulos, pernos con cabeza y tuerca); las verificaciones se hacen con los datos de las operaciones.
Los archivos `ejemplos/CN-01…CN-04.scp` son proyectos normales; se regeneran con `tools/make_examples.py`, que usa los nudos de prueba de `tools/node_presets.py`.

**Archivos anteriores.** Los `.scp` con nudos de la versión con tipologías y las plantillas que se guardaron con ellas se abren como conexión de nudo con la misma geometría y los mismos resultados. Los `.scp` con conexiones de las
tipologías retiradas antes (placa de corte, doble ángulo, asiento...) se abren, pero esas conexiones se omiten (se avisa cuáles); las placas base se abren como conexión con la operación de placa base.

---

## 1. Usar y compartir

**Si recibió `SteelConPro-1.1.0-portable.exe`:** ábralo (un solo archivo, no hay que instalar nada): lleva dentro Electron, el motor con Gmsh y CalculiX. La primera vez tarda unos segundos en desempaquetarse.

**Para compilarlo desde este código fuente (Windows):** instale **Python 3.11+** y **Node.js 20+** y haga doble clic en **`build_portable.bat`**: crea un entorno virtual, instala las dependencias, corre las autopruebas,
compila el motor con PyInstaller (`dist\engine`), copia `solvers\` y arma con electron-builder `electron\dist\SteelConPro-1.1.0-portable.exe`. El flujo de GitHub Actions (`.github/workflows/build-windows.yml`) hace lo mismo
y deja el `.exe` como artefacto.

**Para probarlo sin compilar:** `ejecutar_sin_compilar.bat` (o, en cualquier sistema, `cd electron && npm install && npm start`; el motor se lanza con `python run.py --serve`; `SCP_PYTHON` elige otro intérprete).

**Pruebas:** `python selftest.py` (motor, operaciones, API y servidor) y, con el motor y Playwright, `cd electron && node tests/smoke.js` (abre la aplicación real, el proyecto de ejemplo, el visor y la ventana de una operación).

### Uso por línea de comandos

```
SteelConPro-engine.exe --serve [--port N] [--token T]   servidor local del motor (lo lanza la aplicación)
SteelConPro-engine.exe --selftest                       autopruebas del motor
SteelConPro-engine.exe PB-01.scp --pdf m.pdf --docx m.docx --inp m.inp
```

En modo lote devuelve código de salida 0 si cumple y 2 si no cumple, así que se puede encadenar en un script para verificar muchas conexiones de golpe.

---

## 2. Lo que se pidió, y dónde está

### 2.1 Catálogo AISC 14

Pestaña **Perfil**. Selector de tipo (W / HSS rect. / HSS circular / Pipe) y luego
el perfil, ordenados por dimensiones. Debajo se muestran d, bf, tf, tw, A y el
origen del dato.

La tabla **integrada** es un subconjunto del Manual AISC 14ª Ed. con los perfiles
de uso más frecuente (249: W4 a W24, HSS cuadrados y rectangulares, HSS circulares
y Pipe STD/XS). **Para el catálogo completo y verificado**, use
`Archivo > Importar base de datos AISC v14.1...` y seleccione el archivo oficial
`aisc-shapes-database-v14.1.xlsx`. El importador reconoce las columnas nativas de
ese archivo (`Type`, `AISC_Manual_Label`, `d`, `bf`, `tf`, `tw`, `Ht`, `B`, `tdes`,
`OD`, `A`, `Ix`, `Sx`, `Zx`, …), guarda el resultado en
`%APPDATA%\SteelConPro\shapes.json` y los perfiles importados sustituyen a los
integrados. Hágalo una vez; queda permanente.

### 2.2 Pernos en pulgadas y base de materiales

Pestaña **Pernos**. Diámetros de 1/2" a 3" con `Ase` de rosca UNC (ASME B1.1),
diámetro de agujero según AISC Manual Tabla 14-2, ancho de tuerca hexagonal pesada
(ASME B18.2.2) y `Abrg` calculado como hexágono menos agujero — editable si usa
placa de anclaje en vez de tuerca.

Materiales de anclaje: F1554 Gr.36 / 55 / 105, A307 Gr.C, A36, F3125 Gr.A325
(dos rangos de diámetro) y Gr.A490, A449 (dos rangos), A193 B7, A354 BD. Cada uno
lleva su marca de ductilidad, que es la que decide el φ de ACI Tabla 17.5.3(a).

También hay catálogos de acero de placa (A36, A572 Gr.50/55/60/65, A588, A709,
A514), de perfil (A992, A500 B/C rect. y red., A53, A1085) y de electrodos
(E60XX a E110XX).

### 2.3 Rotación del perfil y pernos por eje

Pestaña **Perfil → Rotación**: cualquier ángulo. 0° = eje fuerte paralelo a N (Y);
90° = eje débil. Con ángulos distintos de 0/90 las fórmulas cerradas de DG1 usan
el rectángulo envolvente del perfil girado (conservador) y lo avisa; el modelo de
elementos finitos sí usa la geometría real girada.

Pestaña **Pernos → Disposición**: `Pernos en eje MAYOR` y `Pernos en eje MENOR`
son independientes. Patrones:

| Patrón | Total de pernos |
|---|---|
| Perimetral (4 lados) | 2·mayor + 2·menor − 4 |
| 2 lados (eje mayor) | 2·mayor |
| 2 lados (eje menor) | 2·menor |
| Circular | el número que indique, equiespaciados |

Distancias al borde `ex` y `ey` independientes. El programa avisa si algún perno
queda dentro del perfil o sin holgura para la tuerca y la llave.

### 2.4 Llave de corte

Pestaña **Llave de corte**. Orientación en X, en Y o en ambos ejes, con W, H, t,
acero, filete y electrodo. Al activarla, **el cortante se reasigna a la llave** y
deja de exigirse a los pernos (se anulan las verificaciones de cortante del
anclaje, como corresponde). Se verifica:

- aplastamiento del concreto contra la llave (ACI 318-19 17.11.2.1, descontando
  el espesor del mortero de la altura embebida);
- flexión y cortante de la pletina;
- soldadura de la llave a la placa (doble filete, V y M combinados);
- desprendimiento del concreto delante de la llave (17.11.2.2 → 17.7.2).

### 2.5 Tipo de anclaje

Pestaña **Pernos → Tipo de anclaje**: con cabeza hexagonal pesada, gancho en L,
gancho en J, o recto. Cambia el dibujo en elevación y la resistencia a extracción:

- **Con cabeza** → `Np = 8·Abrg·f'c` (ACI 17.6.3.2.2a), más verificación de
  desprendimiento lateral si `ca_min < 0.4·hef`.
- **Gancho L/J** → `Np = 0.9·f'c·eh·da` (17.6.3.2.2b), con `eh` limitado a
  3·db ≤ eh ≤ 4.5·db.
- **Recto** → ACI no le reconoce resistencia a extracción. Si hay tracción, el
  programa lo marca como aviso crítico y la verificación sale reprobada, que es
  el comportamiento correcto.

### 2.6 Soldadura

Pestaña **Soldadura**, con definiciones separadas para **alas**, **alma** y
**perímetro** (HSS/Pipe). Cada una: tipo (filete / CJP / PJP / sin soldadura),
tamaño, electrodo y si va a uno o ambos lados.

- CJP con metal de aporte compatible → resistencia = metal base (AISC J2.4); no se
  calcula el depósito, se reporta así.
- Filete y PJP → `φRn = 0.75·0.60·FEXX·garganta·L`, con el incremento direccional
  `(1 + 0.5·sin^1.5 θ)` de la Ec. J2-5 activable. Se verifica también el metal
  base adyacente y el tamaño mínimo de filete de la Tabla J2.4.
- Demanda: las alas toman la fuerza normal del ala (de Mux, Muy y Pu) más su parte
  del cortante; el alma toma el cortante en su plano. En HSS, la soldadura
  perimetral toma todo.

### 2.7 Elementos finitos

Las opciones están en la pestaña *Elementos finitos* de la operación *Placa base*; el análisis se corre y se ve en la pestaña **FEM** del panel derecho del editor. El programa tiene
un solo analisis de elementos finitos: el **modelo SOLIDO 3D**, dentro del programa (boton *Ejecutar
analisis 3D* o `Cálculo > Análisis SÓLIDO 3D`, F8). Escribe un `.geo` con kernel OpenCASCADE que construye

- la placa base con los **agujeros taladrados** como cilindros restados,
- el perfil extruido como sólido con el espesor real de sus paredes y alas,
- las pletinas rigidizadoras con su forma (triangular, recortada, etc.),
- la llave de corte por debajo de la placa,

todo fusionado con `BooleanFragments` para obtener una malla conforme. Despues de mallar, la union
perfil-placa se modela con **conectores** entre cuerpos separados (`steelconpro/weldfe.py`: contacto solo-compresion en la huella y, en cada linea soldada, un resorte normal solo-traccion y dos de cortante); el modelo
"Fusionado" (union monolitica equivalente a CJP) queda como opcion.

El programa encadena todo el proceso en segundo plano, sin congelar la ventana: malla con Gmsh en
tetraedros de segundo orden, localiza por coordenadas los nodos del apoyo, del tope y de cada anillo de
perno, escribe el `.inp` de CalculiX con el concreto como resortes de Winkler **solo a compresion**
(rigidez `ks` por area tributaria de cada nodo), los pernos como resortes **solo a traccion** en el anillo
de la tuerca (mas los horizontales que equilibran el cortante), el contacto y los conectores del cordon,
y las cargas P-M-V en un nodo de referencia; lo resuelve, y lee el `.frd` para dibujar el resultado.
Puede alternar entre von Mises, |U| y Uz, y amplificar la deformada.

Salidas: la **tabla de traccion por perno** (posicion, D/C frente a AISC J3), la tabla
de **soldadura por zona** (pico y media, con la capacidad AISC J2.4), la presion de contacto, el von Mises
promediado y el residuo de equilibrio (reaccion del concreto − pernos − Pu). Todas entran al veredicto
como filas `fem_*` y a la memoria (secciones 6 y 7, con la placa aislada en planta).

Junto al `.geo` se deja tambien **`correr_3d.py`** por si prefiere lanzarlo fuera de la aplicacion, y todos
los archivos quedan en la carpeta del proyecto, listos para abrir en PrePoMax o CGX. Gmsh y CalculiX vienen
incluidos; indique otras rutas en la pestaña *Elementos finitos* de la operación si quiere.

Una advertencia de lectura: los picos de von Mises PUNTUALES en aristas vivas — borde del agujero,
encuentro perfil-placa — son **singularidades de malla**: crecen al refinar y no deben interpretarse como
esfuerzo real. Por eso se verifica el von Mises promediado, y lo confiable del 3D es la distribucion
global, la deformada y el equilibrio.

### 2.8 Rigidizadores de pletina

Pestaña **Rigidizadores**. Posición en las alas, en el alma, en ambos, o en las
cuatro caras de un HSS. Cantidad, proyección L, altura h, espesor t, acero, filete
y electrodo. Las pletinas **giran con el perfil** y se recortan automáticamente al
contorno de la placa.

Efecto en el cálculo cerrado: el voladizo efectivo pasa a
`m_ef = máx(m − L, mín(m, s/2))`, donde `s` es la separación entre pletinas en esa
cara — pletinas muy separadas casi no reducen el voladizo, igual que muestra el FEA.

Verificaciones: que la proyección quepa en la placa, esbeltez `h/t ≤ 0.56√(E/Fy)`,
flexión y cortante de la pletina, soldadura **a la placa** (flujo de cortante) y
soldadura **a la columna** (V y M) — que son trayectorias de carga distintas y se
verifican por separado.

---

## 3. Lista completa de verificaciones

| Grupo | Verificación | Referencia |
|---|---|---|
| Placa | Aplastamiento del concreto, casos 1 y 2 | AISC J8, DG1 §3.3 |
| Placa | Espesor requerido (m, n, λn' y voladizo traccionado) | DG1 §3.1 y §3.3 |
| Perno | Tracción, cortante e interacción | AISC J3, Ec. J3-3a |
| Anclaje | Acero en tracción | ACI 17.6.1 |
| Anclaje | Arrancamiento del concreto en tracción (grupo) | ACI 17.6.2 |
| Anclaje | Extracción — pullout (cabeza o gancho) | ACI 17.6.3 |
| Anclaje | Desprendimiento lateral, si `ca_min < 0.4·hef` | ACI 17.6.4 |
| Anclaje | Acero en cortante (con factor 0.80 por mortero) | ACI 17.7.1 |
| Anclaje | Arrancamiento del concreto en cortante | ACI 17.7.2 |
| Anclaje | Pryout | ACI 17.7.3 |
| Anclaje | Interacción tracción-cortante | ACI 17.8 |
| Detallado | Distancia del perno al borde | AISC Tabla 14-2 / J3.4 |
| Soldadura | Ala, alma o perímetro; depósito y metal base; tamaño mínimo | AISC J2.4, Tabla J2.4 |
| Llave | Aplastamiento, flexión, cortante, soldadura, breakout | ACI 17.11, AISC F11/J2 |
| Rigidizador | Geometría, esbeltez, flexión, cortante, dos soldaduras | AISC B4.1a, F11, J2 |
| Perfil | Esfuerzo normal combinado y cortante en la base | AISC H1, G2 |
| FEM 3D | tracción máxima por perno, presión de contacto, von Mises promediado en la placa, soldadura por zona | AISC J3.6, J8, J2.4 / criterio del programa |

Opciones globales: concreto fisurado/no fisurado, condición A/B de refuerzo
suplementario, diseño sísmico (ACI 17.10 por combinación, ver *Diseño sísmico*), concreto liviano λa,
y descuento de la fricción placa-mortero del cortante en pernos.

---

## 3.bis  Memoria detallada (el "modo CalcPad")

La pestaña **Memoria** muestra el cálculo completo paso a paso. Cada línea
tiene cuatro partes:

```
fp,max = φc·Pp / A1 = 8,651 / 312,257 = 27.70 MPa          [AISC Ec. J8-2]
  símbolo   fórmula     sustitución      resultado           referencia
```

No es un texto redactado aparte que pueda quedar desfasado: son los mismos cálculos
los que van registrando sus pasos mientras corren, así que la memoria y los números
de la tabla de verificaciones no pueden divergir. Todo sale en las unidades de
trabajo del proyecto, y las verificaciones aparecen marcadas con su D/C en verde o
rojo dentro de la sección que les corresponde.

Se incluye como anexo en los reportes (PDF y Word).

## 4. Salidas

- **Memoria de cálculo PDF** — generada directamente, sin necesidad de tener Word
  instalado. Mismo contenido que la versión en Word, con la tabla de tensiones por
  perno incluida.
- **Memoria de cálculo Word** — datos de entrada, desarrollo del equilibrio de DG1,
  tabla de verificaciones con los D/C en rojo cuando no cumplen, avisos, resumen
  del modelo 3D (soldadura y pernos), la placa aislada en planta con von Mises de ambas caras, presión de
  contacto y deflexión, y anexo con planta y elevación.
- **Imágenes PNG** sueltas.
- **Modelo 3D para Gmsh/CalculiX** (`.geo` y `correr_3d.py`).
- **Proyecto `.scp`** (JSON legible) para reabrir o correr por lotes.

Todos los reportes salen en el sistema de unidades que haya elegido en la pestaña
Proyecto, incluida la tabla de verificaciones.

---

## 5. Alcance y limitaciones

Léalas antes de firmar nada con esto.

1. **La tabla de perfiles integrada debe verificarse** contra el Manual AISC, o
   mejor, reemplazarse importando la base oficial v14.1. Es un subconjunto
   transcrito, no la base certificada.
2. **Placa circular**: las fórmulas cerradas usan el cuadrado equivalente de igual
   área (`Leq = 0.8862·Dp`). Es una aproximación de diseño; el modelo 3D sí
   modela el contorno circular real.
3. **Rotaciones distintas de 0° y 90°**: las fórmulas de DG1 usan el rectángulo
   envolvente del perfil girado. Conservador, pero conservador.
4. **Momento biaxial**: `Muy` entra en el esfuerzo del perfil, en la soldadura y en
   el modelo 3D, pero el equilibrio cerrado de aplastamiento de DG1 es uniaxial (usa
   `Mux`). Con biaxial importante, gobierne por el 3D.
5. `ψec,N` y `ψec,V` de ACI se dejan en 1.0; si la resultante de tracción o el
   cortante son excéntricos respecto al grupo, ajústelos a mano.
6. No se verifica: fatiga, efecto de palanca (*prying*) por flexibilidad de la
   placa, anclajes post-instalados adheridos, ni el refuerzo del pedestal.
7. El modelo 3D es **lineal elástico** con contacto y pernos unilaterales (resortes). No hay
   plasticidad ni pandeo; la rigidez del cordon es una idealizacion.
8. Diseño sísmico: el programa no calcula QE (viene del modelo del edificio), no suma por usted las fuerzas de las
   conexiones de riostras (AISC 341 D2.6a/b) ni verifica la opción 17.10.5.3(c) (elemento que no fluye); la jerarquía
   dúctil del anclaje (17.10.5.3(a)) se verifica solo si se activa.

---

## 6. Estructura del código

```
run.py                  punto de entrada del motor (--serve / lote / autopruebas)
selftest.py             casos de prueba del motor (placa base); al final corre selftest_nodes.py y selftest_ops.py
selftest_nodes.py       pruebas de los nudos (operaciones, verificaciones, secciones libres, materiales, plantillas)
selftest_ops.py         pruebas de las operaciones generales, la API JSON, el espacio de trabajo y el servidor local
tools/                  make_logo.py (logo e iconos), make_examples.py (ejemplos), node_presets.py (nudos de prueba)
electron/
  main.js, preload.js   proceso principal (arranca el motor, ventana, diálogos de archivo) y puente seguro
  renderer/             interfaz: index.html, css/app.css, js/ (home, editor, opdialog, bpform, libraries, viewer…), vendor/ (three.js)
  tests/smoke.js        prueba de humo con la aplicación real (Playwright)
steelconpro/
  api.py                funciones que expone el motor a la interfaz (libros, operaciones, malla 3D, verificación, FEM, informes, espacio de trabajo)
  server.py             servidor HTTP local (127.0.0.1, con token) que despacha api.py
  scene3d.py            escenas 3D (mallas por pieza) que el visor three.js dibuja
  units.py, materials.py, shapes.py, model.py, geometry.py, design.py, anchors.py   núcleo de la placa base (DG1, ACI 318)
  mesh3d.py, weldfe.py, weld3d.py, fem_checks.py, view3d.py, rep3d.py, params3d.py  modelo sólido 3D (Gmsh + CalculiX) y su postproceso
  explain.py, draw.py, report.py   memoria detallada, dibujos, PDF y DOCX
  sections.py           secciones libres: propiedades exactas (polígonos, círculos, plástico), plantillas del Section Designer
  templates.py          plantillas del usuario
  conn/specs.py         datos del nudo (Member, Operation, Load, Nodo) y listas de operaciones
  conn/ops.py           operaciones generales: placa, pernos, soldadura, corte (geometría, dependencias, verificaciones)
  conn/assembly.py      geometría 3D del nudo: secciones, recorte contra el principal, herrajes, cartelas
  conn/baseplate.py     la placa base como operación (proyecto derivado para el motor DG1/ACI/FEM)
  conn/checks/          verificaciones por código AISC 360-22 de cada operación (motores de fórmulas cerradas y adaptadores)
  conn/fem/             modelo 3D y escena (miniaturas); malla, CalculiX y resultados
  data/                 catálogo AISC (1,660 perfiles), esquema de los datos de la placa base, logotipos e iconos
ejemplos/               tres placas base resueltas y cuatro conexiones de nudo
```

Para tocar el motor sin abrir la interfaz: `python run.py --selftest` corre los casos y
verifica, entre otras cosas, que sin 3D el veredicto sea PENDIENTE y que con 3D (simulado) las fuerzas de
los pernos salgan de el; con `--3d` (o `python selftest.py --3d`) corre ademas el analisis solido de PB-01, la traccion pura
y el respaldo fusionado. `python run.py proyecto.scp --3d carpeta --pdf memoria.pdf` hace el calculo
completo por lotes.

---

## 7. Ejemplos incluidos

| Archivo | Caso | D/C | Gobierna |
|---|---|---|---|
| `PB-01_W14X90.scp` | placa base: W14X90, 22×22×2", 8 pernos Ø1¼", llave de corte (archivo de la versión anterior: abre como conexión con la operación de placa base) | 0.750 | distancia al borde |
| `PB-02_HSS12_rigidizada.scp` | HSS12X12X½, 24×24×2", rigidizadores perimetrales, soldadura CJP | 0.949 | esbeltez del rigidizador |
| `PB-03_poste_circular.scp` | Pipe/HSS16 sobre placa circular Ø30", 12 pernos Ø1½" con gancho en J | 1.000 | aplastamiento del concreto |
| `CN-01_columna_con_vigas.scp` | columna W14X90 intermedia con cuatro vigas (placa extrema extendida, doble ángulo, placa simple, alas soldadas) y una diagonal con cartela | — | verificación por código |
| `CN-02_viga_con_secundarias.scp` | viga principal W24X55 con tres secundarias (placa extrema a ras, placa simple, doble ángulo esviada 60°) | — | verificación por código |
| `CN-03_cordon_con_diagonales.scp` | cordón HSS10X10 con dos diagonales en V y un montante, cartela atornillada | — | verificación por código |
| `CN-04_columna_con_placa_base.scp` | columna W14X90 sobre placa base (datos de PB-01) con una viga a cada lado y una diagonal con cartela | 0.800 | verificación por código |

---

*Los resultados deben ser revisados por un ingeniero responsable. El programa es
una herramienta de cálculo, no un sustituto del criterio profesional.*


## Modelo solido 3D: como se lee la soldadura

Con el modelo de **conectores** (predeterminado) la fuerza del cordon se lee directamente de los resortes
entre el perfil y la placa. Como en la DG1, la compresion se transmite
por contacto y el cordon se verifica a traccion y cortante: f = raiz(max(f_n,0)² + f_l² + f_t²) por unidad
de longitud de cada linea, contra la resistencia del metodo vectorial de AISC J2.4 (con el incremento
direccional si esta activado en la pestaña Soldadura) y, con la suma de las lineas de la pared, contra la
rotura del metal base.

Se reportan dos valores por zona:

- **D/C pico** — el punto mas cargado de la curva suavizada (ventana de 4 veces el cateto). Suele estar donde
  el alma llega al ala o en los extremos: la placa es flexible y la fuerza se concentra ahi.
- **D/C media** — la fuerza de la linea repartida en su longitud, que es lo que supone el calculo de forma
  cerrada.

Con el modelo **fusionado** (respaldo) la union es monolitica y la fuerza se deduce de los esfuerzos del
perfil justo por encima del pie del cordon (franja delgada, integrada en el espesor de la pared):
f_n = t·σzz, f_l = t·τ(z,t), f_t = t·τ(z,n). Ahi los picos incluyen la concentracion de esquina y una
zona sin soldar transmite igual; por eso se prefiere el modelo de conectores.

Verificacion: la reaccion del concreto menos la traccion de los pernos cierra con Pu; con conectores,
ademas, el contacto menos la traccion de los cordones cierra con Pu y la suma del cortante de los cordones
cierra con V.


## Edición libre de las conexiones y malla del FEM

- Las conexiones tipo tienen sus medidas editables: placa simple (alto, ancho, filas × columnas, desplazamiento), doble ángulo (piernas y largo), asiento (piernas y ancho) y placa extrema (ancho, alto, gramil y posición de cada fila de pernos).
- **Convertir en piezas editables** (placa extrema a ras y extendida): la conexión se reemplaza por una placa sobre el extremo del miembro, la soldadura de contorno y un grupo de pernos por fila, con los mismos pernos que la original. Desde ahí se edita cada pieza (forma, aberturas, pernos, soldaduras).
- Pestaña **FEM**: *Configuración del análisis FEM* (calidad y tamaño de malla, contacto, plasticidad, modelo y criterio de soldaduras) y **Generar malla y ver en el visor** (genera solo la malla con Gmsh, la del modelo único, y la muestra en el visor sin resolver). El análisis completo se ejecuta con «Calcular».

## Tipologías de nudo y orden de las operaciones

- **Nueva conexión** (el «+» de las pestañas de conexión y «Nuevo proyecto») ofrece: *En blanco*, **Plato base** (columna sobre placa base con diagonales y cartelas), **Nodo de columna intermedia o superior** y **Nodo de vigas** (dos miembros que se cruzan). Cada una arma los miembros, las operaciones y unas cargas de partida; todo queda editable. Los campos con unidades del formulario están en las unidades del proyecto que se crea (también desde el inicio).
- Las operaciones se aplican **en el orden de la lista** (flechas de subir y bajar en el árbol). Un miembro puede tener varias conexiones: crear una nueva ya no borra la anterior.
- El miembro conectado se mueve sobre su propio eje con *Desplazamiento sobre su eje* (reemplaza al retranqueo del extremo).
- **Soldadura**: se elige un elemento principal (miembro, placa o ángulo) y cualquier número de elementos a los que se suelda, cada uno por la cara que toca o la que se elija. En las conexiones a momento se dibuja la soldadura de la viga y se elige su tipo por cara (ala superior, ala inferior y alma).
- Placa extrema y asiento: *Alinear la placa a* la cara del principal, al miembro conectado o a otro miembro. Cartela: largo, ancho de la base, ancho de la punta y corte de esquinas.
- **Cubo de vistas** (arriba a la derecha del visor, en lugar de los botones Iso / Planta / Frontal / Lateral): tocar una cara da esa vista (superior, inferior, frontal, posterior, izquierda, derecha); tocar una arista o una esquina da una vista oblicua con giro libre; el botón de la casa vuelve a la isométrica.
- **Ratón en el visor**: botón izquierdo = mover (pan); rueda apretada = girar; rueda = zoom; **botón derecho** = menú con las acciones del miembro (editar, agregar operación, designar como principal, eliminar), de la operación (editar, subir, bajar, agregar, eliminar) o del espacio vacío (agregar operación o miembro, ajustar, vista isométrica).
- **Plano de trabajo** (operación, en «Referencias»): plano con su ubicación en el espacio (punto y normal por azimut y elevación) que se dibuja translúcido. **Alinear cara** (solo con clic derecho sobre un miembro conectado → «Alinear una cara a…»): mueve el miembro, con su conexión, hasta que una de sus caras (ala, alma o extremo) quede en el plano de la cara de otro miembro, de una placa o de un plano de trabajo, a la distancia que se indique; se puede crear el plano nuevo desde la misma ventana.

- **Placa simple en dos placas:** la casilla «Dos placas, arriba y abajo» (aparece solo cuando el soporte es vertical, con «Hasta el interior de las alas») saca la viga del principal, deja la placa de pernos y agrega una placa arriba y otra abajo, soldadas al alma y a las alas del principal; se controlan la distancia libre entre ellas y su espesor.

- **Soldadura revisada:** el espesor de las verificaciones (cateto mínimo y máximo) sale de las partes realmente unidas (cara de ala o alma, placa o ángulo) y se verifica cada elemento al que se suelda; el formulario muestra los espesores y el cateto mínimo AISC J2.4 con un botón para usarlo; no se repiten elementos en «Se suelda a»; un ángulo o placa se suelda por la cara donde se apoya; el orden de cálculo respeta las dependencias de la soldadura.
- **Recorte con soldadura:** la operación «Recorte contra otro elemento» tiene la opción «Soldar el contorno del miembro recortado» (cateto y tipo propios).
- **Placa de corte con dos placas (arriba y abajo):** la placa de corte se apoya entre las dos placas y se suelda a ellas; las placas quedan por defecto alineadas con el centro de las alas de la viga conectada (distancia ajustable) y se sueldan a la columna con su propio cateto.
- **Soldaduras:** en todas las operaciones con soldadura se elige el tipo (filete, CJP o PJP) y, para filete, el lado (ambos, solo lado 1 o solo lado 2; en las alas de la viga, 1 = exterior y 2 = interior). Ya no se dibuja cordón en el canto de las alas.
- **Revisión de geometría:** pestaña «Geometría» del panel derecho (y `geometry_check` en la API): piezas que se cruzan, cordones que no tocan a sus dos piezas, pernos fuera de pieza / con agarre incompleto / sin distancias mínimas, piezas sin unión al principal y recortes que eliminan toda la pieza. `python3 tools/geocheck_ejemplos.py` la corre sobre los ejemplos y `python3 tools/barrido_geometria.py` sobre un barrido de conexiones, perfiles y orientaciones.
- **Cartelas (11 dic):** en la tipología «Plato base» la altura de las diagonales se mide desde el centroide de la columna sobre la placa base y acepta 0 (antes se subía a 8 in sin aviso). Cuando la cartela es perpendicular a la cara del apoyo, sus bordes paralelos al miembro llegan hasta la cara (sin pico por debajo ni escalón por encima) y no entra más de EMBED en el apoyo; cerca de la placa base baja hasta ella y se suelda a la placa (tramo de al menos 2 in desde la cara). El revisor avisa (código «ancla») cuando una cartela o placa cae sobre la tuerca o arandela de un ancla de la placa base. La ranura del tubo termina donde termina la cartela y la pared ranurada es una sola pieza con muesca (sin juntas visibles). Prueba: `selftest_geo_entrada.py` (sección Plato base).
- **Validación de datos de entrada** (`conn/validate.py`, prueba `selftest_geo_entrada.py`): el motor ya no «corrige en silencio» lo que se le pide. Las operaciones rechazan `n_bolts`/`n_cols`/`rows`/`cols` < 1 o no enteros, espesores y largos ≤ 0 y separaciones de pernos menores a 2.4·d, el mínimo que el motor dibuja (`bolt_s`, `bolt_g`); las placas rechazan una cara que no existe en el elemento (el mensaje lista las caras válidas); los miembros rechazan `gap` < −0.5 in, ángulos fuera de rango, perfiles que no están en el catálogo y los números no numéricos; las tipologías validan perfiles, tipos y rangos de sus parámetros. Si un archivo trae valores fuera de rango, `revisar_geometria` los reporta como **error** («entrada») en lugar de dibujar otra cosa. Cartelas y placas simples contra Pipe/HSS circular se rechazan (no se arman). Holgura: el motor deja siempre 0.5 in entre el extremo del miembro y el principal, así que `gap = 0` da 0.5 in y `gap = −0.5` hace que toque. `desplazamiento_lateral` actúa perpendicular al miembro (`desplazamiento` va en el plano de la sección del soporte). El acero por omisión sigue a la familia del perfil (HSS-R/HSS-C → A500 Gr.C, Pipe → A53 Gr.B, L/C → A36, W/WT → A992). La tipología «vigas» deja la viga principal horizontal (el ángulo es el de las diagonales). Avisos de práctica: placa simple de más de 20 in y asiento sin ángulo superior. El revisor además marca **error** cuando una pieza atraviesa la pared de un tubo sin ranura («atraviesa») y **aviso** cuando un perno cruza el vacío del tubo («perno-tubo»). Una conexión nueva hereda las unidades de la anterior del proyecto.
- **Cartelas:** se recortan contra el miembro principal (no lo atraviesan) y se sueldan a él; la diagonal inclinada se retrasa hasta no penetrar el principal; una diagonal tubular lleva ranura para la cartela; la cartela soldada al miembro lleva sus cordones.
- **Recorte de placas:** «Recorte contra otro elemento» también corta una placa con el plano de una cara (más holgura); por defecto se conserva el lado donde está la placa y se puede invertir. Sus bordes, cordones y pernos usan el contorno recortado.
- **Biblioteca de ejemplos típicos de edificios:** `ejemplos/TP-V01…V30` (vigas: placa simple, doble ángulo, asiento, placa extrema, alas soldadas, nudos de 2–4 vigas, esviajes y pendientes), `TP-A01…A30` (arriostramientos, cartelas de esquina, chevron/K/X, armaduras, tipologías de nudo) y `TP-G01…G16` (empalmes, rigidizadores, cap plate, ménsula, rodilla de pórtico, placas con huecos y recortes, modos de soldadura); cada carpeta de generador (`tools/ejemplos_*.py`) y su `TP-*_INDICE.md` los describen. `python3 tools/capturas_ejemplos.py <carpeta>` genera una captura por ejemplo y un tablero.
- **Bloque de concreto** (Referencias): soporte para placas, ángulos y pernos (anclajes); **asiento rigidizado** (casilla en el asiento); recorte contra el volumen de otro elemento; placas sobre tubos redondos por nervio sobre la generatriz; cartela central de X; diagonales de ángulo y canal.
- **Rotaciones liberadas en el nudo:** cada miembro conectado puede liberar T, My y Mz en su extremo del nudo (automático según la conexión: placa simple, doble ángulo, asiento y cartelas no transmiten momento; placa extrema y alas soldadas sí). Un giro liberado queda en 0 (bloqueado en «Cargas»), no entra al equilibrio ni a las verificaciones, y se conserva el momento de la excentricidad respecto del eje del principal. Los valores de las cargas son siempre los del extremo que llega al nudo (sin trasladarlos por el largo del miembro); las flechas se dibujan en el extremo opuesto por claridad.
- **FEM en el visor:** el botón «Calcular» es grande y está arriba del panel derecho. Al pulsar «Ejecutar análisis» aparecen en la barra superior del visor el botón de la malla y los cortes del tramo modelado (rectángulos magenta «Corte FEM · miembro»); al terminar, los selectores de caso, resultado, deformada y pieza. Se quitaron las secciones «Ver el modelo mallado» y «Ver resultados» del panel del nudo; cualquier cambio del modelo oculta de nuevo las herramientas.
- **Placa base:** opción «Soldadura de la columna a la placa» («Modelar aquí» / «No modelar»: la define la operación de soldadura) y cordones de los rigidizadores modelados (rigidizador–placa y rigidizador–columna) en el visor y en el FEM de la placa base. El FEM del nudo no incluye la placa base (se analiza aparte): sin resortes solo-compresión ni anclajes embebidos en ese FEM un apoyo rígido permitiría tracción en la placa.
- **Recortes y posiciones:** el recorte puede soldarse (solo donde la pieza toca al elemento que corta) para miembros, placas y ángulos, contra una cara, el volumen de otro elemento o a inglete; las placas y los ángulos pueden referenciar su posición a la cara de otro elemento.

## Modelo único, largo automático y un solo botón de análisis
- **Un solo botón de análisis:** «Calcular» (arriba del panel derecho) hace las verificaciones de fórmulas cerradas y lanza el análisis del modelo de placas con CalculiX para todos los casos de carga (en segundo plano); al terminar, el visor pasa a la malla con el esfuerzo de von Mises sobre la deformada (ver «Análisis del modelo de placas»). El botón de la pestaña FEM solo genera y muestra la malla. Los botones de la malla y los selectores de caso, resultado, deformada y pieza están en la barra superior del visor. Un cambio del modelo descarta la malla o los resultados mostrados y los análisis en curso.
- **Un solo modelo FEM con placa base:** el FEM del nudo incluye la placa base y sus rigidizadores, con los cordones de la columna y de los rigidizadores. **El concreto no se malla**: bajo la placa hay resortes solo-compresión contra un suelo fijo (un resorte por nodo de la cara inferior; módulo de balasto kv = E/ancho de la placa, con E = 57000·√f'c) y los anclajes son resortes axial (EA/L del largo embebido `hef`, hasta 36 in) y de cortante hacia un punto fijo (se verifican como pernos A307). Condiciones: la placa va en el principal, del lado que equilibra, y no está inclinada; si no, el nudo se apoya en el extremo del principal y una nota lo dice. La llave de corte no se modela (el cortante lo toman los anclajes). Ya no hay un análisis FEM aparte de la placa base en la interfaz.
- **Largo automático:** ya no se edita el largo de los miembros (ni el del principal, ni el «largo modelado» del FEM). Lo fija `Nodo.auto_len()`: el mayor entre 60 in, el doble del mayor peralte o ancho de los perfiles del nudo y lo que pidan las placas y cartelas. El largo dibujado es el que se malla (no hay recortes aparte ni planos de corte del FEM).
- **Modelo de placas (cascarones):** el modelo FEM es de PLACAS, como en IDEA StatiCa: cada pieza se reduce a su superficie media con su espesor (`conn/fem/shellmesh.py`): alas y alma de un perfil I, paredes de un HSS, piernas de un ángulo, placas planas y cartelas (con sus recortes y huecos) y tubos redondos como facetas sobre el radio medio. Los bordes que apoyan contra la superficie de otra placa (alma contra ala, placa soldada contra ala, pared contra pared) se llevan a su superficie media para que compartan arista (malla conforme, unión continua); los agujeros de pernos y anclajes se abren en cada placa que atraviesan. El mallado es de cuadriláteros (Gmsh en un proceso hijo, `run.py --meshs`, 1 hilo). Solo se unen así las placas de una misma pieza o de piezas soldadas entre sí (hay un cordón entre ellas): el talón de un ángulo atornillado que apoya contra el soporte no se suelda. Los cordones son la continuidad de la arista compartida. CN-04 pasa de ~260 000 nodos (sólidos) a ~7 800 (placas).

## Unión de miembro con miembro
- **`Member.attach_to`** («Se une a» en la ficha del miembro): un miembro puede llegar a otro miembro y no solo al principal. `pos`, `off` y `off2` se miden desde el INICIO del miembro de apoyo y en sus ejes (el eje del apoyo y sus ejes de sección). Sirve para armaduras, torres y cordones paralelos: p. ej. un travesaño que llega al cordón de una cara y se recorta contra el cordón vecino (operación de recorte «contra el volumen de otro elemento», con soldadura de contorno).
- El motor arma los miembros con cada padre antes que sus hijos (`Nodo.member_order`); un ciclo, un nombre inexistente o el principal como `attach_to` se tratan como llegada al principal. Renombrar un miembro actualiza a los que llegan a él; al eliminarlo, sus hijos pasan a llegar a su apoyo (conviene revisar su posición). La longitud del principal solo cuenta los miembros que llegan a él.
- **Límites:** las conexiones de catálogo (placa simple, doble ángulo, asiento, placa extrema, alas soldadas, cartelas) solo se arman contra el principal: en un miembro que llega a otro se ignoran con una nota y la interfaz lo avisa; se unen con operaciones generales (placas, ángulos, pernos, soldaduras y recortes). El análisis nodal usa el punto global de llegada como brazo de las cargas (el inicio del apoyo se estima con su separación `gap`). 
- Ejemplo `TP-G22_torre_cuatro_tubos_sobre_placa` (placa con esquinas redondeadas, cuatro cordones, dos aros de travesaños) y prueba `selftest_miembro_a_miembro.py`.

## Corte en boca de pez (tubo redondo contra tubo redondo)
- El recorte «contra el volumen de otro elemento» de un tubo redondo (HSS redondo, Pipe, barra) contra un tubo redondo se hace con el **cilindro** del otro tubo (`Prism.cut_cyls` = (punto del eje, eje, radio, extremo)): cada generatriz del tubo se corta donde cruza el cilindro (al inicio se queda lo que está después de la salida, al fin lo que está antes de la entrada), el extremo se alarga lo necesario para que la boca llegue a todo el cilindro, y la tapa del extremo es la franja de la superficie del cilindro entre la curva exterior y la interior. Vale para tubos perpendiculares, inclinados o con pendiente; la holgura `trim_gap` es el radio extra del cilindro de corte (positiva separa, negativa penetra).
- La **soldadura de contorno** (`trim_weld`) sigue la curva de intersección: sus tramos tienen los dos extremos sobre la pared exterior del tubo y sobre el cilindro (sin la holgura de antes: ya no hace falta un `trim_gap` negativo), con normales hacia el rincón. El revisor de geometría (`prism_mask`/`prism_dist`), el comprobador de mallas cerradas, el mallador sólido (resta del cilindro) y el modelo de placas (facetas con la arista recortada) entienden el corte.
- Solo para tubos redondos contra tubos redondos; con otras secciones el recorte contra un volumen sigue acortando el miembro por su extremo. Ejemplo `TP-G22` (aros de travesaños y una diagonal por cara con boca de pez en los dos extremos) y pruebas en `selftest_miembro_a_miembro.py`.

## Flechas de carga
- Toda flecha de fuerza (cargas de los miembros, cargas del nudo y reacciones) **nace en el elemento**, en su punto de aplicación (extremo libre del miembro), y **sale hacia afuera en el sentido de la fuerza**; su rótulo queda más allá de la punta. Los momentos siguen dibujándose como arcos alrededor del punto. **El tamaño de las flechas es fijo**: depende del tamaño del elemento donde se aplican (0.6 × su dimensión mayor, acotado entre 0.14 y 0.3 de la diagonal del conjunto), nunca del valor de la fuerza; el valor va solo en el rótulo.

## Modo alámbrico del visor
- Botón «Modo alámbrico» (barra del visor): oculta las piezas sólidas y dibuja **cada miembro como su eje** (línea; el principal en azul oscuro, los demás en azul) y el **nudo de análisis como una esfera naranja** con su rótulo, en el origen de las posiciones (`pos = 0` sobre el principal). Los puntos donde un miembro llega a su apoyo fuera del nudo llevan un punto. Se elige un miembro haciendo clic en su eje.
- Se ven las **cargas** de los miembros (en el extremo libre, como siempre) y las **resultantes del equilibrio dibujadas en el nudo**: la **reacción** del principal (verde, fuerza y momento) y la **resultante de las cargas** aplicadas (marrón, la suma de las fuerzas y de los momentos respecto del nudo, de sentido contrario a la reacción). La reacción y la resultante se dibujan **en el mismo nudo en los dos modos**: en el modo normal el nudo de análisis se marca con la misma esfera naranja (visible a través del acero) y la reacción ya no se dibuja en el extremo del principal; con placa base la reacción también se dibuja en el nudo. Los botones de cargas y reacciones de la barra siguen mandando.
- El motor devuelve la geometría en `api.mesh(...)["wire"]` (`Model3D.wire`: nodo y ejes de cada miembro); prueba en `electron/tests/alambrico.js`.


## Análisis del modelo de placas (CalculiX) y resumen de resultados
- **Modelo** (`conn/fem/shellccx.py`): cada placa es un conjunto de elementos S3/S4 con su espesor y el acero de su pieza (normal explícita de la placa en sus nodos; las astillas de área nula se omiten). Las piezas soldadas comparten nodos; si un cordón une piezas que no comparten nodos (placa apoyada de plano, boca de pez), los nodos de una se atan al promedio ponderado de los tres nodos más cercanos de la otra. **Pernos**: el borde del agujero de cada placa del paquete es un cuerpo rígido con su nodo en el eje; resortes de cortante (3500·db² kip/in) entre placas consecutivas y uno axial solo-tracción (EA/L) de cabeza a tuerca. **Contacto** solo-compresión entre placas paralelas de un paquete atornillado. **Concreto**: bajo la placa base o bajo una placa que apoya de plano sobre un «Bloque de concreto», resortes solo-compresión (kv = 57000·√f'c / ancho de la placa); los pernos que entran a un bloque son **anclajes** a punto fijo en su extremo embebido (si la placa NO apoya en el concreto, p. ej. sobre tuercas de nivelación como en TP-G22, trabajan a tracción y compresión). Si el principal llega a una placa apoyada o anclada en el concreto, su extremo no se empotra: el apoyo es el concreto. **Cargas**: las del análisis nodal en el extremo libre de cada miembro (cuerpo rígido); **apoyo**: el extremo del principal que equilibra.
- **Solución**: problemas lineales con conjunto activo (pernos comprimidos y contactos que se separan se desactivan, con una rigidez residual mínima para que una pieza con una sola fila de pernos no quede como mecanismo) y, si el esfuerzo de von Mises **promediado** en un radio del orden del espesor pasa de φ·Fy, un paso elasto-plástico (límite φ·Fy, 8 minutos como máximo; si no converge se muestran los resultados elásticos con un aviso). La malla se hace una vez y se resuelve cada caso de carga.
- **Resultados en el visor**: esfuerzo de von Mises en las caras (extrapolado desde los puntos de integración de las dos capas del cascarón), deformación plástica equivalente (límite 5 %) y desplazamiento, sobre la deformada (escala automática ≈ 4 % del tamaño del modelo, o ×1 … ×200), por caso y por pieza.
- **Verificaciones de los componentes** (`conn/fem/shellchecks.py`): miembros (esfuerzos locales en la zona de la conexión, sin los extremos donde se aplican cargas y apoyos) y placas: von Mises promediado ≤ φ·Fy si todo queda elástico (el pico puntual se informa), o deformación plástica ≤ 5 %; pernos: cortante por plano (J3.6), tracción con cortante concomitante (J3.7) y aplastamiento/desgarramiento en cada placa con la distancia al borde en la dirección de la fuerza (J3.10); soldaduras: fuerza por unidad de largo que transmite la placa junto al cordón (membrana + flexión, repartida entre los cordones de ambos lados) ≤ φ·0.60·FEXX·0.707·w (J2.4); anclajes: acero a tracción, cortante e interacción (ACI 318-19 17.6.1, 17.7.1, 17.8). Por componente se conserva el caso que gobierna. Las fuerzas que se escriben a mano en las operaciones generales siguen usándose en sus verificaciones de fórmulas cerradas.
- **Resumen estándar** (pestaña Resultados): las verificaciones se agrupan por **categoría** (Miembros, Placas, Pernos, Soldaduras, Anclajes y concreto, Otras) y dentro de cada una por **componente** (pieza, grupo de pernos, par de piezas soldadas u operación de fórmulas cerradas, marcado «FEM» o «fórmulas»), con el D/C máximo y la verificación que gobierna; la vista «Por operación» sigue disponible. El informe PDF/Word incluye las verificaciones del análisis vigente.
- Pruebas: `selftest_fem_placas.py` (`--rapido` sin CalculiX) y `electron/tests/analisis.js`.

## Claude Desktop (servidor MCP): conexiones por chat
- **Qué hace:** Claude Desktop puede crear conexiones, modificarlas, analizarlas (fórmulas cerradas y modelo de placas con CalculiX) y darle los resultados, imágenes e informe por chat. Usa la misma API del motor que la interfaz, así que los resultados son los de la aplicación; los proyectos se guardan en su carpeta de trabajo y se abren en la aplicación.
- **Conectar:** en el inicio, «Asistente → Conectar con Claude Desktop» agrega `steelconpro` a `claude_desktop_config.json` (Windows: `%APPDATA%\Claude\`; conserva los otros servidores y deja un respaldo `.bak`) con la carpeta de trabajo actual. Como la aplicación portable se descomprime en una carpeta temporal distinta cada vez, el motor se copia a `%LOCALAPPDATA%\SteelConPro\claude-engine` y Claude Desktop usa esa copia; después de instalar una versión nueva, use «Actualizar la conexión». Reinicie Claude Desktop después de conectar. Sin la interfaz: `SteelConPro-engine.exe --mcp-install`; a mano: `{"mcpServers": {"steelconpro": {"command": "<ruta>\SteelConPro-engine.exe", "args": ["--mcp", "--root", "<carpeta de trabajo>"]}}}`. En desarrollo: `python run.py --mcp`.
- **Herramientas** (`steelconpro/mcp_server.py`, lógica en `steelconpro/chat.py`): proyectos (`listar_proyectos`, `abrir_proyecto`, `nuevo_proyecto`, `guardar_proyecto`, `listar_conexiones`, `seleccionar_conexion`, `nueva_conexion` con tipología opcional); catálogo (`buscar_perfil`, `tipologias`, `operaciones_disponibles` con parámetros, valores típicos y opciones); modelado (`definir_principal`, `agregar_miembro` / `modificar_miembro` / `eliminar_miembro`, `agregar_operacion` / `modificar_operacion` / `eliminar_operacion`, `configurar_placa_base`, `definir_cargas`, `describir_conexion`, `revisar_geometria`, `analisis_nodal`); análisis (`calcular`, `estado_analisis`, `resultados` por categoría, componente o solo lo que no cumple); salidas (`generar_informe` PDF/Word, `imagen` del modelo o de los esfuerzos, la deformación plástica o el desplazamiento sobre la deformada).
- **Reglas:** las entradas van en in, kip, kip·in, ksi y grados (Claude convierte si se le dan mm, kN o MPa); los resultados salen en las unidades de la conexión. Cada parámetro se valida antes de aplicarse (perfiles del catálogo, aceros, opciones, miembros existentes): un error vuelve con las opciones válidas para que Claude lo corrija. Después de cada cambio se devuelve la revisión de geometría. `calcular` da en el acto las verificaciones de fórmulas y lanza el análisis de placas en segundo plano; Claude consulta `estado_analisis` hasta que termina y luego pide `resultados`.
- Si tiene abierta en la aplicación la misma conexión que Claude cambia, vuelva a abrirla para ver los cambios.
- Pruebas: `selftest_mcp.py` (cliente MCP real por stdio; `--rapido` sin esperar el análisis) y `electron/tests/claude.js` (botón de conexión). El motor compilado se comprueba en GitHub Actions con `--mcp-check`.

## Punto de aplicación de la carga (análisis)
- En la ficha de cada miembro conectado, «Punto de aplicación de la carga (análisis)»: dónde actúan sus acciones de «Cargas» en el **análisis del modelo de placas**. «En el extremo del elemento»: donde el eje del miembro llega al nudo (los pernos reciben además el cortante por la distancia al nudo). «En los pernos»: en el centro de los pernos que atraviesan al miembro (si es soldado, en el centro de sus cordones). «Automático» (por omisión): en los pernos para placa simple, doble ángulo, asiento y cartelas; en el extremo para placa extrema, alas soldadas y uniones generales.
- **Solo cambia el análisis**: las flechas del visor (normal y alámbrico) y las verificaciones por fórmulas siguen igual. Ejemplo: viga W18X35 con placa simple de 4 pernos y 30 kip: en los pernos, cada perno toma 7.5 kip (cortante puro); en el extremo, el más cargado toma 31.2 kip.
- El contacto entre placas atornilladas actúa solo en la dirección normal a las placas (cada resorte va del nodo a su proyección sobre la otra placa): las conexiones atornilladas giran con su flexibilidad real (doble ángulo, placa extrema sobre el alma de una viga) y el cortante lo toman los pernos.
- En el servidor MCP, el campo `load_at` de `modificar_miembro`.

## Diseño sísmico de conexiones a momento
- **Ficha de la viga → «Diseño sísmico de la conexión»:** distancia entre rótulas plásticas Lh y cortante de gravedad en la rótula (1.2D + 0.5L + 0.2S). Son los datos de la conexión precalificada (Mpr, Vu = 2·Mpr/Lh + Vgravedad).
- **Combinaciones con sobrerresistencia:** con el diseño sísmico activo (AISC 341), el generador limita en los casos Ωo el momento de cada miembro a 1.1·Ry·Fy·Z (eje fuerte y débil) y, si la ficha da Lh, el cortante a 2·(1.1·Ry·Fy·Z)/Lh + el cortante de gravedad; el caso lleva «(lím. capacidad)». Antes, con Ωo·QE, se pedía a la viga más momento del que puede desarrollar.
- **Placa extrema con filas a medida** (`ep_rows`, p. ej. 8 pernos por ala en disposición 8ES): la verificación usa las filas, pfo, pfi y la distancia al borde tal como se dibujan (antes suponía siempre una fila por fuera y una por dentro de cada ala). Sigue siendo la aproximación de T equivalente por fila (sin rigidizadores); para el procedimiento completo use la placa precalificada DG4 (abajo).
- Prueba: `selftest_sismo_conexion.py` (conexión 8ES armada por chat).

## Reporte de cálculo (PDF y Word)
- El informe («Informe» → PDF o Word) sigue este orden: **1. Datos de entrada**; **2. Secciones de los perfiles** (dibujo real de cada sección usada, incluidas las del Section Designer, con sus medidas, y una tabla de A, Ix, Iy, Zx y Zy); **3. Modelo del nudo** (isométrico **frontal** y **posterior**, con los nombres de los miembros); **4. Modo alámbrico** (isométrico con los ejes de los miembros, el nudo de análisis, las acciones de los miembros, la reacción y la resultante, uno por caso de carga, y la tabla del equilibrio del nudo); **5. Análisis por elementos finitos** (malla del modelo de placas, **von Mises con la malla** y **deformada con la malla**, con su escala de colores y el valor máximo); **6. Resumen de resultados** (por caso: nodos y elementos, desplazamiento y von Mises máximos; tabla de **placas y miembros** con espesor, Fy, von Mises en la zona de la conexión y pico, σ/φFy, deformación plástica y desplazamiento máximo de cada pieza; **pernos** por grupo y los 40 más exigidos con V, T, φVn, φTn y D/C; anclajes; **cordones** con su fuerza por unidad de largo y D/C); **7. Verificaciones** (D/C), veredicto, casos de carga y avisos; **Anexo A** (ecuaciones) y **Anexo B** (dibujos).
- Las partes 5 y 6 salen del análisis por elementos finitos vigente: presione **«Calcular»** antes de generar el informe; si no hay análisis, el informe lo dice (y la aplicación avisa al terminar de guardarlo). Con varios casos de carga, el informe trae la malla una vez y los resultados de cada caso.
- Las imágenes se dibujan en el motor (z-buffer propio y matplotlib), sin depender del visor; la tipografía es DejaVu Sans (acentos y letras griegas). Código: `conn/report_figs.py` (figuras y tablas) y `conn/report_conn.py` (documento); prueba `selftest_reporte.py` (`--rapido` sin CalculiX).

## Caras de los componentes de una sección personalizada (Section Designer)
- Una sección libre (Section Designer) se arma con componentes (rectángulos, círculos, tubos, polígonos). En las operaciones generales (placa, ángulo, pernos, huecos, recorte, soldadura entre elementos y posición referenciada), el desplegable de caras de un miembro con esa sección lista **todas las caras de cada componente**, con el número que el componente tiene en la lista del Section Designer, y al final las de la envolvente (por compatibilidad con proyectos anteriores):
  - rectángulo sin girar: `Comp. 5 (Rect.) — Cara +X / −X / +Y / −Y`; rectángulo girado y polígono: `Lado 1, 2, …` (contorno antihorario; la normal sale hacia afuera);
  - círculo y tubo: `Tangente +X / −X / +Y / −Y` (la cara plana tangente en cada punto cardinal);
  - **extremos** de cada componente: `Comp. 5 (Rect.) — Extremo inicio / Extremo fin` (la sección del componente en el plano del extremo del miembro). Una «Soldadura de filete entre elementos» de un miembro contra uno de estos extremos rodea la sección del componente (p. ej. soldadura a tope de dos almas, con tipo CJP), no el contorno de toda la sección.
- La placa se apoya en la cara del componente elegido (por ejemplo, el alma de una de las vigas de una sección doble) y no en la caja envolvente de la sección; la envolvente, además, se calcula ahora respecto del centroide real de la sección (antes suponía la sección centrada en su caja).
- El nombre de la cara incluye el número y el tipo del componente, no sus medidas: cambiar las medidas de un componente no rompe las operaciones que lo usan; borrar o reordenar componentes sí cambia la numeración.
- Ejemplo `TP-V45`: empalme soldado de la viga doble 2×HN600×200×11×17 **a capacidad**, como una sola sección con 2 miembros: placa de ala PL 20×360×500 arriba y abajo sobre las dos alas (filete de 16 mm), **soldadura a tope CJP de cada alma contra la de la otra viga** (abertura de raíz de 2 mm) y una placa de alma PL 20×400×500 exterior por alma (filete de 12 mm), adicional. Las alas desarrollan la capacidad con D/C 0.89; con la placa de alma sola, sin la CJP, los filetes darían D/C 1.5 (gobierna el metal base del alma). Su memoria de cálculo a capacidad (PDF con las capacidades de la viga, las fuerzas de diseño, las verificaciones y el reporte del programa anexo) se genera con `python3 tools/memoria_empalme_viga_doble.py salida.pdf`; prueba `selftest_caras_secciones.py`.

## Textos de los formularios de operaciones
- Los controles segmentados («Función», «Unión al elemento», tipo de recorte) ocupan el ancho del campo y pasan a otra fila si sus opciones no caben (antes se cortaban o se salían del panel); los desplegables «Se une al elemento» y «En la cara» van a ancho completo. `electron/tests/formularios.js` abre los 20 tipos de operación y detecta textos cortados o fuera del panel.

## Empalme de viga con cubreplacas
- Operación **«Empalme de viga con cubreplacas (momento)»** (grupo «Conexión de momento»): une dos vigas (o columnas) I en línea. Al agregarla, el miembro se alinea con el eje del principal y el principal pasa a terminar en el nudo; la junta tiene una separación (`sp_gap`, 1/4 in por omisión). Si el miembro no sigue al principal, el empalme no se arma y una nota lo dice.
- **Placas**: una cubreplaca exterior en cada ala y, con la casilla «Cubreplacas interiores», dos más bajo cada ala, a cada lado del alma (libran el filete alma-ala); dos placas en el alma, una a cada lado.
- **Unión, por separado para las alas y para el alma**: «Atornillada» (dos líneas de pernos en cada ala, `sp_nf` por línea a cada lado de la junta, gramil automático o `sp_gf`; en el alma `sp_cw` columnas a cada lado con las filas que caben) o «Soldada» (filetes en los bordes largos y en el extremo de la cubreplaca sobre cada viga, la exterior 1 in más angosta que el ala; filetes en C de las placas del alma). Con las interiores, los pernos de las alas trabajan en doble cortante. El formulario muestra solo los campos de la unión elegida.
- **Verificación** (`conn/checks/splice.py`, AISC 360-22 y Manual AISC Parte 12): fuerzas del caso en el extremo del miembro o, con «Diseñar también para esta fracción de la resistencia de la viga» (`sp_cap`), al menos esa fracción de φMn y φVn. Las alas se diseñan para todo el momento (Ff = Mu/brazo + |N|/2); el alma, para el cortante con su excentricidad más la parte del momento que toman sus placas por rigidez en la sección de la junta, Mw = Mu·Iw/(Iw + If) (el análisis del modelo de placas muestra ese reparto). Alas atornilladas: cortante de los pernos, aplastamiento y desgarramiento en el ala y en las placas, fluencia y rotura de las cubreplacas, bloque de cortante (placa y ala), compresión de las placas, flexión de la viga con los agujeros del ala (F13.1) y distancia al borde. Alas soldadas: filetes con los cordones transversales (J2-10), metal base, fluencia, rotura, compresión y tamaños mínimo y máximo del filete. Alma atornillada: pernos en doble cortante (método elástico), aplastamiento y desgarramiento con la distancia al borde en la dirección de la fuerza de cada perno, fluencia y rotura por cortante, bloque de cortante y flexión de las placas, rotura por cortante del alma de la viga. Alma soldada: filetes en C (método elástico con el aumento direccional), fluencia por cortante y flexión de las placas, metal base del alma.
- **Análisis del modelo de placas**: el empalme se malla y se analiza como las demás conexiones. En el empalme atornillado los pernos coinciden con el cálculo a mano (pernos de las alas 0.54 frente a 0.55). Con las placas del alma soldadas, la fuerza del filete vertical del extremo de las placas sale con picos que oscilan de un elemento al siguiente (efecto del atado de las placas traslapadas sobre el alma) y queda muy por encima del método elástico: tómela como aviso, no como resultado.
- Ejemplos `TP-V41` (atornillado), `TP-V42` (alas soldadas, alma atornillada) y `TP-V43` (todo soldado, con interiores). `TP-V44`: empalme de una **viga doble** (dos HN600×200×11×17 lado a lado) armado con operaciones generales —cuatro vigas, cubreplacas y placas de alma con «Placa» y sus filetes con «Soldadura de filete entre elementos»— para desarrollar la capacidad de la viga (casos de momento completo y cortante completo); prueba `selftest_empalme.py`; prueba de interfaz `electron/tests/empalme.js`. También por Claude Desktop (`agregar_operacion("Empalme de viga", {...})`).

## Placa extrema precalificada (AISC Design Guide 4: 4E, 4ES, 8ES)
- En «Placa extrema extendida (momento)», el campo **«Precalificada (AISC Design Guide 4)»** = 4E, 4ES u 8ES arma la conexión de la guía (Murray y Sumner, 2.ª ed., 2003): filas de pernos con pfo, pfi, pb (8ES) y de (0 = los de los ejemplos de la guía: 4E/4ES 2, 2, —, 1.625 in; 8ES 1.75, 1.75, 3, 1.25 in), ancho bf + 1 in y gramil 5.5 in si no se dan, y en 4ES y 8ES los **rigidizadores** triangulares en el plano del alma (hst = pfo + de o pfo + pb + de, Lst = hst/tan 30°, espesor el requerido por (3.15) y (3.16) redondeado a 1/16 in si no se da), soldados al ala y a la placa.
- **Verificación** (`conn/checks/endplate_dg4.py`, los 20 pasos del capítulo 3): momento de diseño sísmico Muc = Mpe + Vu·Lp con Mpe = 1.1·Ry·Fy·Zx, Lp = min(d/2, 3bf) (4E) o Lst + tp, y Vu = 2·Mpe/Lh + el cortante de gravedad de la ficha de la viga (o el del caso si no se dan); sin la casilla «diseño sísmico», el momento de cada caso. Pernos sin palanca (φMnp = φ·2·Pt·Σh), espesor de la placa por líneas de fluencia (Yp de las tablas 3.1–3.3), cortante en la extensión (4E), rigidizador (espesor y esbeltez), cortante y aplastamiento de los pernos comprimidos en la placa y en el ala de la columna, soldadura del alma, flexión del ala de la columna (tablas 3.4–3.5, con o sin placas de continuidad), fluencia, pandeo y aplastamiento del alma, fuerza de las placas de continuidad y zona del panel (AISC 360-22 J10.6(a)). El rango ensayado (tabla 3.6 cíclico o 3.7) se informa como aviso.
- **Validación** (`selftest_dg4.py`): reproduce los ejemplos 4.2 (4E A y B), 4.3 (4ES) y 4.4 (8ES) de la guía. Diferencias documentadas: el cortante de los pernos usa Fnv de AISC 360-22 (la guía, las de 1999); en el 8ES la guía redondea Lp ≈ 11.5 in; en el 4E B la guía tiene un error de aritmética en An (6.13 en vez de 5.91 in²); la esbeltez límite es 13.49 (la guía escribe 13.4 y 13.5). Ejemplo: `TP-V39` (8ES del ejemplo 4.4 con diseño sísmico); prueba de interfaz `electron/tests/dg4.js`.
- **Nudo de pórtico especial** (`conn/checks/smf.py`; grupo «Nudo de pórtico especial (AISC 341)» del resumen), cuando hay placas DG4 con diseño sísmico contra una columna W:
  - **Columna fuerte–viga débil** (AISC 341-22 E3.4a): ΣM*pc = n·Zc·(Fyc − Prc/Ag) (n = 2 si la columna continúa, 1 si termina en el nudo; misma sección arriba y abajo) frente a ΣM*pb = Σ(Mpe + Vu·(Lp + dc/2)); Prc = la mayor compresión de la columna en los casos Ωo del nudo (o en todos si no los hay).
  - **Zona del panel** (E3.6e, φv = 1.0): Ru = ΣMuc/(d − tf) − Vc, con Vc = ΣM*pb/H (H = altura del piso de «Diseño sísmico»), frente a Rv de AISC 360-22 J10.6(b) con la deformación del panel (reducido si Prc > 0.75·Py); si no alcanza, el espesor de placa adosada (doubler) que falta. Espesor del alma ≥ (dz + wz)/90 (E3.6e.2).
  - **Placas de continuidad** (detalle): espesor ≥ 0.5·tbf con viga de un lado o ≥ tbf con vigas a los dos lados (E3.6f.2), ancho bs + twc/2 ≥ bbf/3 y espesor ≥ bs/16 (AISC 360-22 J10.8), esbeltez bs/t ≤ 0.56·√(E/Fy), soldadura al alma para la fuerza Fsu de la guía; las soldaduras a las alas son CJP (E3.6f.3, se informa). Si Fsu > 0 y no hay placas, lo indica. Un par de placas de continuidad sirve a las vigas de los dos lados (misma altura y peralte).
  - Estas verificaciones se escribieron según AISC 341-22 y AISC 360-22; **no se han validado contra un ejemplo resuelto** (como sí la placa, contra la Design Guide 4).
- **Plantilla fija «Pórtico especial: placa extrema precalificada (AISC DG4)»**: es un **proyecto favorito** del inicio (Favoritos, carpeta `Plantillas`), que se crea la primera vez que se abre la carpeta de trabajo; si se borra o se quita de favoritos, no se vuelve a crear. No aparece en el diálogo «Nueva conexión». Para un diseño nuevo, duplique el proyecto. Por Claude Desktop: `nueva_conexion(tipologia="smf", parametros={...})`. Contenido (tipología `smf`): columna W y una o dos vigas W a sus alas con placa 4E, 4ES u 8ES diseñada para sismo, placas de continuidad (espesor automático: 0.5·tbf o tbf y ≥ bs/16, redondeado a 1/8 in) y un caso de carga con los momentos de las dos vigas en el mismo sentido (sismo). Parámetros (por Claude Desktop): perfiles, tipo, vigas a los dos lados, nudo de cubierta (la columna termina y se prolonga sobre la viga lo que pida la placa extendida), pernos, espesores, Lh, Vg y altura del piso. Los valores por omisión son los del ejemplo 4.4 de la guía. Ejemplo `TP-V40`; pruebas `selftest_dg4.py` y `electron/tests/plantilla_smf.js`.
