# Selector de ayudantes: flujo máximo de costo mínimo

**Aplicación web:** https://brunofigueroa.github.io/selector_ayudantes/

La aplicación web **corre completa en el navegador** del usuario ([index.html](index.html), con
[stlite](https://github.com/whitphx/stlite): Streamlit sobre Pyodide/WebAssembly). Los archivos que se suben se
procesan en el propio computador y **nunca se envían a ningún servidor**. Se publica como sitio estático
directamente desde este repositorio, así que lo que corre en la web es exactamente este código fuente.

Herramienta para asignar ayudantes a las unidades de ayudantía (cátedra, corrector y laboratorio) de la Escuela
de Informática y Telecomunicaciones (UDP). El problema se modela como una red de flujo `S → E → H → C → T` y
se resuelve con **Successive Shortest Paths** (Ford–Fulkerson aumentando por el camino de menor costo, con
Dijkstra y potenciales), implementado desde cero en [ayudantias/flujo.py](ayudantias/flujo.py).

- Las **restricciones duras** son capacidades: máximo de ayudantías por alumno (cátedra, laboratorio y
  corrección juntas), máximo de correcciones, una ayudantía por bloque horario y cupos por unidad.
- El único **costo** está en la arista de postulación `H → C`:

  `c = a·P^O + b·P^E + c·P^A + [no elegible]·(d + g·gravedad)`, con `a + b + c + d = 1`.

  Combina el ranking del profesor, la prioridad del alumno y el orden por notas; los no elegibles pagan la
  penalización `d` más un extra según qué tan lejos están de cumplir los mínimos.
- Los alumnos con **causal de eliminación** reciente no se asignan, o solo como último recurso (configurable).
- El resultado cubre primero la mayor cantidad posible de cupos y, entre esas asignaciones, elige la de menor
  costo. No hay ninguna parte aleatoria: con los mismos datos y parámetros, el resultado es siempre el mismo.

**Los datos no están en el repositorio.** Las postulaciones y la programación académica contienen información
de alumnos, así que la aplicación no trae ningún archivo: hay que subir los dos en cada sesión.

Para integrar el código en otro sistema, ver la [guía de implementación](GUIA_IMPLEMENTACION.md).

## Uso de la aplicación web

1. Abrir la dirección de arriba y subir en la barra lateral **las postulaciones** y **la programación académica**
   del semestre (los dos son obligatorios; ver *Datos del semestre* más abajo). La asignación aparece en unos
   segundos; mientras tanto, un aviso indica que se están procesando los archivos.
2. En la barra lateral, ajustar los parámetros. El modelo se resuelve de nuevo con cada cambio (con un aviso
   «Recalculando…» mientras tanto).

   | Sección | Controles |
   |---|---|
   | **Datos del semestre** | Subir las postulaciones y la programación SAP (obligatorio) |
   | **Pesos del costo** | Proporciones profesor : estudiante : asignatura y penalización `d` de los no elegibles |
   | **Capacidades** | Escenario de cupos, máximo de ayudantías y de correcciones por alumno, postulantes no rankeados |
   | **Elegibilidad** | Promedio general y nota del ramo mínimos; modo para los no elegibles |
   | **Gravedad de la inelegibilidad** | Peso `g` e importancia de la nota del ramo y del promedio general |
   | **Causal de eliminación** | Ventana en semestres, modo, si cuenta la causal «posible» del semestre en curso y semestre actual (por defecto, según la fecha) |
   | **Elegibilidad manual** | Opcional: CSV con decisiones `SI` / `NO` por alumno, que se cargan en la tabla de la pestaña *Alumnos* |
   | **Ayudantías en otros departamentos** | Ayudantías que el alumno ya tiene fuera (se restan de su máximo) |

3. Revisar las pestañas:
   - **Asignación**: ayudante propuesto por unidad, filtrable por curso, tipo y alumno.
   - **Comparación**: métricas del proceso manual, del greedy y del flujo.
   - **Decisión manual**: cupos sin cubrir. Primero los que tienen candidatos (con el motivo por el que el
     modelo no los asignó); después los que no tienen postulantes, por cátedra, corrector y laboratorio.
   - **Red de flujo**: subred `S → E → H → C → T` de un curso, tipo y sección, con las asignaciones en verde.
     Se puede hacer zoom con la rueda del mouse y mover el grafo arrastrándolo.
   - **Alumnos**: carga por alumno y **elegibilidad por alumno editable**: en la columna *Decisión manual* se
     marca `SI` (elegible), `NO` (no elegible) o `—` (según las notas) en todas las filas que se quiera, y el
     botón **Aplicar cambios** vuelve a resolver el modelo con todas juntas. La tabla se puede descargar en CSV para guardar las decisiones y volver a subirlas en otra sesión.
   - **Cómo funciona**: diagrama del proceso completo (con las cifras actuales), red, función de costo y
     algoritmo.
4. **Descargar resultados (Excel)**: el mismo libro que genera `main.py`.

Ver *Publicación de la versión web* para cómo se despliega. La pestaña *Red de
flujo* necesita conexión a internet: el grafo se dibuja con librerías (Viz.js y svg-pan-zoom) que se cargan
desde un CDN.

### Escenarios de cupos

| Escenario | Unidades con cupo | Uso |
|---|---|---|
| **Histórico** (por defecto) | Las que tienen un postulante con `Seleccionado` = `Sí` (asignación manual ya hecha) | Comparar con el proceso manual con los mismos cupos |
| **Toda la oferta académica CIT** | Todas las unidades de la programación SAP | **Asignar en un semestre real** |
| Todas las secciones con ranking | Las secciones que el profesor rankeó | Alternativa sin programación SAP |

Con los datos de 2026-2: el histórico cubre 124 de 124 cupos; toda la oferta cubre 163 de 218, y de los 55
restantes, 54 no tienen postulantes.

## Elegibilidad, gravedad y causal de eliminación

**Elegibilidad.** Una postulación es elegible si el promedio general y la nota del ramo alcanzan los mínimos
(5,0 por defecto). Una nota convalidada (`A`) o vacía no descalifica. La decisión manual (marcada en la pestaña
*Alumnos* o cargada desde un CSV) reemplaza este cálculo para los alumnos marcados `SI` o `NO`. Modos para los no elegibles:

| Modo | Efecto |
|---|---|
| Penalizar (por defecto) | Suman `d + g·gravedad` al costo: entran solo si hacen falta para cubrir un cupo |
| Dos pasadas | Primero se asigna solo con elegibles; los no elegibles cubren lo que queda |
| Excluir | No se asignan; sus cupos quedan para decisión manual |

**Gravedad.** Ordena a los no elegibles entre sí: se prefiere al que está más cerca de cumplir.

`gravedad = wn·déficit_nota + wp·déficit_promedio`, con `déficit = (mínimo − nota) / 2`, entre 0 y 1
(2 puntos bajo el mínimo = déficit máximo). Los subpesos `wn : wp` son proporciones (6 : 4 por defecto). Ejemplo,
con mínimos 5,0: promedio 4,1 y nota 6,5 → gravedad 0,18; promedio 4,9 y nota 4,1 → gravedad 0,29, así que se
prefiere al primero.

**Causal de eliminación.** La columna trae los semestres con causal (`Sí: 1-2023, 2-2025`), `No`, o una causal
posible del semestre en curso (`Posible: 2-2026 (en curso)`). Un alumno queda restringido si tiene una causal
dentro de la ventana (3 semestres por defecto; 0 = no se consideran) o, si se activa la opción, una causal
posible. La ventana se cuenta desde el **semestre actual**, que se toma de la fecha (enero a junio = semestre 1,
julio a diciembre = semestre 2) y se puede cambiar en la barra lateral; con 2-2026 y ventana 3 restringen las
causales de 1-2026, 2-2025 y 1-2025. Si el archivo marca otro semestre «(en curso)», la página lo advierte. Modos:

| Modo | Efecto |
|---|---|
| No asignar nunca (por defecto) | No se asigna; si un cupo queda vacío, aparece en *Decisión manual* |
| Solo si no hay otra opción | Se asigna únicamente si sin él el cupo quedaría vacío |

La causal es independiente de la elegibilidad: el CSV de elegibilidad manual no la anula.

## Datos del semestre

La aplicación **no usa ningún archivo por defecto**. Al abrirla muestra las instrucciones y espera los dos
archivos en la barra lateral, *Datos del semestre*:

- **Postulaciones** (`.xls` o `.xlsx`), exportadas de la plataforma de postulación.
- **Programación académica** (`.xls` o `.xlsx`), exportada de SAP. También se acepta el «.xls» que SAP
  exporta como planilla XML de Excel 2003 (por ejemplo `ING_CIVIL_EN_INFOR_Y_TEL.xls`): aunque no es un Excel
  binario, la aplicación lo reconoce y lo lee igual. Lo mismo vale para el archivo de postulaciones.

Los archivos se validan al subirlos (si falta una columna, se indica cuál) y se usan solo durante esa sesión:
al recargar la página hay que subirlos de nuevo. En la versión web se procesan **dentro del navegador**: no
salen del computador del usuario. La página de inicio ofrece
una plantilla vacía del archivo de postulaciones con todas sus columnas.

**No subir los datos al repositorio** (es público). El `.gitignore` excluye los `.xlsx`, `.xls` y `.csv`, y
las carpetas `datos/` y `salidas/`.

Formato esperado:

| Archivo | Columnas obligatorias | Opcionales |
|---|---|---|
| Postulaciones | `ID alumno`, `Código`, `Asignatura`, `Sección`, `Tipo de ayudante`, `Nota en el ramo`, `Promedio`, `Ranking del alumno` | `Ranking del profesor`, `Seleccionado`, `Causal de eliminación` |
| Programación SAP | `Asignatura`, `Nombre Asig.`, `Sección`, `Descrip. Evento`, `Horario`, `Profesor` | el resto |

- Los nombres de columna se reconocen sin importar mayúsculas, acentos ni espacios sobrantes (`seccion`,
  `ID ALUMNO` o `Promedio ` valen igual); el orden de las columnas no importa y las demás columnas se ignoran.
  Si falta una columna opcional, la aplicación lo avisa y sigue: si en realidad viene con otro nombre (por
  ejemplo `Causal eliminación`), hay que renombrarla, porque sin ella no se aplica esa regla.
- `Sección` es el número de la ayudantía (cátedra y corrector) o del laboratorio en la programación SAP; con
  él, cada postulación se vincula exactamente con su unidad y su bloque horario. Cuando dos secciones SAP
  comparten cátedra y ayudantía (cursos con laboratorio), forman una sola unidad de cátedra y de corrección.
- `Sección`, `Nota en el ramo`, `Promedio` y los dos rankings deben ser números. Se acepta coma decimal
  (`5,3`) y espacios sobrantes; una nota `A` (convalidada) o una celda vacía también se aceptan, salvo en
  `Sección`, que es obligatoria. Si algún valor no se puede leer, la carga se detiene y la página lista
  **todas** las celdas con problema, con su fila en la planilla, el alumno y el valor (por ejemplo
  `fila 15 (alumno P003): «5,8x»`), para corregirlas y volver a subir el archivo.
- `Tipo de ayudante`: `Cátedra`, `Corrector` o `Laboratorio`. `Seleccionado`: `Sí` marca la asignación manual (la columna
  `Estado` no se usa).
- Antes de asignar, las postulaciones no traen `Seleccionado`: la aplicación lo detecta, usa *toda la oferta* y no
  muestra la comparación con el proceso manual. Si los profesores aún no rankean, los postulantes se ordenan
  por notas. Sin la columna de causales, no se restringe a nadie.

## Publicación de la versión web

La página es estática: [index.html](index.html) descarga stlite y Python (Pyodide) desde un CDN y ejecuta
`app.py` y `ayudantias/` en el navegador. No hay servidor Python ni nada que mantener encendido.

- **Probarla localmente** (sirve los archivos tal cual; no sirve abrir `index.html` con doble clic):

  ```bash
  python3 -m http.server 8000      # desde la raíz del repositorio -> http://localhost:8000
  ```

- **GitHub Pages**: *Settings → Pages → Build and deployment → Deploy from a branch*, rama `main`, carpeta
  `/ (root)`. Queda en `https://brunofigueroa.github.io/selector_ayudantes/` y se actualiza con cada push. El archivo
  `.nojekyll` evita que GitHub procese los archivos.
- **Netlify** (u otro hosting estático): publicar la raíz del repositorio, sin comando de build.

A tener en cuenta:

- La primera carga tarda unos 10–20 s (descarga Python, pandas y numpy); después el navegador los guarda en
  caché. En la versión web, procesar los archivos toma unos 5–6 s y cada cambio de parámetros unos 3–5 s
  (Python en el navegador es más lento que en un servidor). La página muestra un aviso mientras carga o
  recalcula; al volver a parámetros ya calculados en la sesión, reutiliza el resultado.
- El indicador **Tiempo de cálculo** muestra lo que tardó Python en esa actualización y, debajo, el cálculo
  del modelo (costos, flujo, greedy y métricas) y el algoritmo de flujo por separado. No incluye lo que tarda
  el navegador en dibujar la página después (cerca de 1 s más).
- `index.html` pide los `.py` con un marcador distinto en cada carga (`?v=...`) para que el navegador no
  mezcle módulos viejos con nuevos (GitHub Pages pide guardarlos 10 minutos); las librerías pesadas siguen
  en caché.
- Requiere internet para cargar la página, pero los datos no viajan: después de subirlos, la página solo
  descarga librerías.
- Si se agrega un módulo a `ayudantias/`, hay que agregarlo a la lista `files` de `index.html`. Las
  dependencias del navegador están en `requirements` de ese mismo archivo (Streamlit lo trae stlite).
- La consola del navegador muestra errores de `stlite.invalid/media/...` al generar descargas: son direcciones
  internas de stlite que no existen en internet. Las descargas funcionan igual.

También se puede ejecutar con Streamlit normal (`.venv/bin/streamlit run app.py`, http://localhost:8501), por
ejemplo en un servidor de la Universidad; en ese caso los datos se procesan en ese servidor.

## Requisitos

Python 3.10 o superior (probado con Python 3.12).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Ejecución

Todos los comandos se ejecutan desde la raíz del repositorio.

```bash
python3 -m http.server 8000                       # versión web (navegador) -> http://localhost:8000
.venv/bin/streamlit run app.py                    # o con Streamlit normal -> http://localhost:8501
.venv/bin/python main.py --datos POSTULACIONES.xlsx --oferta PROGRAMACION.xls   # -> salidas/asignacion.xlsx
.venv/bin/python main.py --datos ... --oferta ... --cupos oferta                 # sobre toda la oferta
.venv/bin/python main.py --datos ... --oferta ... --exportar-elegibilidad        # -> datos/elegibilidad.csv
.venv/bin/python -m pytest tests                                                 # 48 pruebas
```

`salidas/` y `datos/` se crean al ejecutar y no se versionan.

**Pruebas.** Las que necesitan datos reales los buscan en la carpeta de la variable de entorno
`SELECTOR_DATOS` (con `postulaciones_ayudantias.xlsx` y `Horarios Ing_inf.xls`) o, si no está definida, en la
carpeta `Datos_selector_ayudantes` junto al repositorio. Sin esos archivos, esas pruebas se omiten y el resto
corre igual:

```bash
SELECTOR_DATOS=/ruta/a/los/datos .venv/bin/python -m pytest tests
```

Opciones de `main.py`:

| Opción | Efecto |
|---|---|
| `--parametros otro.json` | Usa otro archivo de parámetros |
| `--datos archivo.xlsx` | Postulaciones, `.xls` o `.xlsx` (**obligatorio**) |
| `--oferta archivo.xls` | Programación académica SAP, `.xls` o `.xlsx` (**obligatorio**) |
| `--cupos historico\|todas\|oferta` | Escenario de cupos (sobrescribe el JSON) |
| `--salida archivo.xlsx` | Dónde escribir el Excel de resultados |
| `--exportar-elegibilidad [CSV]` | Escribe la plantilla de elegibilidad por alumno y termina |

## Parámetros (`parametros.json`)

Son los valores iniciales de la aplicación web y los que usa `main.py`. El programa valida que `a + b + c + d`
sume 1 y que los modos sean válidos. En la aplicación, los pesos se ingresan como proporciones y se reescalan
solos.

| Clave | Valor base | Qué controla |
|---|---|---|
| `pesos.a`, `pesos.b`, `pesos.c` | 0,16 / 0,12 / 0,12 | Peso del profesor, del estudiante y de la asignatura (4 : 3 : 3) |
| `pesos.d` | 0,6 | Penalización de los no elegibles (modo `penalizar`) |
| `capacidades.max_ayudantias` | 4 | Máximo de ayudantías por alumno, en total |
| `capacidades.capacidad_correccion` | 4 | Máximo de correcciones por alumno, dentro del total |
| `capacidades.cupos` | `historico` | Escenario de cupos: `historico`, `todas` u `oferta` |
| `capacidades.incluir_no_rankeados` | `true` | Usa el orden por notas si el profesor no rankeó |
| `elegibilidad.promedio_minimo`, `nota_minima_ramo` | 5,0 / 5,0 | Umbrales de elegibilidad |
| `elegibilidad.modo_no_elegibles` | `penalizar` | `penalizar`, `dos_pasadas` o `excluir` |
| `elegibilidad.archivo_elegibilidad` | `null` | CSV con la decisión manual por alumno (`SI` / `NO`) |
| `elegibilidad.peso_gravedad` | 0,4 | Peso `g` de la gravedad de un no elegible |
| `elegibilidad.subpeso_nota`, `subpeso_promedio` | 0,6 / 0,4 | Importancia de la nota del ramo y del promedio general (en la página: «Nota del ramo» y «Promedio general») |
| `causal.ventana_causal` | 3 | Semestres hacia atrás en que una causal restringe (0 = no se consideran) |
| `causal.modo_causal` | `excluir` | `excluir` (no asignar nunca) o `ultimo_recurso` |
| `causal.contar_causal_posible` | `false` | Si la causal «posible» del semestre en curso también restringe |
| `causal.semestre_actual` | `null` | Semestre de referencia (`"2-2026"`); `null` = según la fecha (enero a junio = 1, julio a diciembre = 2) |
| `externas` | vacío | Ayudantías en otros departamentos, p. ej. `"P001": 1` |

## Entradas y salidas

| Archivo | Tipo | Contenido |
|---|---|---|
| Postulaciones (`.xls` / `.xlsx`) | Entrada, fuera del repositorio | Se suben en la app o se pasan con `--datos` |
| Programación académica (`.xls` / `.xlsx`) | Entrada, fuera del repositorio | Se sube en la app o se pasa con `--oferta` |
| `parametros.json` | Entrada | Parámetros del modelo |
| `datos/elegibilidad.csv` | Entrada / salida, no versionada | Plantilla de elegibilidad por alumno, editable |
| `salidas/asignacion.xlsx` | Salida, no versionada | Asignación propuesta, comparación con el proceso manual y el greedy, decisión manual, elegibilidad y parámetros |

## Estructura

```
├── app.py                  aplicación web (Streamlit)
├── main.py                 línea de comandos: asignación -> salidas/asignacion.xlsx
├── GUIA_IMPLEMENTACION.md  cómo integrar el código en un sistema interno
├── parametros.json         parámetros del modelo
├── requirements.txt
├── .streamlit/config.toml  tema y opciones de la aplicación web
├── ayudantias/
│   ├── pipeline.py         flujo completo compartido por app.py y main.py
│   ├── config.py           lectura y validación de parametros.json
│   ├── flujo.py            Successive Shortest Paths
│   ├── datos.py            postulaciones, programación SAP y vinculación sección ↔ unidad
│   ├── causales.py         lectura de la causal de eliminación y su antigüedad
│   ├── costos.py           rankings normalizados, elegibilidad, gravedad, costo
│   ├── modelo.py           red, modos de no elegibles y de causal, greedy, decisión manual
│   └── metricas.py         métricas de evaluación
└── tests/                  47 pruebas (modelo, datos con sección, causales, pipeline y app web)
```
