# robot-structural-mcp

<!-- mcp-name: io.github.brdz4/robot-mcp -->

Servidor MCP para Autodesk Robot Structural Analysis. Conecta Codex, Claude Code y otros
clientes MCP con el modelo activo mediante COM (RobotOM). Permite consultar los resultados
y modificar el modelo con ensayo previo.

**Versión del repositorio** · 62 herramientas, 35 de solo lectura

Las fases 4 y 6 se ejecutan desde el código de este repositorio. La instalación desde
PyPI depende de la última versión publicada.

- Fase 4. Masas, diafragmas, sismo estático, torsión accidental, ajuste y revisión sísmica.
- Fase 6. Auditoría de pórticos y equilibrio global.
- Tensiones en barras y flecha diferida.
- Casos modales, espectros NEC-15 o tabulados, espesores y modelos de cálculo de paneles.
- Cortante por capacidad, columna fuerte–viga débil, confinamiento, anclajes y cortante interno del nudo.

> **Versión en pruebas.** Las nuevas verificaciones se ensayaron en pórticos temporales
> en Robot 2026. Trabaja sobre una copia, revisa el ensayo (`dry_run`) antes de aplicar
> cambios y contrasta los resultados con el ingeniero responsable del proyecto.

Probado con Robot 2026 (39.0.1) en español, Python 3.12, `mcp` 2.3.0 y `pythonnet` 3.2.1,
contra un pórtico de prueba y la copia de un edificio real. Las fases 4 y 6 se probaron
en un pórtico temporal con Robot 2026 (39.1.0.12063).

*English:* MCP server for Autodesk Robot Structural Analysis (Windows, COM API). It lets Claude
read the open model and its results, run Ecuadorian seismic code checks (NEC-SE-DS), size
reinforcement per ACI 318-19 and make guarded edits (every write is a dry run first). Status:
in testing but working. Tool descriptions and messages are in Spanish. Apache-2.0 license.
Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Instalación

Requiere Windows, Robot Structural Analysis instalado con licencia y Python 3.12 o superior.
La forma más simple es dejar que `uv` lo instale desde PyPI al registrarlo
(`.mcp.json` en la carpeta del proyecto de Claude Code):

```json
{
  "mcpServers": {
    "robot": {
      "command": "uvx",
      "args": ["robot-structural-mcp"]
    }
  }
}
```

Sin `uv`: `pip install robot-structural-mcp` y usa `"command": "robot-structural-mcp"`.

Desde el código, para desarrollar:

```bash
git clone https://github.com/brdz4/robot-mcp.git
cd robot-mcp
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

y en `.mcp.json`, `"command": "C:/ruta/robot-mcp/.venv/Scripts/robot-structural-mcp.exe"`.

## Herramientas

| Herramienta | Qué devuelve |
|---|---|
| `robot_health` | Si Robot está abierto, versión, proyecto activo, estado de resultados |
| `robot_get_project_info` | Nombre, archivo, tipo de estructura y conteos |
| `robot_list_nodes` | Nudos: coordenadas (m) y apoyo |
| `robot_list_bars` | Barras: nudos, longitud, sección, material. Filtros: selección, sección, piso, columna o viga |
| `robot_list_panels` | Paneles: espesor, material y modelo de cálculo (elementos finitos o solo reparto de cargas, diafragma) |
| `robot_list_storeys` | Pisos: niveles y alturas |
| `robot_list_sections` | Secciones: b, h, área, inercias, coeficientes de inercia agrietada |
| `robot_list_materials` | Materiales: E, ν, peso unitario, resistencia y dónde se usan |
| `robot_list_thicknesses` | Espesores de panel: homogéneos (cm) u ortótropos (tipo y dimensiones) |
| `robot_list_supports` | Tipos de apoyo, grados de libertad fijos y nudos asignados |
| `robot_list_load_cases` | Casos: naturaleza y tipo de análisis |
| `robot_list_combinations` | Combinaciones manuales con sus factores |
| `robot_list_loads` | Cargas de un caso simple: tipo, elementos y valores (kN, kN/m, kN/m²), para auditarlo |

Resultados (`results.py`; requieren el modelo calculado):

| Herramienta | Qué devuelve |
|---|---|
| `robot_get_reactions` | Reacciones por nudo apoyado y caso, y suma por caso (peso, cortante basal) |
| `robot_get_node_displacements` | Desplazamientos y giros de nudos por caso |
| `robot_get_bar_stresses` | Tensiones elásticas en MPa por barra, caso y estación. Extremos de la sección, axial, flexión, cortantes y torsión |
| `robot_get_bar_forces` | Esfuerzos N, V, M, T por barra, caso y estación |
| `robot_get_result_extremes` | Máximo y mínimo de esfuerzos, reacciones o desplazamientos, con ubicación (barra, piso, sección, caso) |
| `robot_get_modal_results` | Periodos, masas participantes, acumulados y modo en que se alcanza el 90 % |
| `robot_get_storey_results` | Tabla de pisos: desplazamientos, derivas, cortantes, masa y centros |
| `robot_get_bar_deflections` | Flecha máxima de cada barra respecto a su cuerda, L/flecha y, si se pide, si cumple L/n |
| `robot_get_panel_forces` | Máximo y mínimo de MXX, MYY, MXY, NXX… en paneles con elementos finitos, con su nudo |

En `robot_get_bar_stresses`, usa por ejemplo `{"selection":"1 9","cases":"1","points":3}`.
Las estaciones son los extremos y el centro. `smax_mpa` y `smin_mpa` corresponden a cada
sección muestreada. La compresión axial es positiva. No se obtiene una envolvente continua.

Verificaciones NEC-SE-DS 2015 y ACI 318-19 (solo lectura, también en modo `ROBOT_MCP_READ_ONLY`):

| Herramienta | Qué verifica |
|---|---|
| `robot_audit_model` | Geometría, conectividad de barras, propiedades, cargas repetidas y equilibrio |
| `robot_check_seismic_model` | Participación modal, cortantes por eje, derivas, P-Δ e irregularidades |
| `robot_check_drifts` | Deriva inelástica ΔM = 0.75·R·ΔE por piso frente al límite (§6.3.9), con la tabla de pisos y con la peor línea de pórtico (la que gobierna sin diafragma rígido) |
| `robot_check_p_delta` | Índice de estabilidad Qi = Pi·Δi/(Vi·hi) por piso (§6.3.8) |
| `robot_check_base_shear` | Cortante dinámico ≥ 80 % u 85 % del estático, y factor de ajuste (§6.2.2) |
| `robot_check_irregularities` | Irregularidad torsional, piso flexible y masa (§5.2) |
| `robot_check_long_term_deflection` | Flecha inmediata, adicional y total bajo carga sostenida en mm (ACI 318-19 §24.2.4.1) |
| `robot_check_rc_members` | Cuantías ACI 318-19 de vigas y columnas rectangulares de hormigón (`design.py`): As superior e inferior, ρ de columna por flexocompresión biaxial y Av/s de estribos |
| `robot_check_capacity_shear` | Cortante por capacidad en vigas y columnas, Av/s requerido y límite de sección (ACI 318-19 §§18.6.5 y 18.7.6) |
| `robot_check_strong_column_weak_beam` | Columna fuerte–viga débil en ambos sentidos de cada plano del nudo (ACI 318-19 §18.7.3.2) |
| `robot_check_confinement` | Longitud, separación, soporte lateral y cuantía de estribos rectangulares en columnas y nudos. Longitud y separaciones en vigas |
| `robot_check_anchorage` | Barras de viga pasantes y ganchos de 90° en nudos, con desarrollo en tracción y compresión |
| `robot_check_joint_shear` | Cortante interno del nudo, área efectiva, resistencia y demanda por plano y sentido |

Ejemplo de `robot_check_long_term_deflection` para una viga de hormigón armado sin preesfuerzo

```json
{"selection":"9","sustained_case":1,"duration_months":60,"rho_prime":0.005,"limit_ratio":240}
```

Usa un caso estático lineal o una combinación SLS lineal con la parte sostenida de las cargas
de servicio. Comprueba los factores, la rigidez efectiva del modelo y que cada barra sea un
vano horizontal completo con z local vertical. Excluye voladizos. Agrupa vigas con igual
ρ′ = As′/(bd) a mitad de vano, en fracción. Para 3, 6, 12 y 60 meses (60 representa 5 años
o más), ξ vale 1, 1.2, 1.4 y 2 según la tabla 24.2.4.1.3. La flecha adicional es la
inmediata multiplicada por ξ/(1+50ρ′). El límite opcional L/n se compara con la suma de ambas.
El ejemplo usa L/240 como criterio de proyecto. La tabla 24.2.2 requiere distinguir las
cargas transitorias y el momento de instalación de los elementos no estructurales.

En `robot_check_rc_members` se pasan las combinaciones últimas, y f'c y fy son datos del
proyecto. Las columnas se resuelven por compatibilidad de deformaciones con las barras
repartidas en el perímetro y la flexión biaxial por el contorno lineal Mx/φMnx + My/φMny ≤ 1,
que es conservador. Los momentos se toman en los nudos. El cálculo de cuantías omite las
secciones no rectangulares y no verifica esbeltez.

R, los factores de escala de cada caso sísmico y el cortante estático (o su coeficiente) son
datos del proyecto que aporta quien llama: las herramientas aplican la fórmula, no eligen esos
valores. No sustituyen la revisión de un ingeniero responsable.

### Diseño por capacidad

Las dos herramientas de `capacity.py` leen resultados vigentes y usan **acero colocado**.
Los ejemplos corresponden al pórtico sintético de `tests/checks_test.py`. Indica las ULS
lineales que cubran ambos signos de cada eje y los extremos de carga axial. Se exige al
menos una combinación con componente sísmica directa. Se admiten barras rectangulares de
hormigón con ejes locales paralelos a los globales, sin articulaciones ni excentricidades.
Las vigas deben ser horizontales con z local hacia arriba y las columnas verticales.
`cover_cm` mide hasta el centro del acero longitudinal.

**Cortante de viga** con `robot_check_capacity_shear`

```json
{
  "bar": 9, "cases": "6to9", "fc_mpa": 28, "fy_mpa": 420, "fyt_mpa": 420,
  "cover_cm": 6, "start_face_cm": 20, "end_face_cm": 20, "phi_shear": 0.75,
  "reinforcement": {
    "start": {"top_cm2": 12, "bottom_cm2": 8},
    "end": {"top_cm2": 10, "bottom_cm2": 7},
    "wu_kn_m": 15
  }
}
```

- Una barra por vano. Las distancias se miden desde cada nudo hasta la cara del apoyo.
  Se suman los Mpr de signo opuesto, en magnitud, se divide por la luz libre y se superpone
  la reacción de la carga uniforme mayorada. Incluye en `wu_kn_m` el efecto sísmico vertical
  aplicable. Se supone flexión simple con dos capas de acero. No usar con cargas puntuales.
- Para la columna 1 cambia las distancias a 0 y 25 cm y usa
  `"reinforcement":{"total_cm2":24,"bars_per_face":3}`. Barras iguales y equidistantes,
  incluyendo esquinas. Se busca el máximo Mpr en el intervalo de Pu de cada cara para
  ambos ejes, sin aplicar la reducción opcional por las vigas.
- Mpr usa 1,25fy y φ=1 por compatibilidad de deformaciones. Gobierna el mayor entre Ve y
  el cortante de análisis en las caras. Se toma Vc=0 conservadoramente. Elige el φ de cortante
  según §21.2. `within_section_limit` verifica el límite de la sección. El Av/s en cm²/m
  requiere revisar por separado ramas, espaciamiento y confinamiento.

**Nudo** con `robot_check_strong_column_weak_beam`

```json
{
  "node": 5, "cases": "6to9", "fc_mpa": 28, "fy_mpa": 420,
  "beams": [
    {"bar": 9, "top_cm2": 12, "bottom_cm2": 8, "cover_cm": 6},
    {"bar": 12, "top_cm2": 12, "bottom_cm2": 8, "cover_cm": 6}
  ],
  "columns": [
    {"bar": 1, "total_cm2": 24, "bars_per_face": 3, "cover_cm": 6, "face_cm": 25},
    {"bar": 5, "total_cm2": 24, "bars_per_face": 3, "cover_cm": 6, "face_cm": 25}
  ]
}
```

Incluye todas las barras conectadas y el acero de losa efectivo en tracción cuando corresponda.
La zona comprimida se modela rectangular. En las columnas `face_cm` ubica la sección donde se
lee Pu. Se toma el menor Mnc de cada columna entre las ULS, incluso si gobiernan casos distintos.
`top_on_side` identifica el lado del eje global con tracción superior (+1 o −1).
Se comprueba ΣMnc ≥ 1,2·ΣMnb con fy nominal, sin φ ni excepciones de cubierta.
La jerarquía de resistencias es independiente del cortante interno y de los anclajes.
Queda fuera la amplificación NEC-SE-HM §4.3.2.

Referencias de cálculo en [ACI 318-19, capítulo 18](https://www.ocf.berkeley.edu/~chiep/wp-content/uploads/2024/01/CE-123-ACI-318-19.pdf#page=305)
y [NEC-SE-HM §4.3.3](https://www.cicp-ec.com/documentos/NEC_2015/NEC_SE_HM_Hormigon_Armado.pdf#page=60).
En las dos herramientas de capacidad se exige 1–3 % de acero longitudinal en columnas.

### Confinamiento y nudos

Las tres herramientas de `detailing.py` son de lectura. Usa estas comprobaciones para pórticos
especiales monolíticos, con barras de Robot completas, rectangulares, centradas y alineadas
con los ejes globales. Se supone hormigón de peso normal y acero longitudinal grado 420
sin recubrimiento epóxico. Los ejemplos usan datos sintéticos. Indica dimensiones del detalle
en **mm**, distancias de los nudos a las caras en **cm** y áreas de acero en **cm²**.

**Confinamiento** con `robot_check_confinement`, §§18.6.4, 18.7.5 y 18.8.3 de ACI y §§4.2.8
y 4.3.4 de NEC-SE-HM.

```json
{
  "bar": 1, "cases": "6to9", "fc_mpa": 28, "start_face_cm": 0, "end_face_cm": 25,
  "hoops": {
    "db_min_mm": 20, "db_max_mm": 20, "tie_mm": 10, "spacing_mm": 80,
    "first_mm": 40, "length_mm": 500, "outside_mm": 120, "lateral_support": true,
    "cover_mm": 40, "legs_y": 4, "legs_z": 4, "hx_mm": 140,
    "perimeter_bars": 8, "supported_bars": 8, "fyt_mpa": 420, "joint_spacing_mm": 80
  }
}
```

Robot entrega la sección y el axial de las ULS en las dos caras. Se usa la mayor compresión.
Las ramas se cuentan en la dirección local indicada y el ancho del núcleo se mide en la perpendicular.
Se aplica el límite NEC de 100 mm en la zona confinada de columna. Para el nudo se mantienen
las mismas ramas y se verifica el área completa sin reducción. Omitir `joint_spacing_mm`
deja sin comprobar el nudo. Si cambia la columna, comprueba los dos tramos por separado.

Para la viga 9 del ejemplo de cortante, usa 20 cm en ambas caras y sustituye `hoops` por

```json
{
  "db_min_mm": 20, "tie_mm": 10, "spacing_mm": 100, "first_mm": 50,
  "length_mm": 1000, "outside_mm": 200, "d_mm": 440, "hx_mm": 180, "lateral_support": true
}
```

Indica el detalle más desfavorable de ambos extremos. Confirma en planos el soporte lateral,
los ganchos sísmicos y la alternancia de amarres antes de indicar `lateral_support=true`.
Para vigas de 800 mm de canto o más indica también `side_spacing_mm`. La verificación
presupone regiones extremas ordinarias sin empalmes, discontinuidades ni rótulas interiores.
Contrasta además el Av/s por cortante con `robot_check_capacity_shear`.

**Anclajes** con `robot_check_anchorage`, §§18.8.2, 18.8.5 y 25.4.9 de ACI y §4.2.7 de NEC-SE-HM.

```json
{
  "node": 5, "beam": 9, "db_mm": 14, "fc_mpa": 28,
  "hook": {"projection_mm": 360, "outside_radius_mm": 56, "tail_mm": 168,
           "far_core_mm": 360, "bent_in_core": true}
}
```

Mide la proyección hasta la tangente exterior del doblez. Debe llegar a la cara opuesta del
núcleo confinado. Para compresión solo cuenta el tramo recto hasta el inicio del doblez.
Repite por diámetro y detalle. Para una barra continua sin doblez omite `hook`. Se exige
una viga opuesta y se verifica el canto del nudo frente a 20 diámetros y la mitad del mayor
canto de viga del plano. No se evalúan cabezas mecánicas ni terminaciones rectas.

**Cortante interno** con `robot_check_joint_shear`, §§15.2.8, 15.4.2.4, 18.8.4 y 21.2.4.4 de ACI.

```json
{
  "node": 5, "fc_mpa": 28,
  "beams": [
    {"bar": 9, "top_cm2": 12, "bottom_cm2": 8, "cover_cm": 6},
    {"bar": 12, "top_cm2": 12, "bottom_cm2": 8, "cover_cm": 6}
  ],
  "column_shears": [
    {"axis": "X", "top_positive_kn": 70, "top_negative_kn": 70, "transverse_detail": false},
    {"axis": "Y", "top_positive_kn": 70, "top_negative_kn": 70, "transverse_detail": false}
  ]
}
```

Incluye el acero colocado y la contribución efectiva de losa en tracción. Para cada eje,
`top_positive_kn` y `top_negative_kn` corresponden al lado de la viga con tracción superior.
Aporta el Vcol en equilibrio con los Mpr de cada mecanismo. El signo es positivo si se opone
a la resultante de las vigas. La envolvente elástica de Robot no determina por sí sola ese Vcol.
En vigas sin axial se calcula Vu = |Σ(1,25fy·As) − Vcol|. La resistencia usa φ=0,85 y la
tabla 18.8.4.3 en SI. Se reconoce continuidad por miembros opuestos en el modelo, sin
acreditar prolongaciones equivalentes. Para considerar el confinamiento transversal hacen falta
dos vigas opuestas con ancho suficiente y confirmar su prolongación y armado con
`transverse_detail=true`. Comprueba también los estribos del nudo.

Fuentes de los criterios en [ACI 318-19, capítulo 18](https://www.ocf.berkeley.edu/~chiep/wp-content/uploads/2024/01/CE-123-ACI-318-19.pdf#page=313)
y [NEC-SE-HM, capítulo 4](https://www.cicp-ec.com/documentos/NEC_2015/NEC_SE_HM_Hormigon_Armado.pdf#page=54).
El ingeniero responsable debe revisar hipótesis y resultados antes de aprobar el diseño.

### Escritura (`writes.py`)

| Herramienta | Qué hace |
|---|---|
| `robot_create_nodes` | Crea nudos por coordenadas; no duplica los coincidentes |
| `robot_create_bars` | Crea barras entre nudos existentes, con sección opcional |
| `robot_define_concrete_section` | Crea o redefine una sección rectangular de hormigón con inercia agrietada |
| `robot_assign_section` | Asigna una sección a barras |
| `robot_define_support` | Crea o redefine un tipo de apoyo rígido |
| `robot_assign_support` | Asigna un apoyo a nudos |
| `robot_define_mass_source` | Convierte cargas gravitatorias en masas XYZ |
| `robot_define_diaphragm` | Vincula nudos de un nivel en UX, UY y RZ |
| `robot_create_static_seismic` | Distribuye V = C·W por altura y peso reactivo |
| `robot_create_accidental_torsion` | Crea dos casos completos con ±5 % de excentricidad |
| `robot_scale_spectrum` | Crea una combinación de respuesta ajustada al cortante mínimo |
| `robot_create_modal_case` | Crea una base modal con el número de modos solicitado, masa propia y amortiguamiento del 5 % |
| `robot_create_spectral_case` | Crea un caso sísmico X o Y con espectro NEC-SE-DS 2015 o una tabla de periodo y aceleración |
| `robot_create_load_case` | Crea un caso simple estático |
| `robot_add_loads` | Añade peso propio, fuerzas en nudos, cargas repartidas en barras o cargas superficiales en paneles |
| `robot_create_combinations` | Crea combinaciones manuales con sus factores |
| `robot_create_nec_combinations` | Genera y crea las combinaciones LRFD de la NEC-SE-CG §3.4.3 (y D+L de servicio) a partir de los casos D, L, Lr, W, Ex y Ey; `seismic_scale_x/y` aplica la escala del espectro cuando va en las combinaciones (p. ej. I·g/R) |
| `robot_define_panel_thickness` | Define un espesor homogéneo constante en cm con un material existente |
| `robot_define_panel_calc_model` | Define una lámina de elementos finitos o un panel de reparto en una o dos direcciones, con diafragma opcional |
| `robot_create_panel` | Crea un panel plano por su contorno, con espesor y modelo de cálculo existentes |
| `robot_delete_elements` | Borra barras, nudos, paneles o casos y combinaciones |
| `robot_delete_loads` | Borra cargas de un caso por su índice en `robot_list_loads` |
| `robot_set_structural_type` | Convierte barras en columnas o vigas (objeto constructivo); `AUTO` decide por geometría: vertical = columna |
| `robot_create_storeys` | Crea los pisos y asigna a cada uno sus columnas y las vigas de su nivel superior |
| `robot_create_axis_grid` | Traza y activa una malla de ejes (p. ej. 1, 2, 3… en X y A, B, C… en Y); en Z, los pisos |
| `robot_run_calculation` | Lanza el cálculo y espera |
| `robot_save_project` | Guarda o «guarda como» |

Reglas de toda escritura:

1. `dry_run=true` por defecto: valida y devuelve el plan sin tocar el modelo. Se aplica con
   `dry_run=false`.
2. Si el modelo tiene resultados vigentes y el cambio los invalida, hace falta además
   `discard_results=true`. Las combinaciones no invalidan resultados; todo lo demás sí.
3. Se valida antes de escribir y se relee lo escrito. Si algo no cuadra, la herramienta falla.
4. No hay deshacer: guarda antes de cambios grandes. El borrado se niega a dejar el modelo
   incoherente. Protege nudos de barras y vínculos rígidos, casos usados por combinaciones o
   fuentes de masa y cargas que Robot genera al repartir paneles.

### Fase 4 · Preparación sísmica y revisión del modelo

Usa los datos del proyecto según [NEC-SE-DS 2015, capítulo 6](https://www.cicp-ec.com/documentos/NEC_2015/NEC_SE_DS_Peligro_Sismico.pdf#page=63).
El siguiente ejemplo es un pórtico sintético. Revisa cada ensayo antes de aplicar.

1. Para un piso rígido de barras usa `robot_define_diaphragm` con
   `{"name":"D1","primary":5,"secondary":"6to8"}`. Repite por nivel antes de crear el caso modal.
   Vincula UX, UY y RZ. Evita superponerlo a vínculos o diafragmas de paneles.
   Con vínculos, el caso modal nuevo usa matriz de masas coherentes. Si ya existe uno con
   masas concentradas, revisa sus parámetros en Robot antes de añadir el vínculo.
2. `robot_define_mass_source` añade conversiones de cargas en −Z a las masas XYZ.
   Por ejemplo, `{"factors":[{"case":2,"factor":0.25}]}` permite ensayar una fracción
   de la sobrecarga. Define los factores según el uso y §6.1.7. Separa el peso propio
   por densidad de las cargas adicionales. Revisa la masa total después del cálculo.
3. Para `robot_create_static_seismic` o `robot_create_accidental_torsion` usa estos datos
   con nombres distintos. Los pesos incluyen la carga reactiva de cada nivel. Ordena los
   pisos desde la base. Indica la coordenada transversal global del centro de masa
   (Y para sismo X, X para sismo Y) y nudos de ambos bordes de la planta.

```json
{
  "name": "Sx", "direction": "X", "period_s": 0.5, "coefficient": 0.12, "base_m": 0,
  "floors": [
    {"nodes":"5to8", "weight_kn":500, "center_m":2},
    {"nodes":"9to12", "weight_kn":500, "center_m":2}
  ]
}
```

   Con V = C·W = 120 kN, la distribución proporcional a w·hᵏ da 40 y 80 kN
   (§§6.3.2 y 6.3.5). Para un ancho de 4 m, las dos variantes desplazan la resultante
   a 1,80 y 2,20 m (§6.3.7). Las fuerzas nodales de los bordes conservan fuerza y momento
   en diafragmas rígidos. Cada variante incluye toda la fuerza lateral positiva. Evalúa
   ambos sentidos en combinaciones. Evita sumar el caso centrado a las variantes.
   Comprueba aparte la amplificación torsional y la excentricidad del análisis dinámico.
4. Crea el modal y los dos espectros reducidos, calcula y llama a `robot_check_seismic_model`.
   Ejemplo para casos 10 y 11, con D+L sin mayorar en el caso 7 y pisos definidos en Robot.

```json
{"x":{"case":10},"y":{"case":11},"static_x_kn":120,"static_y_kn":120,
 "gravity_case":7,"r":8,"irregular":false,"limit":0.02}
```

   Revisa la masa participante, el cortante por eje, la deriva, P-Δ y los indicios
   de irregularidad. Las derivas espectrales por línea son aproximadas.
   `robot_scale_spectrum` con `{"name":"Ex ajustado","case":10,"direction":"X","static_shear_kn":120,"irregular":false}`
   conserva el espectro original y crea una combinación con factor ≥ 1 para el mínimo
   de 80 % o 85 % (§6.2.2). Usa el factor en las combinaciones de diseño o la respuesta
   ajustada, nunca ambos. Para repetir la revisión del espectro original introduce el factor en `x.scale`.

### Fase 6 · Auditoría del modelo

Ejecuta `robot_audit_model` antes y después de calcular. Devuelve recuentos por código,
hallazgos paginados y número de casos contrastados. La geometría usa por defecto 1 mm
de tolerancia y admite hasta 5000 nudos y barras en total. La conectividad se limita
a barras rectas y apoyos nodales. Revisa manualmente las conexiones por paneles y vínculos.
Los giros locales, offsets, materiales distintos y reducciones de inercia son avisos
para inspección. La etiqueta de sección por sí sola no demuestra la rigidez usada.

Compara registros idénticos por caso y selección en fuerzas nodales, cargas uniformes,
fuerzas puntuales en barra y peso propio. Omite los registros generados por Robot y
lista tipos sin comparar. Con resultados vigentes revisa las seis componentes globales
de cargas y reacciones en casos estáticos lineales. Señala residuos superiores al mayor
entre 0,1 % y 1 N o 1 N·m. Un recuento de cero casos indica equilibrio sin verificar.

### Análisis espectral y paneles

Ejemplo de ensayo con **datos sintéticos**. Crea primero una base con `robot_create_modal_case`
y `{"name":"Modos","modes":12}`. Tras aplicar el caso modal, llama a `robot_create_spectral_case`
una vez por eje, cambiando el nombre y la dirección.

```json
{
  "name": "Ex",
  "direction": "X",
  "nec": {
    "soil": "D", "z": 0.4, "fa": 1.2, "fd": 1.2, "fs": 1.5,
    "eta": 2.48, "short_branch": true, "scale": 0.125
  }
}
```

- [NEC-SE-DS §3.3.1](https://www.habitatyvivienda.gob.ec/wp-content/uploads/2023/03/2.-NEC-SE-DS-Peligro-Sismico-parte-1.pdf#page=39).
  El usuario proporciona los coeficientes de sitio. El ensayo incluye T0, Tc y la tabla cada
  0,05 s con ambos quiebres hasta `max_period_s` (4 s por defecto). Verifica que cubra todos
  los periodos del modelo. La rama ascendente es para modos superiores con T < T0. Si el
  fundamental está en ese intervalo, revisa por separado su ordenada de meseta.
- El espectro usa 5 % de amortiguamiento y CQC. Se convierte de g a m/s² con 9,80665.
  Usa `scale=1` para el elástico o I/(R·ΦP·ΦE) para el reducido. Si ya está reducido,
  deja las escalas de las combinaciones en 1. Para una tabla propia sustituye `nec` por
  `"points_s_m_s2":[[0,1],[1,1],[4,0.25]]`. El suelo F requiere un estudio de sitio.
- La API de Robot 2026 puede devolver cero puntos al releer un espectro. Con
  `points_verified=before_save_only` se contrastó cada punto antes de guardar los parámetros
  y se releyeron nombre, dirección, ejes y amortiguamiento. Comprueba la curva en Robot.
- Para `robot_create_panel` pasa los nombres de las etiquetas nuevas como `thickness` y
  `calc_model`. Elige `load_transfer` entre `ANALYTICAL_FINITE_ELEMENTS`, `SIMPLIFIED_ONE_WAY`
  y `SIMPLIFIED_TWO_WAY`, y `diaphragm` entre `NONE`, `RIGID` y `FLEXIBLE`.
  No se sobrescriben etiquetas ni se cambian paneles existentes. Los espesores ortótropos
  y las secciones distintas de las rectangulares de hormigón se definen en Robot.

Unidades: m, cm, cm², cm⁴, MPa, kN/m³; resultados y cargas en kN, kN/m, kN·m, mm, rad y t.
Las listas largas están paginadas (`limit`, `offset`).

## Variables de entorno

| Variable | Efecto |
|---|---|
| `ROBOT_INTEROP_DLL` | Ruta de `Interop.RobotOM.dll` si no está en la instalación estándar |
| `ROBOT_MCP_AUTOSTART=1` | El servidor arranca Robot si no está abierto (por defecto no lo hace) |
| `ROBOT_MCP_READ_ONLY=1` | No registra las herramientas de escritura, cálculo ni guardado (quedan 35) |
| `ROBOT_MCP_TIMEOUT` | Segundos de espera por llamada (120) |
| `ROBOT_MCP_STARTUP_GRACE` | Segundos que debe llevar abierto Robot antes de conectar (40) |

## Pruebas

```bash
.venv\Scripts\python.exe tests\smoke_test.py
```

Con Robot cerrado comprueba el arranque y los errores; con un modelo abierto muestra datos reales
(solo lectura).

```bash
.venv\Scripts\python.exe tests\state_test.py
```

También puedes ejecutar `tests\autostart_test.py` con Robot cerrado para comprobar el arranque desde `robot_health` y provocar un fallo controlado en un lote de cargas. Verifica que quede solo la carga anterior.

Prueba de estados, con Robot **cerrado**: abre su propio Robot, crea un pórtico de 2 pisos, lo
calcula y contrasta reacciones con el peso calculado a mano, lo desactualiza, cierra y reabre
Robot con el servidor en marcha, y al final lo cierra sin guardar (31 comprobaciones, ~3 min).
No requiere tocar nada: verifica que Robot no haga ninguna pregunta. Se niega a empezar si ya hay
un Robot abierto.

```bash
.venv\Scripts\python.exe tests\write_test.py
```

Prueba de escritura, también con Robot **cerrado**: construye el mismo pórtico solo con las
herramientas MCP, lo carga, combina y calcula, contrasta con la cuenta a mano y comprueba los
rechazos (duplicados, números existentes, resultados vigentes) y que Robot no pregunte nada
(58 comprobaciones, ~2 min).

```bash
.venv\Scripts\python.exe tests\checks_test.py
```

Prueba de las verificaciones NEC, con Robot **cerrado**: añade al pórtico dos casos laterales
de valor conocido (uno asimétrico, que provoca torsión) y compara cada verificación con la
misma cuenta hecha a partir de las herramientas de lectura. También prueba cortante por capacidad
y jerarquía del nudo con cuatro combinaciones sísmicas y dos armados distintos. Comprueba
confinamiento, anclajes y cortante interno en esquina, cubierta y nudo interior.

```bash
.venv\Scripts\python.exe tests\seismic_test.py
```

Con Robot cerrado, la prueba crea el pórtico temporal de dos niveles,
contrasta masas, fuerzas y momentos, revisa el ajuste espectral e introduce defectos para
verificar la auditoría. Cierra su propia instancia sin guardar. En Robot 2026 (39.1.0.12063)
pasaron 46 comprobaciones. Se obtuvieron 31,42 t de masa, 120 kN de cortante estático,
momentos de reacción de 216, 240 y 264 kN·m, y cortantes ajustados de 170 kN en X
y 96 kN en Y para las dos referencias de prueba. La auditoría encontró diez avisos
tras introducir los defectos y ninguno en el pórtico inicial.

`tests\make_fixture.py` crea ese pórtico en el Robot abierto, pero **reemplaza el proyecto
activo**: no lo ejecutes con un modelo real sin guardar.

```bash
.venv\Scripts\python.exe tests\offline_test.py
.venv\Scripts\python.exe tests\regression_test.py -v
```

Prueba sin Robot del marcador de modo no interactivo (incluida la escritura simultánea desde
otro chat), del hilo COM ocupado tras un plazo vencido, de la validación estricta de casos, del
filtro de cargas generadas, del generador de combinaciones NEC y de las fórmulas ACI contra
cálculos a mano. También contrasta el exponente de distribución vertical y los solapes
de barras. Las regresiones cubren la cancelación en cola, el bloqueo de sesión,
las selecciones y la reversión de cargas. GitHub Actions ejecuta ambas suites antes de publicar.

```bash
.venv\Scripts\python.exe tests\panel_test.py
```

Prueba de paneles, con Robot **cerrado**: convierte la losa del pórtico en panel de reparto,
le pone 2 kN/m², calcula y comprueba el modelo de cálculo del panel, la lectura de la carga
superficial, las 4 cargas trapezoidales que Robot genera en las vigas (suman los 40 kN de la
losa) y la reacción total de 400 kN (8 comprobaciones, ~1 min).

```bash
.venv\Scripts\python.exe tests\design_test.py
```

Prueba de las herramientas añadidas el 2026-11-12, con Robot **cerrado**, sobre el pórtico con
su losa de elementos finitos. Crea las combinaciones NEC y las relee. Comprueba:

- Tensiones en viga y columna frente a N/A, M/W y 1.5V/A.
- Flecha diferida a 3 meses y 5 años, rechazo de combinación última y de barra vertical.
- La flecha de D+L es la suma de las de D y L.
- Los momentos de la losa salen con ambos signos.
- El As de la viga coincide con el cálculo a mano a partir de `robot_get_bar_forces`.
- La columna queda con la cuantía mínima.
- Un panel nuevo con 3 kN/m² eleva la reacción a 420 kN.
- Cada borrado y cada rechazo funcionan (49 comprobaciones, ~2 min).

Con Robot cerrado, `.venv\Scripts\python.exe tests\spectral_test.py` crea un pórtico temporal,
define una segunda losa, calcula los casos modales y espectrales y contrasta las direcciones
de reacción y la proporcionalidad del cortante al duplicar la aceleración. Cierra sin guardar.

## Evaluación

El 2026-11-10 un subagente (Sonnet) resolvió a ciegas 10 preguntas de solo lectura sobre una copia
de un edificio real: 10 de 10 con 20 llamadas. De sus críticas salieron el filtro
`structural_type` y el contexto de barra en los extremos. Ese juego de preguntas y el guion de
la skill `mcp-builder` se retiraron el 2026-11-12 porque el modelo cambió y sus respuestas ya no
valían; si se quiere repetir, hay que generar preguntas nuevas sobre el estado actual del modelo.

## Cosas que no son obvias

- **Selecciones e idioma.** La sintaxis de selección de Robot depende del idioma: `1to4` en inglés
  es `1A4` en español, y en español `1to4` selecciona *todo*. El servidor acepta `1to10`, `1A10`,
  `1to20By2` y los traduce (`Session._from_text`). Usa espacios para enumerar elementos (`1 5`).
  Para escribir se verifican hasta 20 000 identificadores distintos por selección.
- **Escrituras.** Si vence el plazo en cola, se cancela la solicitud. Si ya comenzó,
  comprueba el modelo antes de repetirla. Las sesiones MCP de un mismo escritorio Windows
  se excluyen durante cada llamada COM, incluidas las lecturas.
- **Lotes de cargas.** Durante la escritura se marca temporalmente la descripción de cada carga nueva y se restaura al terminar. Ante un fallo se intenta retirar en orden inverso cada registro
  creado que siga en su posición original. Si se informa de una reversión incompleta,
  revisa el caso antes de continuar. La reversión no recupera resultados invalidados.
- **Conexión.** `RobotApplicationClass()` tumba el proceso con pythonnet 3. Se instancia por
  ProgID (`create_application`).
- **Un solo hilo.** Toda llamada COM pasa por `on_robot`; el SDK ejecuta las herramientas en un pool.
- **stdout es del protocolo.** Los logs van a stderr; no uses `print` en el servidor.
- **Inercia agrietada: la inercia que reporta la API no dice si la reducción se aplica.**
  Hay dos mediciones que no encajan entre sí y el mecanismo interno de Robot no está aclarado:
  - *Secciones creadas por API* (experimento del 2026-11-11, ya retirado: voladizos contrastados con
    PL³/3EI, en proyectos FRAME_3D y BUILDING, barras tipadas o no): el análisis sigue el valor
    de `GetValue(I_BSDV_IY)`. Coeficiente 0.5 con ese valor reducido da el doble de flecha; el
    mismo coeficiente con ese valor forzado a la inercia bruta da la flecha sin reducir.
  - *Edificio real definido en la interfaz* (una sección de viga con coeficiente 0.5 y
    `GetValue` igual a la inercia bruta): el análisis SÍ usa la inercia reducida. Comprobado tres
    veces sobre una copia: recalcular tal cual y redefinirla con `robot_define_concrete_section`
    y 0.5 dan exactamente el mismo T1; quitarle el coeficiente lo baja un 17 %.
  Consecuencias: `i*_stored_over_gross` es solo informativo y no debe usarse para afirmar que
  falta la reducción; `robot_define_concrete_section` deja la sección en un estado que analiza
  con la reducción aplicada una sola vez en ambos casos; y la única verificación fiable es
  comparar períodos o flechas con y sin coeficiente, en una copia.
- **Etiquetas.** `Labels.GetMany` no devuelve todas (omite espesores ortótropos y su material).
  Usa `_labels()`, que une `GetMany` con `GetAvailableNames` y filtra con `Exist` / `IsUsed`.
- **Pisos.** `CreateByStorey` es fiable para barras; para nudos devuelve números sin sentido.
- **Varias instancias de Robot.** COM se engancha a una sola; trabaja con una abierta.
- **Resultados: unidades y signos.** La API devuelve N, N·m, m, rad y kg. `FX > 0` en barras es
  compresión. En casos espectrales el signo no es físico.
- **Resultados: velocidad.** Cada lectura (`Forces.Value`, `Reactions.Value`…) cuesta unos 10 ms
  por COM, así que cada llamada está limitada a 600 lecturas (`MAX_READS`). Para envolventes se usa
  `Results.Extremes`, que busca dentro de Robot (~50 ms por componente) y coincide con la lectura
  valor a valor.
- **Derivas.** `robot_get_storey_results` devuelve el `dr` de la tabla de pisos de Robot, sin
  amplificar; los factores de norma (0.75·R en NEC) y el de reducción del espectro los aplica quien
  consulta.
- **Resultados desactualizados.** Con estado `OUT_OF_DATE` la API no entrega resultados
  (`Results.Available` es falso); las herramientas lo dicen y piden recalcular.
- **Inicio automático en Windows.** Con `ROBOT_MCP_AUTOSTART=1` y en las pruebas de
  integración, el Explorador abre el acceso directo de Robot del menú Inicio o, si falta,
  el ejecutable junto a la DLL. Se necesita una sesión de escritorio. El servidor espera
  a que arranque una sola instancia antes de conectar por COM. Así se evita el fallo
  observado en Robot 2026 al iniciar directamente desde la terminal, cuando el agente
  de licencias se cerraba y COM devolvía `0x80004005`. Si Robot también falla al abrirlo
  manualmente, revisa el registro de Autodesk Licensing Service.
- **Arranque de Robot.** Si se pide `Robot.Application` mientras Robot arranca (medido a los 2, 5 y
  ~15 s; a los 45 s ya no), Windows abre otra instancia oculta que se queda viva. Por eso el
  servidor no conecta con un Robot abierto hace menos de `ROBOT_MCP_STARTUP_GRACE` segundos
  (`robot_health` responde `ready: false`). Como red de seguridad, si una conexión hace aparecer
  un proceso `robot.exe` nuevo y sin título, lo cierra y pide reintentar.
- **Diálogos al modificar.** Con `Interactive = 1` (lo normal cuando el usuario trabaja en
  Robot), modificar por API un modelo calculado abre el diálogo «Los resultados de cálculos
  pueden desactualizarse. ¿Desea continuar?» y la llamada COM queda bloqueada hasta que alguien
  responde. Con `Interactive = 0` no pregunta y devuelve al instante. Por eso toda escritura y
  el cálculo pasan por `non_interactive()`, que lo restaura al salir y deja un archivo marcador
  en la carpeta temporal para repararlo si el servidor muere a mitad. Cerrar con
  `Quit(I_QO_DISCARD_CHANGES)` no pregunta. `tests\dialog_watch.py` registra estos diálogos.
- **La API de Robot no valida.** Medido: `Nodes.Create` con un número existente **cambia las
  coordenadas** de ese nudo; `Bars.Create` admite barras duplicadas e ignora en silencio las que
  usan nudos inexistentes; `CaseFactors.New` acepta casos que no existen. `Bars.FindWithNodes` y
  `Nodes.GetConnectedBars` devuelven vacío, así que los duplicados se detectan recorriendo las
  barras. Toda validación está en `writes.py`, antes de escribir.
- **Qué invalida resultados.** Nudos, barras, secciones o apoyos en uso, casos y cargas dejan el
  estado en `OUT_OF_DATE`; también el tipo estructural, los pisos y hasta una malla de ejes,
  aunque no cambien el análisis. Las combinaciones y las etiquetas sin usar no. Tras calcular, Robot
  congela los resultados (`ResultsFreeze`), pero una escritura no interactiva los descongela sola.
- **Masa de piso.** `Results.Storeys.Values(piso, caso).Mass` depende del caso cuando el modelo
  no tiene masas dinámicas: en el pórtico de prueba da la masa del peso propio para ese caso y
  cero para una combinación. Con análisis modal es la misma para todos los casos. Por eso
  `robot_check_irregularities` lee la masa del caso modal, o del que se indique en `mass_case`, y
  `robot_get_storey_results` también la lee del caso modal si existe.
- **Torsión en casos espectrales.** La deriva de cada borde se aproxima como diferencia de
  desplazamientos ya combinados (CQC), no como combinación de derivas modales; la herramienta lo
  marca con `approximate`. Para una comprobación exacta hace falta un caso estático.
- **P-Δ.** Δ y V salen del mismo caso sísmico, así que el factor de escala no altera Qi.
- **Cargas generadas por Robot.** Con paneles de reparto (modelo de cálculo sin elementos
  finitos, `I_LT_PANEL_CALC_MODEL`), Robot crea al calcular un registro por viga con la carga del
  panel ya repartida (`BAR_UNIFORM` o `BAR_TRAPEZOIDALE`) y lo marca `IsAutoGenerated`
  (`IRobotLoadRecordCommon`). En un edificio real son casi todos los registros de cada caso. No salen en la
  tabla de cargas de Robot, y sumarlos a la carga del panel la cuenta dos veces;
  `robot_list_loads` y `robot_list_load_cases` los separan. Aparecen un momento después de
  `CalculateEx`: leídos en la misma sesión COM justo al terminar, aún no estaban.
- **Cargas trapezoidales.** `GetValue` devuelve 0 en `PX1..PZ2`; la forma se lee por puntos con
  `IRobotLoadRecordBarTrapezoidal.PointCount` y `GetPoint(i, px, py, pz, x)`.
- **Cargas de casos espectrales.** El único registro de un caso sísmico espectral es su espectro
  (tipo 48, sin nombre en la API, con el nombre del espectro en `Description`); pedirle
  `ObjectType` u `Objects` da `E_FAIL`. `robot_list_loads` lo lista con `objects: null`.
- **Paneles sin material.** Un espesor sin material deja pasar la creación del panel, pero una
  losa de elementos finitos así no supera la verificación del cálculo (`FAILED_VERIFICATION`).
  Los paneles de solo reparto sí calculan. `robot_create_panel` avisa en el ensayo.
- **Extremos de paneles.** `IRobotFeExtremeValue.Panel` devuelve 0; el nudo y el elemento sí
  vienen. Por eso `robot_get_panel_forces` no dice el panel.
- **Barras sin tipo estructural.** Las barras creadas por la API no son `BEAM` ni `COLUMN`;
  `robot_check_rc_members` las clasifica por geometría y los filtros `structural_type` no las
  encuentran. Los modelos que vienen de Revit sí traen el tipo.
- **Mensajes de cálculo.** Si el cálculo deja avisos, Robot abre la ventana «Mensajes de
  cálculo». No bloquea, pero queda abierta.
- **Sin verificar:** área de paneles (`CalcArea` devolvió 0 en la prueba, por eso no se expone);
  la red de seguridad del arranque y la reparación del modo no interactivo tras un fallo, que no
  llegaron a dispararse; un cálculo que falle o tarde mucho; y la escritura sobre un modelo
  grande (crear barras recorre todas las existentes, ~4 ms por barra). La escritura solo se ha
  probado sobre el pórtico de prueba, nunca sobre un modelo real.

## Registro de fases

1. Tensiones y flecha diferida.
2. Análisis modal y espectral, espesores y modelos de cálculo de panel.
3. Cortante por capacidad, columna fuerte–viga débil, confinamiento, anclajes y cortante interno del nudo.
4. **Implementada** · Preparación sísmica y revisión NEC. Código en [seismic.py](robot_structural_mcp/seismic.py) y [checks.py](robot_structural_mcp/checks.py).
5. **Pendiente** · Diseño avanzado de hormigón armado.
6. **Implementada** · [Auditoría de pórticos](robot_structural_mcp/audit.py). [Prueba con Robot de las fases 4 y 6](tests/seismic_test.py).
7. **Pendiente** · Informes y memorias de cálculo.
8. **Pendiente** · Integración con Revit.
