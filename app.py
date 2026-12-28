"""Interfaz web del selector de ayudantes (Streamlit).

Versión web: index.html la ejecuta en el navegador con stlite (los datos no salen del computador).
Ejecutar con Streamlit: streamlit run app.py
Usa el mismo flujo que la línea de comandos (ayudantias/pipeline.py).
"""
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from ayudantias import causales, costos, datos, modelo, pipeline
from ayudantias.config import CUPOS, MODOS_CAUSAL, MODOS_NO_ELEGIBLES, Parametros

T_INICIO = time.perf_counter()   # inicio de esta ejecución de la página (para el tiempo total)
BASE = Path(__file__).parent
BASE_P = Parametros.desde_json(BASE / "parametros.json")

# En la versión web (index.html, stlite) Python corre dentro del navegador (Pyodide/emscripten)
EN_NAVEGADOR = sys.platform == "emscripten"
PRIVACIDAD = (
    "🔒 **Todo se procesa en su navegador.** Los archivos no se envían a ningún servidor: no salen de este "
    "computador y se descartan al cerrar o recargar la página."
    if EN_NAVEGADOR else
    "Los archivos se usan solo en esta sesión y no se guardan; se procesan en el equipo donde corre la "
    "aplicación.")

ETIQ_CUPOS = {
    "historico": "Histórico: unidades con un seleccionado (comparar con el manual)",
    "todas": "Todas las secciones con ranking del profesor",
    "oferta": "Toda la oferta académica CIT",
}
ETIQ_MODOS = {
    "penalizar": "Penalizar (costo + d)",
    "dos_pasadas": "Dos pasadas (elegibles primero)",
    "excluir": "Excluir (quedan para decisión manual)",
}
ETIQ_CAUSAL = {
    "excluir": "No asignar nunca",
    "ultimo_recurso": "Solo si no hay otra opción",
}
METRICAS_CLAVE = ["% cobertura", "alumnos distintos", "choques horarios", "no elegibles asignados",
                  "con causal reciente asignados", "% 1a prio alumno", "% 1o por notas", "costo (misma función)"]

st.set_page_config(page_title="Selector de ayudantes", page_icon="🎓", layout="wide")


# ---------------------------------------------------------------------------
# Datos y resolución (con caché: cambiar un parámetro solo re-resuelve el flujo)
# ---------------------------------------------------------------------------

# Huella del código del modelo: forma parte de la llave de la caché, para que un cambio en
# ayudantias/*.py no deje resultados viejos en una app que sigue corriendo.
VERSION_MODELO = hashlib.sha1(b"".join(f.read_bytes() for f in sorted(
    (Path(__file__).parent / "ayudantias").glob("*.py")))).hexdigest()[:12]


@st.cache_data(show_spinner=False)
def cargar(post_bytes, oferta_bytes, version=VERSION_MODELO):
    """Lee los archivos subidos. Ningún dato se lee del disco del servidor."""
    return pipeline.cargar(io.BytesIO(post_bytes), io.BytesIO(oferta_bytes))


@st.cache_data(show_spinner=False, max_entries=32)
def resolver(post_bytes, oferta_bytes, params, version=VERSION_MODELO):
    post, oferta = cargar(post_bytes, oferta_bytes, version)
    return pipeline.ejecutar(post, oferta, Parametros(**params))


@st.cache_data(max_entries=8)
def excel(post_bytes, oferta_bytes, params, version=VERSION_MODELO):
    return pipeline.a_excel(resolver(post_bytes, oferta_bytes, params, version))


def cargar_csv_elegibilidad(subido):
    """Al subir un CSV nuevo, sus decisiones SI / NO pasan a la tabla editable de la pestaña Alumnos."""
    if subido is None or st.session_state.get("eleg_csv_id") == subido.file_id:
        return
    st.session_state["eleg_csv_id"] = subido.file_id
    st.session_state["eleg_manual"].update(costos.leer_elegibilidad_manual(io.BytesIO(subido.getvalue())))
    st.session_state["eleg_version"] += 1  # la tabla editable se redibuja con los valores nuevos


def leer_externas(texto):
    externas = {}
    for linea in texto.replace(",", "\n").splitlines():
        if not linea.strip():
            continue
        alumno, _, n = linea.partition(":")
        if not n.strip().isdigit():
            raise ValueError(f"Línea inválida en ayudantías externas: {linea!r} (formato P001: 1)")
        externas[alumno.strip()] = int(n)
    return externas


# ---------------------------------------------------------------------------
# Barra lateral: parámetros
# ---------------------------------------------------------------------------

@st.cache_data
def plantilla_postulaciones():
    """Libro vacío con las columnas que debe traer el archivo de postulaciones."""
    b = io.BytesIO()
    pd.DataFrame(columns=list(datos.COLUMNAS)).to_excel(b, index=False)
    return b.getvalue()


def pantalla_sin_datos():
    """Página de inicio mientras falte alguno de los dos archivos."""
    # todo en un solo bloque: al subir los archivos, el aviso de carga lo reemplaza de inmediato
    with st.empty().container():
        st.title("Selector de ayudantes")
        st.info("Para comenzar, suba en la barra lateral **las postulaciones** y **la programación académica** "
                "del semestre. Los dos archivos son obligatorios.")
        st.success(PRIVACIDAD)
        obligatorias = [c for c in datos.COLUMNAS if c not in datos.OPCIONALES]
        st.markdown(
            "**Postulaciones** (`.xls` o `.xlsx`): una fila por postulación.\n"
            f"- Columnas obligatorias: {', '.join(f'`{c}`' for c in obligatorias)}.\n"
            f"- Opcionales: {', '.join(f'`{c}`' for c in datos.OPCIONALES)}. Sin «Seleccionado» (antes de asignar) no "
            "hay comparación con el proceso manual; sin «Ranking del profesor» se ordena por notas; sin "
            "«Causal de eliminación» no se restringe a nadie.\n"
            "- «Sección» es el número de la ayudantía (cátedra y corrector) o del laboratorio en la programación.\n\n"
            "**Programación académica** (`.xls` o `.xlsx`, export de SAP): columnas "
            f"{', '.join(f'`{c}`' for c in datos.COLUMNAS_OFERTA)}.")
        st.download_button("Descargar plantilla de postulaciones (.xlsx)", plantilla_postulaciones(),
                           "plantilla_postulaciones.xlsx")
    st.stop()


def seccion_datos():
    """Carga obligatoria de las postulaciones y la programación académica del semestre."""
    sb = st.sidebar
    sb.header("Datos del semestre")
    post_up = sb.file_uploader("Postulaciones (.xls / .xlsx)", type=["xls", "xlsx"])
    oferta_up = sb.file_uploader("Programación académica SAP (.xls / .xlsx)", type=["xls", "xlsx"])
    if EN_NAVEGADOR:
        sb.caption("🔒 Se procesan en su navegador; no se envían a ningún servidor.")
    # las pruebas automáticas entregan los archivos por session_state (no hay archivos por defecto)
    prueba = st.session_state.get("archivos_prueba", {})
    post_bytes = post_up.getvalue() if post_up else prueba.get("postulaciones")
    oferta_bytes = oferta_up.getvalue() if oferta_up else prueba.get("oferta")
    if not (post_bytes and oferta_bytes):
        pantalla_sin_datos()
    # Aviso de carga en la página principal la primera vez que se procesan estos archivos (en la versión web
    # leer, resolver y dibujar toma unos segundos y, sin aviso, la página parece detenida)
    clave = hashlib.sha1(post_bytes + b"|" + oferta_bytes).hexdigest()
    aviso = st.empty()
    progreso = None
    if st.session_state.get("datos_listos") != clave:
        # un solo mensaje: mientras Python calcula, el navegador no recibe actualizaciones intermedias
        progreso = aviso.status("Cargando y procesando los archivos… (puede tardar unos segundos)",
                                state="running")
    try:
        post, oferta = cargar(post_bytes, oferta_bytes)
    except Exception as e:  # columnas faltantes, archivo dañado, etc.
        aviso.empty()
        sb.error("No se pudieron leer los datos: vea el detalle en la página.")
        st.title("Selector de ayudantes")
        st.error(f"**No se pudieron leer los datos.** {e}")
        st.stop()
    sb.caption(f"**Postulaciones:** {len(post):,} filas, {post['alumno'].nunique()} alumnos, "
               f"{post['sigla'].nunique()} cursos  \n**Programación:** {oferta['sigla'].nunique()} cursos CIT, "
               f"{len(oferta)} unidades")
    info = {"hay_historico": bool(post["elegido_historico"].any()),
            "hay_causal": bool(post["causal"].notna().any()),
            "semestre_archivo": causales.semestre_en_archivo(post["causal"]),
            "carga": (aviso, progreso, clave)}
    faltantes = post.attrs.get("opcionales_faltantes", [])
    for c in faltantes:
        sb.warning(f"Las postulaciones no traen la columna «{c}»: {datos.EFECTO_OPCIONAL[c]}. "
                   "Si la columna está con otro nombre, renómbrela y vuelva a subir el archivo.")
    if not info["hay_historico"] and "Seleccionado" not in faltantes:
        sb.info("Las postulaciones no traen asignación previa («Seleccionado»): no hay comparación con el proceso manual.")
    return post_bytes, oferta_bytes, info


def cupos_por_defecto(info):
    """El de parametros.json; sin asignación previa («Seleccionado»), toda la oferta."""
    if info["hay_historico"] or BASE_P.cupos != "historico":
        return BASE_P.cupos
    return "oferta"


def barra_lateral():
    post_bytes, oferta_bytes, info = seccion_datos()
    sb = st.sidebar
    sb.header("Parámetros")
    sb.caption("Valores iniciales: `parametros.json`.")

    sb.subheader("Pesos del costo")
    pa, pb, pc = BASE_P.proporciones()
    a = sb.slider("Profesor ($P^O$)", 0, 10, round(pa * 10), help="Ranking del profesor de la sección.")
    b = sb.slider("Estudiante ($P^E$)", 0, 10, round(pb * 10), help="Prioridad que el alumno dio a la postulación.")
    c = sb.slider("Asignatura ($P^A$)", 0, 10, round(pc * 10), help="Orden por nota del ramo y promedio.")
    d = sb.slider("Penalización no elegible (d)", 0.0, 0.95, BASE_P.d, 0.05,
                  help="Con d ≥ 0,6 un no elegible solo entra si ningún elegible puede cubrir el cupo.")
    if a + b + c == 0:
        sb.warning("Las tres proporciones son 0: se usan partes iguales.")
        a = b = c = 1

    sb.subheader("Capacidades")
    cupos = sb.selectbox("Cupos a cubrir", CUPOS, CUPOS.index(cupos_por_defecto(info)), format_func=ETIQ_CUPOS.get,
                         help="«Histórico» requiere la columna «Seleccionado» y sirve para comparar con el proceso manual; "
                              "para asignar un semestre se usa «Toda la oferta».")
    max_ay = sb.number_input("Máximo de ayudantías por alumno", 1, 10, BASE_P.max_ayudantias)
    cap_corr = sb.number_input("Máximo de correcciones por alumno", 0, 10, BASE_P.capacidad_correccion)
    no_rank = sb.checkbox("Incluir postulantes no rankeados por el profesor", BASE_P.incluir_no_rankeados)

    sb.subheader("Elegibilidad")
    prom = sb.number_input("Promedio general mínimo", 1.0, 7.0, BASE_P.promedio_minimo, 0.1)
    nota = sb.number_input("Nota mínima en el ramo", 1.0, 7.0, BASE_P.nota_minima_ramo, 0.1)
    modo = sb.selectbox("Postulantes no elegibles", MODOS_NO_ELEGIBLES,
                        MODOS_NO_ELEGIBLES.index(BASE_P.modo_no_elegibles), format_func=ETIQ_MODOS.get)
    sb.subheader("Gravedad de la inelegibilidad")
    sb.caption("Ordena a los no elegibles entre sí: se prefiere al que está más cerca de cumplir los mínimos. "
               "Una nota 2 puntos o más bajo el mínimo cuenta como el peor caso.")
    g = sb.slider("Peso de la gravedad (g)", 0.0, 1.0, BASE_P.peso_gravedad, 0.05,
                  help="Costo extra máximo de un no elegible según su gravedad, además de d. 0 = todos los "
                       "no elegibles valen lo mismo.")
    ayuda_imp = ("Importancia relativa de lo que le falta al alumno en la nota del ramo frente a lo que le falta "
                 "en el promedio general. Son proporciones: 6 y 4 equivale a 60 % y 40 %.")
    wn = sb.slider("Nota del ramo", 0, 10, round(BASE_P.subpeso_nota * 10), help=ayuda_imp)
    wp = sb.slider("Promedio general", 0, 10, round(BASE_P.subpeso_promedio * 10), help=ayuda_imp)
    if wn + wp == 0:
        sb.warning("Las dos importancias son 0: se usan partes iguales.")
        wn = wp = 1

    sb.subheader("Causal de eliminación")
    ventana = sb.slider("Ventana (semestres hacia atrás)", 0, 12, BASE_P.ventana_causal,
                        help="Una causal de eliminación dentro de estos últimos semestres restringe al alumno. "
                             "0 = no se consideran las causales.", disabled=not info["hay_causal"])
    modo_c = sb.selectbox("Alumnos con causal en la ventana", MODOS_CAUSAL, MODOS_CAUSAL.index(BASE_P.modo_causal),
                          format_func=ETIQ_CAUSAL.get, disabled=not info["hay_causal"],
                          help="«Solo si no hay otra opción»: se asignan únicamente si sin ellos el cupo "
                               "quedaría vacío.")
    posible = sb.checkbox("Contar la causal «posible» del semestre en curso", BASE_P.contar_causal_posible,
                          disabled=not info["hay_causal"],
                          help="Causal aún no confirmada porque faltan notas del semestre en curso.")
    # semestre actual: por defecto según la fecha (enero a junio = 1, julio a diciembre = 2); se puede cambiar
    por_fecha = causales.texto_semestre(causales.semestre_actual(configurado=BASE_P.semestre_actual))
    sem_def, anio_def = (int(x) for x in por_fecha.split("-"))
    c_sem, c_anio = sb.columns(2)
    sem = c_sem.selectbox("Semestre actual", (1, 2), index=sem_def - 1, disabled=not info["hay_causal"],
                          help="Referencia para contar cuántos semestres pasaron desde cada causal. Por "
                               "defecto se toma de la fecha: enero a junio = 1, julio a diciembre = 2.")
    anio = c_anio.number_input("Año", 2000, 2100, anio_def, step=1, disabled=not info["hay_causal"])
    semestre = f"{sem}-{int(anio)}"
    if info["hay_causal"]:
        origen = "según la fecha de hoy" if semestre == por_fecha else "elegido a mano"
        sb.caption(f"Semestre actual: **{semestre}** ({origen}).")
        if info["semestre_archivo"] and info["semestre_archivo"] != semestre:
            sb.warning(f"El archivo marca **{info['semestre_archivo']}** como semestre en curso, distinto del "
                       f"semestre actual elegido ({semestre}). Revise cuál corresponde.")
    if not info["hay_causal"]:
        sb.caption("Las postulaciones cargadas no traen «Causal de eliminación».")

    eleg_csv = sb.file_uploader("Elegibilidad manual (CSV, opcional)", type="csv",
                                help="Opcional: la decisión SI / NO por alumno también se puede marcar directamente "
                                     "en la pestaña «Alumnos». Un CSV (columnas alumno, elegible_manual) carga "
                                     "sus decisiones en esa tabla.")
    try:
        cargar_csv_elegibilidad(eleg_csv)
    except Exception as e:
        sb.error(f"No se pudo leer el CSV de elegibilidad: {e}")
    n_man = len(st.session_state["eleg_manual"])
    if n_man:
        sb.caption(f"Decisiones manuales de elegibilidad activas: {n_man} alumnos (pestaña «Alumnos»).")

    externas_txt = sb.text_area("Ayudantías en otros departamentos", placeholder="P001: 1\nP017: 2",
                                help="Se restan del máximo de ayudantías del alumno.")

    params = BASE_P.con_pesos(a, b, c, d=d, cupos=cupos, max_ayudantias=int(max_ay),
                              capacidad_correccion=int(cap_corr), incluir_no_rankeados=no_rank,
                              promedio_minimo=float(prom), nota_minima_ramo=float(nota),
                              modo_no_elegibles=modo,
                              peso_gravedad=float(g), subpeso_nota=wn / (wn + wp), subpeso_promedio=wp / (wn + wp),
                              ventana_causal=int(ventana), modo_causal=modo_c, contar_causal_posible=posible,
                              semestre_actual=semestre,
                              externas=leer_externas(externas_txt),
                              elegibilidad_manual=dict(st.session_state["eleg_manual"]))
    sb.caption(f"a = {params.a:.3f} · b = {params.b:.3f} · c = {params.c:.3f} · d = {params.d:.2f} · "
               f"g = {params.peso_gravedad:.2f}")
    return vars(params), post_bytes, oferta_bytes, info


# ---------------------------------------------------------------------------
# Vista de la red para un curso
# ---------------------------------------------------------------------------

def dot_curso(r, sigla, tipos, seccion=None):
    """Subred S -> E -> H -> C -> T de un curso (DOT); en verde las aristas con flujo."""
    post = r.post[(r.post["sigla"] == sigla) & r.post["tipo"].isin(tipos)]
    if seccion:
        post = post[post["seccion"] == seccion]
    if post.empty:
        return None
    hor = r.horarios or {}
    elegidas = set(r.asign["id_postulacion"])
    cupos = r.secciones["cupos"]
    lin = ['digraph G {', 'rankdir=LR; splines=line; nodesep=0.15; ranksep=1.8; outputorder=edgesfirst;',
           'node [fontname="Helvetica", fontsize=9, style=filled, fillcolor="#f4f4f5", color="#a1a1aa", height=0.22, margin="0.06,0.02"];',
           'edge [color="#d4d4d8", arrowsize=0.5];',
           'S [shape=circle, fillcolor="#1e3a8a", fontcolor=white]; T [shape=circle, fillcolor="#1e3a8a", fontcolor=white];',
           '{rank=source; S} {rank=sink; T}']
    verde = 'color="#16a34a", penwidth=2.2'
    alumnos_con_flujo, h_con_flujo = set(), set()
    for f in post.itertuples():
        bloque = hor.get(f.seccion, modelo.CORR)
        h = f'"H|{f.alumno}|{bloque}"'
        if f.id_postulacion in elegidas:
            alumnos_con_flujo.add(f.alumno)
            h_con_flujo.add(h)
        estilo = verde if f.id_postulacion in elegidas else ""
        color_et = "#15803d" if f.id_postulacion in elegidas else "#52525b"
        etiqueta = (f'taillabel="{costos.costo_arista(f, r.p)}", labeldistance=3.2, labelangle=12, '
                    f'labelfontsize=8, labelfontcolor="{color_et}"')
        lin.append(f'{h} -> "C|{f.seccion}" [{", ".join(x for x in (estilo, etiqueta) if x)}];')
    for alumno in post["alumno"].unique():
        filas = post.loc[post["alumno"] == alumno]
        fill = ("#fdba74" if filas["causal_reciente"].any() else
                "#fee2e2" if not filas["elegible"].all() else "#f4f4f5")
        lin.append(f'"E|{alumno}" [label="{alumno}", shape=box, fillcolor="{fill}"];')
        lin.append(f'S -> "E|{alumno}" [{verde if alumno in alumnos_con_flujo else ""}];')
    hs = {(f.alumno, hor.get(f.seccion, modelo.CORR)) for f in post.itertuples()}
    for alumno, bloque in sorted(hs):
        h = f'"H|{alumno}|{bloque}"'
        lin.append(f'{h} [label="{bloque}", shape=ellipse, fontsize=8];')
        lin.append(f'"E|{alumno}" -> {h} [{verde if h in h_con_flujo else ""}];')
    for s in post["seccion"].unique():
        n = int(cupos.get(s, 0))
        cubierto = r.asign["seccion"].eq(s).sum()
        fill = "#dcfce7" if n and cubierto >= n else ("#fef9c3" if n else "#e4e4e7")
        lin.append(f'"C|{s}" [label="{s}\\ncupos {n}", shape=box, fillcolor="{fill}"];')
        # sin cupo no hay arista C -> T; una invisible mantiene a T a la derecha
        lin.append(f'"C|{s}" -> T [{(verde if cubierto else "") if n else "style=invis"}];')
    lin.append("}")
    return "\n".join(lin)


VIZ_JS = "https://cdn.jsdelivr.net/npm/@viz-js/viz@3.32.0/dist/viz-global.js"
PAN_ZOOM_JS = "https://cdn.jsdelivr.net/npm/svg-pan-zoom@3.6.1/dist/svg-pan-zoom.min.js"


def mostrar_grafo(dot, alto=680):
    """Dibuja el DOT en el navegador (Graphviz compilado a WebAssembly) con zoom y arrastre."""
    # el DOT sale de los datos cargados: "<" escapado para que nada cierre el <script>
    dot_js = json.dumps(dot).replace("<", "\\u003c")
    html = f"""
<div id="g" style="width:100%;height:{alto}px;border:1px solid #e4e4e7;border-radius:8px;
     background:white;overflow:hidden;font-family:sans-serif"></div>
<script src="{VIZ_JS}"></script>
<script src="{PAN_ZOOM_JS}"></script>
<script>
const caja = document.getElementById("g");
Viz.instance().then(viz => {{
  const svg = viz.renderSVGElement({dot_js});
  svg.removeAttribute("width"); svg.removeAttribute("height");
  svg.style.width = "100%"; svg.style.height = "100%";
  caja.appendChild(svg);
  // La pestaña puede estar oculta al dibujar (ancho 0): el zoom se inicia, o se reajusta,
  // cuando la caja tiene tamaño real.
  let pz = null, ancho = 0;
  const ajustar = () => {{
    const w = caja.clientWidth;
    if (!w || w === ancho) return;
    ancho = w;
    if (!pz) {{
      pz = svgPanZoom(svg, {{zoomEnabled: true, controlIconsEnabled: true, fit: true, center: true,
                            minZoom: 0.05, maxZoom: 40, zoomScaleSensitivity: 0.3}});
    }} else {{
      pz.resize(); pz.fit(); pz.center();
    }}
  }};
  new ResizeObserver(ajustar).observe(caja);
  ajustar();
}}).catch(e => {{ caja.innerText = "No se pudo dibujar el grafo: " + e; }});
</script>"""
    st.iframe(html, height=alto + 12)


def dot_funcionamiento(r, info):
    """Diagrama del flujo completo: entradas -> preparación -> modelo -> salidas, con cifras actuales."""
    n_post, n_alum = len(r.post), r.post["alumno"].nunique()
    n_sec = int((r.secciones["postulantes"] > 0).sum())
    cupos = int(r.secciones["cupos"].sum())
    flujo = r.comparacion["Flujo costo mínimo"]
    p = r.p
    of = r.oferta
    def caja(id_, texto, color="#ffffff"):
        return f'{id_} [label="{texto}", fillcolor="{color}"];'
    lin = ['digraph G {', 'rankdir=LR; compound=true; nodesep=0.25; ranksep=0.45; newrank=true;',
           'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, color="#94a3b8", '
           'margin="0.15,0.08"];', 'edge [color="#64748b", arrowsize=0.6];',
           'subgraph cluster_in { label="1. Entradas"; style="rounded,filled"; fillcolor="#eff6ff"; color="#bfdbfe"; fontname="Helvetica-Bold";',
           caja("post", f"Postulaciones (Excel)\\n{n_post:,} postulaciones · {n_alum} alumnos"),
           caja("ofer", (f"Programación SAP (Excel)\\n{of['sigla'].nunique()} cursos CIT · {len(of)} unidades"
                         if of is not None else "Programación SAP\\n(no cargada)")),
           caja("par", f"Parámetros (barra lateral)\\na/b/c/d = {p.a:.2f}/{p.b:.2f}/{p.c:.2f}/{p.d:.2f}\\n"
                       f"tope {p.max_ayudantias} · cupos: {p.cupos}"),
           '}',
           'subgraph cluster_prep { label="2. Preparación de datos"; style="rounded,filled"; fillcolor="#f0fdf4"; color="#bbf7d0"; fontname="Helvetica-Bold";',
           caja("rec", f"Sección de cada postulación\\n(viene en los datos) → {n_sec} secciones"),
           caja("uni", "Unidades de demanda\\ncátedra · corrector · laboratorio\\n+ bloque horario"),
           caja("vin", "Vinculación sección ↔ grupo SAP\\nexacta"),
           caja("pref", "Preferencias normalizadas\\nP^O profesor · P^E alumno · P^A notas"),
           caja("eleg", f"Elegibilidad\\npromedio ≥ {p.promedio_minimo:.1f} · nota ≥ {p.nota_minima_ramo:.1f}\\n"
                        f"{int(r.post['elegible'].sum())} de {n_post} elegibles\\n"
                        f"causal en {p.ventana_causal} sem.: {r.post.loc[r.post['causal_reciente'], 'alumno'].nunique()} "
                        f"alumnos ({ETIQ_CAUSAL[p.modo_causal].lower()})"),
           '}',
           'subgraph cluster_mod { label="3. Modelo"; style="rounded,filled"; fillcolor="#fefce8"; color="#fde68a"; fontname="Helvetica-Bold";',
           caja("red", f"Red S → E → H → C → T\\n{r.info['nodos']} nodos · {r.info['aristas']} aristas\\n"
                       f"capacidades = reglas · costo = preferencias"),
           caja("ssp", f"Caminos mínimos sucesivos\\n(Dijkstra con potenciales)\\nflujo {r.info['flujo']} en "
                       f"{r.info['segundos'] * 1000:.0f} ms (solo el algoritmo)", "#fff7ed"),
           '}',
           'subgraph cluster_out { label="4. Resultados"; style="rounded,filled"; fillcolor="#faf5ff"; color="#e9d5ff"; fontname="Helvetica-Bold";',
           caja("asig", f"Asignación propuesta\\n{int(flujo['cubiertos'])} de {cupos} cupos cubiertos"),
           caja("comp", "Comparación\\n" + ("manual · greedy · flujo" if info["hay_historico"] else "greedy · flujo")),
           caja("man", f"Decisión manual\\n{len(r.sin_cubrir)} cupos sin cubrir"),
           caja("xls", "Excel descargable\\n(asignación + parámetros)"),
           '}',
           'post -> rec; post -> pref; post -> eleg; ofer -> uni; rec -> vin; uni -> vin;',
           'par -> eleg [style=dashed]; par -> red [style=dashed];',
           'vin -> red; pref -> red; eleg -> red; red -> ssp;',
           'ssp -> asig; asig -> comp; asig -> man; asig -> xls;',
           '}']
    return "\n".join(lin)


ETIQ_SI_NO = {True: "SI", False: "NO"}
SIN_DECISION = "—"  # sin decisión manual: se decide por las notas


def _aplicar_edicion(clave, alumnos):
    """Al pulsar «Aplicar cambios»: pasa lo editado en la tabla al diccionario de decisiones manuales."""
    for fila, cambios in st.session_state[clave]["edited_rows"].items():
        if "elegible_manual" not in cambios:
            continue
        alumno, valor = alumnos[int(fila)], cambios["elegible_manual"]
        if valor in ("SI", "NO"):
            st.session_state["eleg_manual"][alumno] = valor == "SI"
        else:
            st.session_state["eleg_manual"].pop(alumno, None)
    st.session_state["eleg_version"] += 1  # tabla nueva, ya con las decisiones aplicadas


def tabla_elegibilidad(r):
    """Elegibilidad por alumno, editable: la columna «Decisión manual» se aplica al modelo con «Aplicar cambios»."""
    st.markdown("**Elegibilidad por alumno**")
    st.caption("Marque **SI** (elegible) o **NO** (no elegible) en «Decisión manual»; «—» = se decide por "
               "las notas. Puede cambiar todas las filas que quiera: el modelo se resuelve de nuevo recién al "
               "pulsar **Aplicar cambios**. La decisión vale para todas las postulaciones del alumno; la causal "
               "de eliminación se trata aparte.")
    manual = st.session_state["eleg_manual"]
    plantilla = pipeline.plantilla_elegibilidad(r.post)
    plantilla["elegible_manual"] = plantilla["alumno"].map(lambda a: ETIQ_SI_NO.get(manual.get(a), SIN_DECISION))
    solo = st.checkbox("Mostrar solo alumnos con alguna postulación no elegible, causal o decisión manual",
                       key="eleg_filtro")
    vista = plantilla
    if solo:
        marca = (plantilla["postulaciones_elegibles"] < plantilla["postulaciones"]) | plantilla["elegible_manual"].ne(SIN_DECISION)
        if "causal_reciente" in plantilla:
            marca |= plantilla["causal_reciente"].eq("SI")
        vista = plantilla[marca]
    # la columna editable va junto al alumno, para no tener que desplazarse
    orden = ["alumno", "elegible_manual"] + [c for c in vista.columns if c not in ("alumno", "elegible_manual")]
    vista = vista[orden].reset_index(drop=True)
    clave = f"editor_eleg_{st.session_state['eleg_version']}_{solo}"
    # en un formulario: se editan todas las filas que se quiera y se aplican juntas con el botón
    formulario = st.form(f"form_{clave}", border=False)
    formulario.data_editor(
        vista, key=clave, hide_index=True, width="stretch", height=380,
        disabled=[c for c in vista.columns if c != "elegible_manual"],
        column_config={
            "alumno": "Alumno",
            "elegible_manual": st.column_config.SelectboxColumn(
                "Decisión manual ✎", options=[SIN_DECISION, "SI", "NO"], required=True,
                help=f"SI = elegible, NO = no elegible, {SIN_DECISION} = según las notas"),
            "promedio_general": st.column_config.NumberColumn("Promedio", format="%.2f"),
            "cumple_promedio": "Cumple promedio",
            "postulaciones": "Postulaciones",
            "postulaciones_cumplen_nota": "Cumplen nota",
            "postulaciones_elegibles": "Elegibles (notas)",
            "ramos_bajo_nota_minima": "Ramos bajo la nota mínima",
            "causal_eliminacion": "Causal de eliminación",
            "causal_reciente": "Causal en la ventana",
        },
    )
    formulario.form_submit_button("Aplicar cambios", type="primary", width="stretch",
                                  on_click=_aplicar_edicion, args=(clave, list(vista["alumno"])))
    b1, b2 = st.columns(2)
    b1.download_button("Descargar (CSV)", plantilla.replace({"elegible_manual": {SIN_DECISION: ""}}).to_csv(index=False).encode(), "elegibilidad.csv", "text/csv",
                       width="stretch")
    if b2.button("Quitar todas las decisiones manuales", disabled=not manual, width="stretch"):
        manual.clear()
        st.session_state["eleg_version"] += 1
        st.rerun()


# ---------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------

st.session_state.setdefault("eleg_manual", {})   # alumno -> True (SI) / False (NO)
st.session_state.setdefault("eleg_version", 0)
params, post_bytes, oferta_bytes, info = barra_lateral()
aviso_carga, progreso_carga, clave_datos = info["carga"]
# Aviso de recálculo: si estos parámetros no se han calculado en la sesión, resolver toma unos segundos
# (sobre todo en la versión web) y la página parece detenida sin un aviso visible
clave_params = hashlib.sha1((clave_datos + json.dumps(params, sort_keys=True, default=str)).encode()).hexdigest()
calculados = st.session_state.setdefault("params_calculados", set())
if progreso_carga is None and clave_params not in calculados:
    aviso_carga.status("Recalculando con los nuevos parámetros… (puede tardar unos segundos)", state="running")
try:
    _t = time.perf_counter()
    r = resolver(post_bytes, oferta_bytes, params, VERSION_MODELO)
    # si tardó mucho menos que el cálculo registrado, el resultado venía de la caché (mismos parámetros)
    REUTILIZADO = time.perf_counter() - _t < 0.5 * r.info.get("segundos_calculo", 0)
except Exception as e:  # datos subidos con otro formato, parámetros inválidos, etc.
    aviso_carga.empty()
    st.error(f"No se pudo resolver el modelo: {e}")
    st.stop()

st.title("Selector de ayudantes")
st.markdown(
    "Asignación de ayudantes a las unidades de ayudantía (cátedra, corrector y laboratorio) de la Escuela "
    "de Informática y Telecomunicaciones (UDP), con un modelo de **flujo máximo de costo mínimo**. "
    "Primero se cubre la mayor cantidad posible de cupos; entre esas asignaciones, se elige la de menor "
    "costo según las preferencias de profesores, estudiantes y el mérito académico. "
    "Ajuste los parámetros en la barra lateral: el modelo se resuelve de nuevo con cada cambio.")

if int(r.secciones["cupos"].sum()) == 0:
    aviso_carga.empty()
    st.warning("Con el escenario de cupos elegido no hay ninguna unidad que cubrir. Elija otro en "
               "«Cupos a cubrir» (por ejemplo, «Toda la oferta académica CIT»).")
    st.stop()

flujo = r.comparacion["Flujo costo mínimo"]
hist = r.comparacion["Histórico (manual)"]
if not info["hay_historico"]:
    r.comparacion = r.comparacion.drop(columns="Histórico (manual)")


def vs_manual(clave, color="normal"):
    """Argumentos de delta para st.metric; una diferencia nula se muestra sin flecha ni color."""
    if not info["hay_historico"]:
        return {}
    dif = int(flujo[clave] - hist[clave])
    if dif == 0:
        return dict(delta="igual que el manual", delta_color="off", delta_arrow="off")
    return dict(delta=f"{dif:+d} vs. manual", delta_color=color)


k = st.columns(6)
k[0].metric("Cupos cubiertos", f"{int(flujo['cubiertos'])} / {int(flujo['cupos'])}",
            f"{flujo['% cobertura']:.1f} % de cobertura", delta_color="off", delta_arrow="off")
k[1].metric("Ayudantes distintos", int(flujo["alumnos distintos"]),
            **vs_manual("alumnos distintos"))
k[2].metric("Choques horarios", int(flujo["choques horarios"]),
            **vs_manual("choques horarios", "inverse"))
k[3].metric("No elegibles asignados", int(flujo["no elegibles asignados"]),
            **vs_manual("no elegibles asignados", "inverse"))
k[4].metric("Con causal reciente", int(flujo["con causal reciente asignados"]),
            **vs_manual("con causal reciente asignados", "inverse"))
# el tiempo se escribe al final, cuando la página ya está completa (ver la última línea)
tiempo_ph = k[5].empty()

st.download_button("Descargar resultados (Excel)", excel(post_bytes, oferta_bytes, params, VERSION_MODELO),
                   "asignacion.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   type="primary")

tabs = st.tabs(["Asignación", "Comparación", "Decisión manual", "Red de flujo", "Alumnos", "Cómo funciona"])

with tabs[0]:
    tabla = modelo.a_tabla(r.asign, r.secciones)
    if "bloque" in tabla:
        tabla["bloque"] = tabla["bloque"].fillna("sin bloque (corrige)")
    f1, f2, f3 = st.columns([2, 2, 1])
    cursos = f1.multiselect("Curso", sorted(tabla["sigla"].unique()),
                            format_func=lambda s: f"{s} · {tabla.loc[tabla['sigla'] == s, 'curso'].iloc[0]}",
                            placeholder="Todos")
    tipos = f2.multiselect("Tipo", sorted(tabla["tipo"].unique()), placeholder="Todos")
    alumno = f3.text_input("Alumno", placeholder="P001")
    vista = tabla
    if cursos:
        vista = vista[vista["sigla"].isin(cursos)]
    if tipos:
        vista = vista[vista["tipo"].isin(tipos)]
    if alumno:
        vista = vista[vista["alumno"].str.contains(alumno.strip(), case=False)]
    columnas = {"sigla": "Sigla", "curso": "Curso", "tipo": "Tipo", "unidad": "Unidad", "bloque": "Bloque",
                "alumno": "Ayudante", "rank_profe_ef": "Ranking profesor", "prio_alumno": "Prioridad alumno",
                "orden_defecto": "Orden por notas", "nota": "Nota ramo", "promedio": "Promedio",
                "elegible": "Elegible", "gravedad": "Gravedad", "causal": "Causal de eliminación"}
    columnas = {k: v for k, v in columnas.items() if k in vista}
    st.dataframe(vista[list(columnas)].rename(columns=columnas), hide_index=True, width="stretch",
                 column_config={"Ranking profesor": st.column_config.NumberColumn(format="%d")})
    st.caption(f"{len(vista)} de {len(tabla)} asignaciones. «Ranking profesor» = 1 es su primera "
               "preferencia; los no rankeados van después, en orden por notas.")

with tabs[1]:
    st.markdown("Las asignaciones se evalúan con las mismas métricas y la misma función de costo. "
                "**Histórico** = la selección manual real (columna «Seleccionado» de las postulaciones); "
                "**Greedy** = cada sección toma, en orden, al mejor de su ranking que siga disponible.")
    if not info["hay_historico"]:
        st.info("Las postulaciones cargadas no traen la asignación manual: se compara solo con el greedy.")
    st.dataframe(r.comparacion, width="stretch")
    elegida = st.selectbox("Métrica para graficar", METRICAS_CLAVE, index=1)
    st.bar_chart(r.comparacion.loc[elegida], horizontal=True, height=200)

with tabs[2]:
    if r.sin_cubrir.empty:
        st.success("Todos los cupos quedaron cubiertos: no hay decisiones manuales pendientes.")
    else:
        st.warning(f"{len(r.sin_cubrir)} cupos sin cubrir. Abajo, sus candidatos y por qué el modelo no "
                   "los asignó, ordenados por costo (sin penalización).")
        st.dataframe(r.manual, hide_index=True, width="stretch")

with tabs[3]:
    st.markdown("Subred de un curso: **S → alumno (E) → bloque horario (H) → sección (C) → T**. "
                "En verde, las aristas por las que pasa flujo (las asignaciones). La etiqueta de cada "
                "arista de postulación es su costo en milésimas. Alumnos en rojo: no elegibles; en "
                "naranjo: con causal de eliminación reciente.")
    con_cupo = r.secciones[r.secciones["cupos"] > 0]
    siglas = sorted(set(con_cupo["sigla"]) & set(r.post["sigla"]))
    g1, g2, g3 = st.columns([3, 2, 2])
    sigla = g1.selectbox("Curso", siglas, index=0 if siglas else None,
                         format_func=lambda s: f"{s} · {r.post.loc[r.post['sigla'] == s, 'curso'].iloc[0]}")
    tipos_c = sorted(r.post.loc[r.post["sigla"] == sigla, "tipo"].unique()) if sigla else []
    cupos_tipo = {t: int(con_cupo.loc[(con_cupo["sigla"] == sigla) & (con_cupo["tipo"] == t), "cupos"].sum())
                  for t in tipos_c}
    tipo = g2.selectbox("Tipo", tipos_c,
                        index=next((i for i, t in enumerate(tipos_c) if cupos_tipo[t] > 0), 0),
                        format_func=lambda t: t if cupos_tipo[t] > 0 else f"{t} (sin cupos)")
    tsel = [tipo] if tipo else []
    secs = sorted(r.post.loc[(r.post["sigla"] == sigla) & r.post["tipo"].isin(tsel), "seccion"].unique())
    con_c = [x for x in secs if r.secciones["cupos"].get(x, 0) > 0]
    opciones = [None] + secs
    ssel = g3.selectbox("Sección", opciones, index=opciones.index(con_c[0]) if con_c else 0,
                        format_func=lambda s: "Todas (grafo grande)" if s is None else s)
    dot = dot_curso(r, sigla, tsel, ssel) if sigla and tsel else None
    if dot:
        sin_cupo = [x for x in (secs if ssel is None else [ssel]) if r.secciones["cupos"].get(x, 0) == 0]
        if sin_cupo:
            st.info(f"{len(sin_cupo)} de las secciones mostradas no tienen cupo en el escenario «{r.p.cupos}» "
                    "(en gris): no se les asigna a nadie. Para verlas con cupo, cambie «Cupos a cubrir».")
        mostrar_grafo(dot)
        st.caption("Rueda del mouse: zoom · arrastrar: mover · botones abajo a la derecha: acercar, alejar y "
                   "reiniciar la vista.")
    else:
        st.info("Elija un curso y un tipo.")
    st.caption("Las capacidades S → E (máximo de ayudantías) y E → H (una por bloque) son las restricciones "
               "duras; la red completa se resuelve de una vez para todos los cursos.")

with tabs[4]:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Ayudantías por alumno**")
        st.bar_chart(r.carga["asignadas"].value_counts().sort_index().rename("alumnos"), height=220)
        st.dataframe(r.carga, width="stretch", height=320)
    with c2:
        tabla_elegibilidad(r)

with tabs[5]:
    st.markdown("#### Flujo completo de la aplicación")
    st.caption("Las cifras corresponden a los datos y parámetros cargados ahora mismo.")
    st.graphviz_chart(dot_funcionamiento(r, info), width="stretch")
    st.markdown("""
**Ciclo de uso por semestre**
1. **Datos**: subir las postulaciones exportadas de la plataforma (con los rankings de los profesores) y la
   programación académica de SAP (obligatorios; no se guardan""" + (", y en la versión web no salen del navegador" if EN_NAVEGADOR else "") + """).
2. **Criterios**: ajustar pesos, tope de ayudantías, umbrales de elegibilidad y ayudantías externas.
3. **Revisión**: la pestaña *Asignación* trae la propuesta; *Decisión manual*, los cupos que el Secretario
   debe resolver; *Red de flujo*, la explicación de cada caso.
4. **Resultado**: descargar el Excel, que registra también los parámetros usados.
""")
    st.markdown(r"""
---
**Red de flujo.** `S → E_i → H_{i,h} → C_j → T`

| Arista | Capacidad | Costo | Qué representa |
|---|---|---|---|
| S → E_i | máximo de ayudantías del alumno *i* (menos las externas) | 0 | carga máxima |
| E_i → H_{i,h} | 1 (o el máximo de correcciones, para el bloque ficticio de corrección) | 0 | una ayudantía por bloque horario |
| H_{i,h} → C_j | 1 | c_ij | postulación del alumno *i* a la unidad *j* |
| C_j → T | cupos de la unidad *j* | 0 | demanda de ayudantes |

**Costo de la postulación** (preferencias normalizadas a [0, 1], con a + b + c + d = 1):
""")
    st.latex(r"c_{ij} = a\,P^O_{ij} + b\,P^E_{ij} + c\,P^A_{ij} + [\,i \text{ no elegible para } j\,]"
             r"\,(d + g\cdot\text{gravedad}_{ij})")
    st.markdown(r"""
- $P^O$: posición del alumno en el ranking del profesor (0 = primera opción).
- $P^E$: prioridad que el alumno le dio a esa postulación.
- $P^A$: orden de la sección por nota del ramo y promedio general.
- $d$: penalización por inelegibilidad (promedio o nota bajo el mínimo): separa a elegibles de no elegibles.
- $g$ · gravedad: ordena a los no elegibles entre sí. Gravedad = importancia del ramo × lo que falta en el ramo
  + importancia del promedio × lo que falta en el promedio (lo que falta = puntos bajo el mínimo / 2, hasta 1).
- **Causal de eliminación** dentro de la ventana de semestres: sin arista («no asignar nunca») o con un costo
  enorme («solo si no hay otra opción»: primero se cubren los cupos, después se minimiza la cantidad de
  causales y recién después las preferencias).

**Algoritmo.** Caminos mínimos sucesivos (Ford–Fulkerson aumentando siempre por el camino de menor costo,
con Dijkstra y potenciales), implementado desde cero en `ayudantias/flujo.py`. El resultado es un flujo
máximo (máxima cobertura) y, entre todos los flujos máximos, el de menor costo.

Código fuente, datos y documentación: ver el README del repositorio.
""")

# todo dibujado: se quita el aviso de carga y se recuerda que estos archivos ya se procesaron
aviso_carga.empty()
st.session_state["datos_listos"] = clave_datos
calculados.add(clave_params)

# Tiempo honesto: lo que tardó Python en esta actualización de la página (leer o reutilizar los datos,
# calcular y armar las tablas). Después el navegador todavía dibuja la página; eso no se puede medir desde
# Python y en la versión web suma cerca de un segundo más.
def _ms(seg):
    return f"{seg:.1f} s" if seg >= 1 else f"{seg * 1000:.0f} ms"


detalle = ("cálculo reutilizado (mismos parámetros)" if REUTILIZADO else
           f"cálculo {_ms(r.info.get('segundos_calculo', 0))} · algoritmo {_ms(r.info['segundos'])}")
tiempo_ph.metric("Tiempo de cálculo", _ms(time.perf_counter() - T_INICIO), detalle,
                 delta_color="off", delta_arrow="off",
                 help="Tiempo que tardó Python en esta actualización: cálculo del modelo (costos, flujo, greedy y "
                      "métricas) más armar las tablas. No incluye lo que tarda el navegador en dibujar la página "
                      "después" + (" (en la versión web, cerca de 1 s más)." if EN_NAVEGADOR else ".") +
                      " «Algoritmo»: solo el flujo máximo de costo mínimo. Si los parámetros ya se habían "
                      "calculado antes, se reutiliza ese resultado.")
