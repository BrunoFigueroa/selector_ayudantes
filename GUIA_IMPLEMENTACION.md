# Guía de implementación: integrar el selector de ayudantes en un sistema interno

Esta guía es para el equipo que va a llevar el selector de ayudantes a un sistema interno de la Universidad.
Explica qué partes del código se pueden copiar tal cual, cuáles hay que adaptar, cuáles reemplazar, y cómo
conectarlas. Se asume conocimiento de Python y pandas, pero no del modelo.

Para el modelo en sí (red de flujo, función de costo, causales) ver el [README](README.md).

## 1. Resumen en una página

El código está separado en un **núcleo** que no sabe de dónde vienen los datos ni dónde se muestran, y
**adaptadores** de entrada y salida:

```
      ENTRADAS (adaptar)                  NÚCLEO (copiar tal cual)                   SALIDAS (reemplazar)
┌───────────────────────────┐   ┌────────────────────────────────────────────┐   ┌──────────────────────────┐
│ datos.py                  │   │ costos.py   preferencias, elegibilidad,    │   │ pipeline.a_excel  Excel  │
│  cargar_postulaciones     │──▶│             gravedad, costo                │──▶│ app.py            web    │
│  cargar_oferta            │   │ causales.py antigüedad de la causal        │   │ main.py           CLI    │
│ config.py                 │   │ modelo.py   red, modos, greedy, decisión   │   │                          │
│  Parametros.desde_json    │   │ flujo.py    algoritmo (Python puro)        │   │ → su BD / su interfaz    │
└───────────────────────────┘   │ metricas.py indicadores                    │   └──────────────────────────┘
                                │ pipeline.ejecutar  orquesta todo           │
                                └────────────────────────────────────────────┘
```

La integración mínima consiste en:

1. Escribir un adaptador que entregue **dos DataFrames** (postulaciones y oferta) con el contrato de la
   sección 3, leyendo desde la base de datos de la Universidad en vez de desde Excel.
2. Construir un objeto `Parametros` desde la configuración del sistema.
3. Llamar a `pipeline.ejecutar(postulaciones, oferta, parametros)`.
4. Guardar o mostrar las tablas del `Resultado` (sección 4).

Propiedades útiles para integrar:

- **Sin estado.** Cada ejecución depende solo de sus entradas; no lee ni escribe archivos (salvo el CSV de
  elegibilidad manual, ver 5.4) ni guarda nada entre llamadas.
- **Sin datos incluidos.** El repositorio no trae postulaciones ni programación: la app exige subir los dos
  archivos y `main.py` exige `--datos` y `--oferta`. Las pruebas con datos reales los buscan en
  `SELECTOR_DATOS` (ver `tests/rutas.py`).
- **Determinista.** Mismas entradas y mismos parámetros dan siempre la misma asignación.
- **Rápido.** Con los datos de 2026-2 (1.232 postulaciones, 218 unidades) la red tiene 734 nodos y 1.925
  aristas y se resuelve en unos 0,2 s. Se puede ejecutar dentro de una petición web, sin colas.

## 2. Qué hacer con cada archivo

| Archivo | Acción | Motivo |
|---|---|---|
| `ayudantias/flujo.py` | **Copiar tal cual** | Algoritmo de flujo máximo de costo mínimo. Python puro, sin dependencias |
| `ayudantias/costos.py` | **Copiar**; un cambio pequeño (5.4) | Preferencias, elegibilidad, gravedad y costo. Solo lee el CSV de elegibilidad manual desde una ruta |
| `ayudantias/causales.py` | **Copiar**; adaptar si la causal viene estructurada (5.5) | Interpreta el texto `Sí: 1-2023, 2-2025` |
| `ayudantias/modelo.py` | **Copiar tal cual** | Construcción de la red, modos de no elegibles y de causal, greedy, decisión manual |
| `ayudantias/metricas.py` | **Copiar tal cual** | Indicadores de la comparación |
| `ayudantias/config.py` | **Copiar la clase `Parametros`**; reemplazar la fuente | `desde_json` lee un archivo; en el sistema los parámetros vendrán de su configuración (5.6) |
| `ayudantias/pipeline.py` | **Copiar `ejecutar` y `Resultado`**; `a_excel` es opcional | Orquesta el núcleo; `a_excel` solo genera el libro Excel |
| `ayudantias/datos.py` | **Adaptar** | Lee Excel con los nombres de columna de la plataforma de postulación y de SAP (5.1–5.3) |
| `app.py` | **Reemplazar** | Interfaz Streamlit; sirve de referencia para qué mostrar |
| `index.html`, `.nojekyll` | Descartar | Publican `app.py` como página estática que corre en el navegador (stlite); no hacen falta dentro del sistema |
| `main.py` | **Reemplazar** o descartar | Línea de comandos |
| `tests/` | **Portar** | Las pruebas fijan el comportamiento esperado (sección 7) |

Dependencias del núcleo: **pandas** y **numpy**. `python-calamine` (lectura) y `openpyxl` (escritura) solo hacen falta si se siguen
usando archivos Excel; `networkx` y `pytest` solo para las pruebas; `streamlit` solo para `app.py`.

`datos.leer_planilla` lee los dos archivos: Excel (`.xls`/`.xlsx`, con calamine) y las planillas XML de Excel
2003 que SAP exporta con extensión `.xls` (SpreadsheetML, con `xml.etree` de la librería estándar). Si el sistema
lee los datos directamente de una base de datos, esta función no hace falta.

## 3. Contratos de datos (lo que el núcleo espera recibir)

### 3.1 Postulaciones

`pipeline.ejecutar` recibe un DataFrame con **una fila por postulación**, con el índice por defecto
(`0..n-1`) y estas columnas. Hoy las produce `datos.cargar_postulaciones`; el adaptador tiene que entregar lo
mismo.

| Columna | Tipo | Contenido | Obligatoria |
|---|---|---|---|
| `id_postulacion` | int | Identificador único de la fila (hoy `0..n-1`) | Sí |
| `alumno` | str | Identificador del alumno. Puede ser el ID interno real | Sí |
| `sigla` | str | Código del curso, p. ej. `CIT2114` | Sí |
| `curso` | str | Nombre del curso | Sí |
| `tipo` | str | Exactamente `Cátedra`, `Corrector` o `Laboratorio` | Sí |
| `num_seccion` | int | Número de la ayudantía (cátedra y corrector) o del laboratorio en SAP | Sí |
| `seccion` | str | `f"{sigla}-{CAT\|COR\|LAB}-{num_seccion:02d}"`, p. ej. `CIT2114-CAT-01` | Sí |
| `nota` | float | Nota del alumno en el ramo; `NaN` si no tiene o está convalidado | Sí (puede ser `NaN`) |
| `nota_convalidada` | bool | `True` si la nota original era `A` | Sí |
| `promedio` | float | Promedio general | Sí |
| `prio_alumno` | int | Prioridad que el alumno dio a esta postulación (1 = primera) | Sí |
| `prio_profe` | float | Ranking del profesor (1 = primero); `NaN` si no rankeó | Sí (puede ser `NaN`) |
| `seleccionado` | str | `Sí` si fue la asignación manual; `No` o `None` si no | Sí (puede ser `None`) |
| `elegido_historico` | bool | `seleccionado` es `Sí` (se aceptan también `SI`, `S`, `1`, `TRUE`) | Sí |
| `causal` | str | Texto de la causal (ver 5.5); `None` si no hay dato | Sí (puede ser `None`) |
| `total_postulaciones` | int | Cantidad de postulaciones del alumno | Sí |

Reglas que aplica hoy `cargar_postulaciones` y que el adaptador debe mantener:

- Si a un alumno le falta `prio_alumno` en alguna postulación, esas van después de las que sí ordenó
  (máximo del alumno + 1).
- `nota` con el valor `A` se convierte en `NaN` y marca `nota_convalidada`. Una nota vacía o convalidada no
  descalifica al alumno.
- Rechaza tipos de ayudante distintos de los tres esperados.
- `datos._alinear_columnas` reconoce los nombres de columna sin importar mayúsculas, acentos ni espacios, y se
  detiene si dos columnas del archivo corresponden a la misma. No acepta sinónimos a propósito (podrían
  coincidir con columnas nuevas que significan otra cosa). Las columnas opcionales que no vienen quedan en
  `df.attrs["opcionales_faltantes"]`, y la aplicación las avisa con su efecto (`datos.EFECTO_OPCIONAL`).
- `num_seccion`, `nota`, `promedio`, `prio_profe` y `prio_alumno` pasan por `datos._numeros`: acepta coma
  decimal y espacios, y deja vacías las celdas vacías (y la `A` de la nota). Un valor que no es número, o una
  `Sección` vacía, detiene la carga con un `ValueError` que lista todas las celdas con problema (fila de la
  planilla, alumno y valor), de todas las columnas a la vez. **No reemplazarlo por
  `pd.to_numeric(errors="coerce")`**: eso convierte los valores mal escritos en vacíos sin avisar, y el modelo
  los trataría como alumnos sin nota (no elegibles). Si los datos vienen de una base de datos con columnas
  numéricas, esta revisión deja de ser necesaria, pero conviene mantener la regla de fallar con el detalle.

**Recomendación.** En vez de reescribir estas reglas, dividir `cargar_postulaciones` en dos funciones: una que
lee (`pd.read_excel`) y otra que normaliza un DataFrame ya leído. Así el adaptador consulta la base de datos,
renombra las columnas a las de `datos.COLUMNAS` y llama a la normalización existente.

### 3.2 Oferta académica

DataFrame con **una fila por unidad que demanda ayudante**, indexado por `unidad`. Hoy lo produce
`datos.cargar_oferta` a partir del export de SAP.

| Columna | Tipo | Contenido |
|---|---|---|
| índice `unidad` | str | `CIT2114-CAT-G01`, `CIT2114-COR-G01`, `CIT2114-LAB-01`, `CIT1100-COR-S3`, … |
| `sigla`, `curso` | str | Curso |
| `tipo` | str | `Cátedra`, `Corrector` o `Laboratorio` |
| `grupo` | int | Número de la ayudantía o del laboratorio. **Es la llave que une con `num_seccion`** |
| `bloque` | str | Bloque horario, p. ej. `MA 17:25`; `None` para correctores |
| `profesor` | str | Profesor de la cátedra o del laboratorio |
| `secciones_sap` | str | Secciones SAP que cubre, p. ej. `Sección 1, Sección 2` |

Reglas de negocio que hoy están en `cargar_oferta` y que deben conservarse si se reescribe:

- **Cátedra:** una unidad por evento `AYUDANTÍA` distinto. Cuando dos secciones SAP comparten cátedra y
  ayudantía (cursos con laboratorio, p. ej. Redes de Datos), forman **una sola** unidad. El bloque es el de la
  ayudantía, no el de la cátedra.
- **Corrector:** una unidad por cada ayudantía, igual que la cátedra, sin bloque. Si el curso no tiene
  ayudantía, un corrector por sección SAP (`COR-S{n}`).
- **Laboratorio:** una unidad por evento `LABORATORIO`, con su bloque.

La vinculación postulación ↔ unidad (`datos._vincular`) es exacta: `(sigla, tipo, num_seccion)` contra
`(sigla, tipo, grupo)`. Si la base de datos de la Universidad ya relaciona cada postulación con su evento de
SAP, se puede entregar `unidad` y `bloque` directamente y simplificar este paso.

`oferta` puede ser `None`: el modelo corre sin bloques horarios reales (todas las postulaciones se tratan como
sin horario). Solo sirve para pruebas; en producción debe haber oferta.

### 3.3 Parámetros

Un objeto `ayudantias.config.Parametros` (dataclass). Se valida al crearlo: lanza `ValueError` si los pesos no
suman 1, si un modo no existe, etc. Los campos y sus valores por defecto están en el
[README](README.md#parámetros-parametrosjson). Para usar los pesos como proporciones (como la app web) usar
`Parametros().con_pesos(a=4, b=3, c=3, d=0.6)`, que reescala para que `a + b + c + d = 1`.

## 4. Lo que devuelve `pipeline.ejecutar`

Un `Resultado` con DataFrames listos para guardar o mostrar:

| Campo | Contenido | Uso en el sistema |
|---|---|---|
| `asign` | Postulaciones elegidas por el modelo (mismas columnas que la entrada, más preferencias, elegibilidad, gravedad y causal) | **La propuesta de asignación** |
| `modelo.a_tabla(r.asign, r.secciones)` | Misma propuesta en formato de reporte, con unidad, bloque y profesor | Vista para el Secretario |
| `manual` | Cupos sin cubrir y sus candidatos, con el motivo; primero los que tienen candidatos | Bandeja de decisiones pendientes |
| `sin_cubrir` | Unidades con cupos sin cubrir | Alertas |
| `comparacion` | Indicadores del proceso manual, del greedy y del flujo (filas = métricas) | Panel de control |
| `carga` | Ayudantías asignadas por alumno | Control de carga |
| `secciones` | Todas las unidades con sus cupos, postulantes, unidad SAP, bloque y profesor | Referencia |
| `post` | Todas las postulaciones con las columnas calculadas (`P_O`, `P_E`, `P_A`, `elegible`, `gravedad`, `causal_reciente`, …) | Auditoría |
| `info` | Flujo, costo, nodos, aristas; `segundos` (solo el algoritmo de flujo) y `segundos_calculo` (todo `ejecutar`) | Registro técnico |
| `p` | Los parámetros usados | **Guardar junto con cada asignación** (auditoría) |

La llave estable para escribir resultados de vuelta es `(alumno, sigla, tipo, num_seccion)`, o
`id_postulacion` si el adaptador lo hace coincidir con el ID de la postulación en la base de datos.

## 5. Qué cambiar, punto por punto

### 5.1 Lectura de postulaciones (`datos.cargar_postulaciones`)

- **Origen.** Reemplazar `pd.read_excel(ruta)` por la consulta a la base de datos de la plataforma de
  postulación (ver la recomendación de 3.1).
- **Nombres de columna.** `datos.COLUMNAS` mapea los nombres del export actual (`ID alumno`, `Código`,
  `Sección`, `Tipo de ayudante`, …) a los nombres internos. Cambiar solo las llaves de ese diccionario si la
  consulta devuelve otros nombres.
- **Asignación manual.** Se lee de la columna `Seleccionado` (`Sí` / `No`); `datos.VALORES_SELECCIONADO` lista los
  textos que cuentan como «Sí». La columna `Estado` no se usa. Ajustar si el sistema usa otro texto o un
  código.
- **Tipos de ayudante.** `datos.PREFIJO_TIPO` fija los tres tipos y sus prefijos. Si se agrega un tipo nuevo,
  hay que agregarlo ahí y definir cómo se arma su unidad en la oferta.
- **Identificadores.** Hoy los alumnos son `P001`, `P002`, …. En el sistema se puede usar el ID interno: el
  modelo solo lo usa como etiqueta.

### 5.2 Lectura de la oferta (`datos.cargar_oferta`)

Es la parte más ligada al formato actual del export de SAP. Revisar:

- **Prefijo de escuela.** `cargar_oferta(ruta, prefijo="CIT")` filtra las asignaturas por prefijo. Para otras
  escuelas, cambiar el prefijo o quitar el filtro.
- **Nombres de evento.** Se reconocen por texto: `CÁTEDRA`, `AYUDANTÍA` y `LABORATORIO`, seguidos del número
  (`AYUDANTÍA OBLIGATORIA 01`). Si SAP o la base de datos usa códigos de tipo de evento, filtrar por código.
- **Formato del horario.** `datos._bloque` toma las dos primeras palabras de `MI 11:30 - 12:50` →
  `MI 11:30`. Funciona porque las ayudantías y los laboratorios tienen un solo día. **Si un evento tuviera dos
  días** (como las cátedras, `LU JU 17:25 - 18:45`), devolvería `LU JU` y habría que generar un bloque por
  día. Si la base de datos tiene día y hora en campos separados, construir el bloque desde ahí.
- **Comparar bloques.** Dos postulaciones chocan si tienen el mismo texto de bloque. Usar un formato único y
  estable (por ejemplo `día + hora de inicio`), igual para todos los eventos.

### 5.3 Escenario de cupos

`Parametros.cupos` decide qué unidades tienen cupo (`datos.tabla_secciones`):

| Valor | Uso |
|---|---|
| `oferta` | **El que se usa para asignar**: toda unidad de la programación demanda un ayudante |
| `historico` | Solo para comparar con una asignación manual ya hecha (requiere `seleccionado`) |
| `todas` | Secciones con ranking del profesor; alternativa sin programación SAP |

Hoy cada unidad tiene **1 cupo**. Si alguna unidad necesita más de un ayudante (por ejemplo, correctores de
cursos muy grandes), basta con poner ese número en la columna `cupos` de la tabla de secciones antes de
resolver: la red ya admite varios cupos por unidad (`modelo.construir_red` crea una arista a `T` por cupo).
Lo natural es agregar una columna de cupos a la oferta y usarla en `tabla_secciones`.

### 5.4 Elegibilidad oficial (`costos.anotar` y `costos.leer_elegibilidad_manual`)

Hoy la elegibilidad se **aproxima** con dos umbrales de nota, y el Secretario puede corregirla con un CSV
(`Parametros.archivo_elegibilidad`, columnas `alumno` y `elegible_manual`).

- **Si el sistema tiene la elegibilidad oficial**, pasarla en `Parametros.elegibilidad_manual`, un diccionario
  `{alumno: True/False}` que tiene prioridad sobre el CSV y sobre el cálculo por notas (es lo que usa la tabla
  editable de la app). Así no hace falta `archivo_elegibilidad`, el único punto del núcleo que lee un archivo.
- La decisión manual es **por alumno**, no por postulación. Si la elegibilidad oficial es por ramo, asignar
  directamente la columna `elegible` por fila en `anotar`.
- Los umbrales `promedio_minimo` y `nota_minima_ramo` y la gravedad siguen funcionando para los alumnos sin
  dato oficial.

### 5.5 Causal de eliminación (`causales.py`)

`causales.leer` interpreta el texto del export actual:

| Texto | Significado |
|---|---|
| `No` | Sin causal |
| `Sí: 1-2023, 2-2025` | Causales en el semestre 1 de 2023 y el 2 de 2025 |
| `Posible: 2-2026 (en curso)` | Causal posible en el semestre en curso |

Si la base de datos guarda las causales como registros (alumno, año, semestre, tipo), reemplazar `leer` y
`anotar` por una función que calcule directamente tres columnas por postulación: `causal_ultima` (índice del
último semestre con causal), `causal_antiguedad` (semestres desde esa causal hasta el actual) y
`causal_posible` (bool). El índice de semestre es `año·2 + semestre − 1` (`causales.indice`).

`Parametros.semestre_actual` (`"2-2026"`) fija el semestre de referencia. Si es `None`, se toma de la fecha de
hoy (`causales.semestre_de_fecha`: enero a junio = semestre 1, julio a diciembre = semestre 2). En el sistema
conviene pasarlo siempre explícito (el semestre del proceso de asignación). `causales.semestre_en_archivo`
devuelve el semestre que la columna marca «(en curso)», útil para advertir si no coincide. Las pruebas fijan la
fecha en `tests/conftest.py` para no depender del día en que se ejecutan.

### 5.6 Parámetros (`config.py`)

- Guardar los parámetros en la configuración del sistema (tabla o archivo administrado) y construir
  `Parametros(**valores)`. `desde_json` sirve como ejemplo de cómo aplanar la estructura por secciones.
- Valores confirmados con la Secretaría: máximo de 4 ayudantías por alumno y 4 correcciones, contadas juntas.
- **Guardar los parámetros usados con cada asignación** (`vars(r.p)`), para poder explicar después por qué se
  eligió a cada alumno.

### 5.7 Ayudantías en otros departamentos (`Parametros.externas`)

Diccionario `{alumno: cantidad}` que se resta del máximo del alumno. Hoy se escribe a mano. Si otro sistema
(por ejemplo, el de Ciencias Básicas) registra esas ayudantías, llenarlo desde ahí antes de resolver.

### 5.8 Salidas

- `pipeline.a_excel` es opcional: genera el mismo libro que descarga la app. Útil como exportación.
- El resultado es una **propuesta**. El flujo sugerido es: el modelo propone → el Secretario revisa la
  propuesta y la bandeja de *Decisión manual* → el Secretario confirma o corrige → el sistema guarda la
  asignación final. Conviene guardar también qué cambió el Secretario respecto de la propuesta.

## 6. Cómo conectarlo

### 6.1 Ejemplo mínimo

```python
import pandas as pd

from ayudantias import datos, modelo, pipeline
from ayudantias.config import Parametros


def postulaciones_del_semestre(conexion, semestre):
    """Adaptador: consulta la BD y entrega el contrato de la sección 3.1."""
    df = pd.read_sql("SELECT ... FROM postulaciones WHERE semestre = %(s)s", conexion, params={"s": semestre})
    df = df.rename(columns={...})            # a los nombres de datos.COLUMNAS
    return normalizar_postulaciones(df)      # la parte de cargar_postulaciones que no lee Excel (ver 3.1)


def oferta_del_semestre(conexion, semestre):
    """Adaptador: unidades que demandan ayudante (contrato de la sección 3.2)."""
    ...


def proponer_asignacion(conexion, semestre, config):
    post = postulaciones_del_semestre(conexion, semestre)
    oferta = oferta_del_semestre(conexion, semestre)
    p = Parametros(**config).con(cupos="oferta", semestre_actual=semestre)
    r = pipeline.ejecutar(post, oferta, p)
    return {
        "propuesta": modelo.a_tabla(r.asign, r.secciones),
        "decision_manual": r.manual,
        "indicadores": r.comparacion["Flujo costo mínimo"],
        "parametros": vars(r.p),
        "tecnico": r.info,
    }
```

### 6.2 Como servicio

Si el sistema interno no está en Python, lo más simple es envolver `proponer_asignacion` en un servicio HTTP
pequeño (por ejemplo FastAPI o Flask) con un solo endpoint:

```
POST /asignaciones/propuesta
  entrada: semestre, parámetros (o el id de una configuración guardada)
  salida:  propuesta, decision_manual, indicadores, parametros (JSON)
```

Al no tener estado, el servicio se puede replicar sin coordinación. Para convertir los DataFrames a JSON:
`df.to_dict(orient="records")`. Los `NaN` deben pasar a `null` (`df.astype(object).where(df.notna(), None)`).

### 6.3 Si se quiere trocear más

Las funciones del núcleo se pueden usar por separado:

| Paso | Función | Entrada → salida |
|---|---|---|
| Preferencias, elegibilidad, gravedad, causal | `costos.anotar(post, p)` | postulaciones → postulaciones con columnas calculadas |
| Unidades y cupos | `datos.tabla_secciones(post, p.cupos, oferta)` | → tabla de secciones |
| Bloques horarios | `datos.horarios_de_oferta(secciones)` | → `{seccion: bloque}` |
| Asignación | `modelo.resolver(post, secciones, p, horarios)` | → (asignación, info) |
| Pendientes | `modelo.decision_manual(post, asign, secciones, p)` | → tabla de decisiones |
| Indicadores | `metricas.calcular(asign, secciones, p, horarios)` | → serie de métricas |
| Solo el algoritmo | `flujo.RedFlujo` (`nodo`, `arista`, `resolver`, `flujo`) | red genérica → flujo y costo |

`flujo.RedFlujo` no depende de nada del dominio: sirve para cualquier problema de flujo máximo de costo mínimo
con costos enteros.

## 7. Pruebas

Antes de integrar, portar las pruebas de `tests/` y correrlas contra la copia del código. Fijan el
comportamiento que no debe cambiar:

| Prueba (archivo) | Qué garantiza |
|---|---|
| `test_coincide_con_networkx` (`test_modelo.py`) | El algoritmo propio da el mismo flujo y costo que `networkx` |
| `test_restricciones_duras`, `test_capa_horaria_impide_tope`, `test_bloque_ficticio_de_correccion` (`test_modelo.py`) | Nadie supera el máximo de ayudantías ni de correcciones, ni tiene dos ayudantías en el mismo bloque |
| `test_vinculacion_exacta` (`test_secciones_causales.py`) | `CIT2107-CAT-02` → `CIT2107-CAT-G02`, bloque `MI 08:30` |
| `test_ventana_de_causal`, `test_causal_excluir_nunca_se_asigna`, `test_causal_ultimo_recurso` (`test_secciones_causales.py`) | Ventana y los dos modos de causal |
| `test_gravedad_prefiere_al_que_esta_mas_cerca`, `test_gravedad_solo_para_no_elegibles` (`test_secciones_causales.py`) | El ejemplo de la reunión (0,18 contra 0,29) y que no afecta a los elegibles |
| `test_pipeline_resultado_base` (`test_web.py`) | Con los datos de 2026-2: toda la oferta 163/218 y 0 choques; histórico 124/124 |
| `test_semestre_nuevo_sin_seleccion`, `test_semestre_nuevo_sin_ranking` (`test_web.py`) | Funciona antes de asignar y sin rankings de los profesores |
| `test_planilla_xml_de_excel_2003` (`test_secciones_causales.py`) | Lee la planilla XML que SAP exporta como `.xls` |
| `test_postulaciones_con_coma_decimal`, `test_postulaciones_valor_invalido_indica_fila_y_valor`, `test_postulaciones_lista_todas_las_filas_invalidas`, `test_postulaciones_informa_todas_las_columnas_con_problemas`, `test_postulaciones_lista_errores_sin_resumir` (`test_secciones_causales.py`) | Coma decimal aceptada; un valor inválido nunca pasa en silencio y se informa con fila, alumno y valor |

**Prueba de regresión recomendada.** Una vez escrito el adaptador, alimentarlo con los datos de 2026-2 y
comprobar que la propuesta coincide fila por fila con la del código original
(`main.py --datos ... --oferta ... --cupos oferta`). Si
coincide, el adaptador entrega exactamente el mismo contrato.

## 8. Privacidad y seguridad

- En el sistema interno se trabajará con **datos personales reales** (identidad, notas, causales de
  eliminación). El repositorio público solo debe contener datos anonimizados: no volver a subir allí datos
  reales ni resultados con IDs reales.
- La causal de eliminación es un dato sensible: limitar quién ve las columnas `causal` y `causal_reciente`, y
  no escribirlas en registros (logs) técnicos.
- El núcleo no hace llamadas de red ni ejecuta código externo. La única dependencia de red de la versión
  actual es el visor de grafos de `app.py` (librerías desde un CDN), que no se usa en la integración.

## 9. Orden de trabajo sugerido

1. Copiar `ayudantias/` y `tests/` a la base de código interna y verificar que las pruebas pasan con los
   datos de 2026-2 (apuntando `SELECTOR_DATOS` a la carpeta con los dos archivos).
2. Separar en `datos.py` la lectura de la normalización (3.1) y escribir los adaptadores de postulaciones y
   oferta contra la base de datos.
3. Correr la prueba de regresión de la sección 7 con los datos de 2026-2.
4. Conectar la elegibilidad oficial y, si existen, las causales estructuradas y las ayudantías externas
   (5.4, 5.5, 5.7).
5. Mover los parámetros a la configuración del sistema y guardar los parámetros de cada ejecución (5.6).
6. Construir la interfaz o el servicio (6.2): propuesta, decisión manual, confirmación del Secretario.
7. Probar con un semestre nuevo, sin la columna `Seleccionado`, en el escenario `oferta`.
