"""Pruebas del flujo compartido (pipeline) y de la interfaz web."""
import pandas as pd
import pytest

from ayudantias import pipeline
from ayudantias.config import Parametros

from rutas import OFERTA, POSTULACIONES, requiere_datos, saltar_sin_datos
from rutas import RAIZ as BASE


@pytest.fixture(scope="module")
def entradas():
    saltar_sin_datos()
    return pipeline.cargar(POSTULACIONES, OFERTA)


def test_pipeline_resultado_base(entradas):
    post, oferta = entradas
    p = Parametros.desde_json(BASE / "parametros.json")
    # toda la oferta: el escenario que se usa para asignar en un semestre real
    r = pipeline.ejecutar(post, oferta, p.con(cupos="oferta"))
    flujo = r.comparacion["Flujo costo mínimo"]
    assert (flujo["cubiertos"], flujo["cupos"]) == (163, 218)
    assert flujo["choques horarios"] == 0
    assert flujo["excesos de tope"] == 0
    # histórico (por defecto; mismos cupos que el proceso manual, para comparar)
    assert p.cupos == "historico"
    r = pipeline.ejecutar(post, oferta, p)
    flujo = r.comparacion["Flujo costo mínimo"]
    assert flujo["cubiertos"] == flujo["cupos"] == 124
    assert r.sin_cubrir.empty


def test_excel_en_memoria(entradas, tmp_path):
    post, oferta = entradas
    r = pipeline.ejecutar(post, oferta, Parametros())
    datos = pipeline.a_excel(r)
    ruta = tmp_path / "a.xlsx"
    ruta.write_bytes(datos)
    hojas = pd.read_excel(ruta, sheet_name=None, engine="calamine")
    assert {"Asignación", "Comparación", "Decisión manual", "Parámetros"} <= set(hojas)
    assert len(hojas["Asignación"]) == len(r.asign)


def test_app_sin_archivos_pide_subirlos():
    """Sin los dos archivos la app no usa ningún dato: muestra las instrucciones y se detiene."""
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(BASE / "app.py"), default_timeout=120).run()
    assert not at.exception
    assert not at.metric and not at.tabs
    assert "obligatorios" in at.info[0].value


@requiere_datos
def test_app_web_sin_errores():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(BASE / "app.py"), default_timeout=120)
    at.session_state["archivos_prueba"] = {"postulaciones": POSTULACIONES.read_bytes(),
                                           "oferta": OFERTA.read_bytes()}
    at.run()
    assert not at.exception
    assert at.metric[0].value == "124 / 124"  # histórico, datos con sección
    at.sidebar.selectbox[1].set_value("excluir").run()  # modo de no elegibles
    assert not at.exception
    assert at.metric[3].value == "0"  # ningún no elegible asignado
    at.sidebar.selectbox[2].set_value("ultimo_recurso").run()  # modo de causal de eliminación
    assert not at.exception


def _semestre_nuevo(columnas_quitar):
    """Postulaciones de 2026-2 sin algunas columnas, como vendrían antes de asignar."""
    import io
    df = pd.read_excel(POSTULACIONES, engine="calamine").drop(columns=columnas_quitar)
    b = io.BytesIO()
    df.to_excel(b, index=False)
    b.seek(0)
    return b


@requiere_datos
def test_semestre_nuevo_sin_seleccion():
    post, oferta = pipeline.cargar(_semestre_nuevo(["Seleccionado"]), OFERTA)
    assert not post["elegido_historico"].any()
    r = pipeline.ejecutar(post, oferta, Parametros(cupos="oferta"))
    flujo = r.comparacion["Flujo costo mínimo"]
    assert flujo["cupos"] == 218 and flujo["cubiertos"] == 163
    assert r.comparacion.loc["cubiertos", "Histórico (manual)"] == 0


@requiere_datos
def test_semestre_nuevo_sin_ranking():
    post, oferta = pipeline.cargar(_semestre_nuevo(["Seleccionado", "Ranking del profesor"]), OFERTA)
    r = pipeline.ejecutar(post, oferta, Parametros(cupos="oferta"))
    assert r.comparacion.loc["cubiertos", "Flujo costo mínimo"] > 0


@requiere_datos
def test_archivo_con_columnas_faltantes():
    with pytest.raises(ValueError, match="faltan las columnas: Código"):
        pipeline.cargar(_semestre_nuevo(["Código"]), None)
