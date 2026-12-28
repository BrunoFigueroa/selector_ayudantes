"""Datos con sección (vinculación exacta), causal de eliminación y gravedad de la inelegibilidad."""
import pandas as pd
import pytest

from ayudantias import causales, costos, datos, modelo, pipeline
from ayudantias.config import Parametros

from rutas import OFERTA, RAIZ, saltar_sin_datos
from rutas import POSTULACIONES as XLSX


@pytest.fixture(scope="module")
def entradas():
    saltar_sin_datos()
    return pipeline.cargar(XLSX, OFERTA)


# --- secciones exactas ----------------------------------------------------------

def test_carga_formato_con_seccion(entradas):
    post, _ = entradas
    assert len(post) == 1232 and post["alumno"].nunique() == 144
    assert post["elegido_historico"].sum() == 124  # Seleccionado = Sí
    assert post["nota_convalidada"].sum() == 4     # nota "A"
    assert not post.duplicated(["alumno", "seccion"]).any()


def test_vinculacion_exacta(entradas):
    post, oferta = entradas
    sec = datos.tabla_secciones(post, "historico", oferta)
    # la sección de la postulación es el grupo de ayudantía (dos secciones SAP comparten el grupo 2)
    assert sec.at["CIT2107-CAT-02", "unidad"] == "CIT2107-CAT-G02"
    assert sec.at["CIT2107-CAT-02", "bloque"] == "MI 08:30"
    assert sec.at["CIT2006-LAB-03", "unidad"] == "CIT2006-LAB-03"
    # todas las unidades de la oferta aparecen una sola vez
    assert sec["unidad"].dropna().is_unique and set(sec["unidad"].dropna()) == set(oferta.index)
    # solo 5 secciones de postulación no existen en la programación (quedan sin bloque)
    assert sec["unidad"].isna().sum() == 5


def test_resultado_determinista(entradas):
    post, oferta = entradas
    a = pipeline.ejecutar(post, oferta, Parametros())
    b = pipeline.ejecutar(post, oferta, Parametros())
    pd.testing.assert_frame_equal(a.secciones, b.secciones)
    assert set(a.asign["id_postulacion"]) == set(b.asign["id_postulacion"])


def test_resultado_base_datos_con_seccion(entradas):
    post, oferta = entradas
    # escenario histórico: mismos cupos que el proceso manual, para comparar
    r = pipeline.ejecutar(post, oferta, Parametros.desde_json(RAIZ / "parametros.json").con(cupos="historico"))
    flujo = r.comparacion["Flujo costo mínimo"]
    assert flujo["cubiertos"] == flujo["cupos"] == 124
    assert flujo["choques horarios"] == 0 and flujo["excesos de tope"] == 0
    assert flujo["con causal reciente asignados"] == 0
    # con horarios exactos, el proceso manual tiene topes reales
    assert r.comparacion.loc["choques horarios", "Histórico (manual)"] == 2


# --- causal de eliminación ------------------------------------------------------

def test_leer_causal():
    assert causales.leer("No") == ([], None)
    assert causales.leer("Sí: 1-2021, 2-2023") == ([causales.indice(1, 2021), causales.indice(2, 2023)], None)
    assert causales.leer("Posible: 2-2026 (en curso)") == ([], causales.indice(2, 2026))
    assert causales.leer(None) == ([], None)
    assert causales.semestre_actual(configurado="1-2027") == causales.indice(1, 2027)
    assert causales.semestre_en_archivo(["No", "Posible: 2-2026 (en curso)"]) == "2-2026"
    assert causales.semestre_en_archivo(["No", "Sí: 1-2025"]) is None


def test_semestre_actual_por_fecha():
    import datetime
    assert causales.semestre_de_fecha(datetime.date(2027, 1, 15)) == causales.indice(1, 2027)
    assert causales.semestre_de_fecha(datetime.date(2027, 6, 30)) == causales.indice(1, 2027)
    assert causales.semestre_de_fecha(datetime.date(2027, 7, 1)) == causales.indice(2, 2027)
    assert causales.semestre_de_fecha(datetime.date(2026, 12, 31)) == causales.indice(2, 2026)
    # sin configurar, se usa la fecha de hoy (fijada en diciembre de 2026 por conftest.py)
    assert causales.semestre_actual() == causales.indice(2, 2026)


def _chico(filas, **param):
    """Postulaciones sintéticas: (alumno, seccion, nota, promedio, causal)."""
    df = pd.DataFrame(filas, columns=["alumno", "seccion", "nota", "promedio", "causal"])
    df = df.assign(id_postulacion=range(len(df)), prio_alumno=1, prio_profe=1.0, total_postulaciones=1,
                   elegido_historico=False, sigla="CIT0000", tipo="Cátedra")
    p = Parametros(**param)
    post = costos.anotar(df, p)
    sec = pd.DataFrame({"cupos": 1}, index=sorted(df["seccion"].unique()))
    return post, sec, p


ACTUAL = "Posible: 2-2026 (en curso)"  # causal «posible» del semestre en curso (2-2026)


def test_ventana_de_causal():
    filas = [("A", "S1", 6, 6, "Sí: 2-2025"), ("Z", "S2", 6, 6, ACTUAL)]
    post, _, _ = _chico(filas, ventana_causal=3)
    assert post.set_index("alumno").at["A", "causal_antiguedad"] == 2
    assert post.set_index("alumno").at["A", "causal_reciente"]
    assert not post.set_index("alumno").at["Z", "causal_reciente"]  # "posible" no cuenta por defecto
    post, _, _ = _chico(filas, ventana_causal=1)
    assert not post.set_index("alumno").at["A", "causal_reciente"]  # fuera de la ventana
    post, _, _ = _chico(filas, contar_causal_posible=True)
    assert post.set_index("alumno").at["Z", "causal_reciente"]


def test_causal_excluir_nunca_se_asigna():
    filas = [("A", "S1", 6, 6, "Sí: 1-2026"), ("Z", "S9", 6, 6, ACTUAL)]
    post, sec, p = _chico(filas, modo_causal="excluir")
    asign, _ = modelo.resolver(post, sec, p)
    assert "A" not in set(asign["alumno"])
    manual = modelo.decision_manual(post, asign, sec, p)
    assert manual.loc[manual["alumno"] == "A", "motivo"].iloc[0] == "causal de eliminación"


def test_causal_ultimo_recurso():
    filas = [
        ("A", "S1", 6, 6, "Sí: 1-2026"),   # S1: solo un alumno con causal -> entra (no hay otra opción)
        ("B", "S2", 7, 7, "Sí: 1-2026"),   # S2: el de causal es mejor en todo...
        ("C", "S2", 4, 4, "No"),           # ...pero hay uno sin causal (aunque no elegible) -> entra C
        ("Z", "S9", 6, 6, ACTUAL),
    ]
    post, sec, p = _chico(filas, modo_causal="ultimo_recurso")
    asign, info = modelo.resolver(post, sec, p)
    elegidos = dict(zip(asign["seccion"], asign["alumno"]))
    assert elegidos["S1"] == "A" and elegidos["S2"] == "C"


# --- gravedad de la inelegibilidad ------------------------------------------------

def test_gravedad_prefiere_al_que_esta_mas_cerca():
    # ejemplo del Secretario: promedio 4,1 con 6,5 en el ramo es mejor que promedio 4,9 con 4,1 en el ramo
    t = pd.DataFrame({"nota": [6.5, 4.1], "promedio": [4.1, 4.9]})
    g = costos.gravedad(t, Parametros())
    assert g[0] < g[1]
    filas = [("X", "S1", 6.5, 4.1, "No"), ("Y", "S1", 4.1, 4.9, "No"), ("Z", "S9", 6, 6, ACTUAL)]
    post, sec, p = _chico(filas)
    asign, _ = modelo.resolver(post, sec, p)
    assert dict(zip(asign["seccion"], asign["alumno"]))["S1"] == "X"
    # la gravedad suma exactamente g·gravedad al costo (con g = 0 no influye)
    post0, _, p0 = _chico(filas, peso_gravedad=0)
    for f, f0 in zip(post.itertuples(), post0.itertuples()):
        assert costos.costo_unitario(f, p) - costos.costo_unitario(f0, p0) == pytest.approx(p.peso_gravedad * f.gravedad)


def test_gravedad_solo_para_no_elegibles(entradas):
    post, _ = entradas
    a = costos.anotar(post, Parametros())
    assert (a.loc[a["elegible"], "gravedad"] == 0).all()
    assert (a.loc[~a["elegible"], "gravedad"] > 0).all()
    assert a["gravedad"].between(0, 1).all()


# --- planillas XML de Excel 2003 (SAP las exporta con extensión .xls) -------------

_XML_SAP = """<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"
 xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="Sheet1"><Table>
<Row><Cell><Data ss:Type="String">Asignatura</Data></Cell><Cell><Data ss:Type="String">Nombre Asig.</Data></Cell>
<Cell><Data ss:Type="String">Sección</Data></Cell><Cell><Data ss:Type="String">Descrip. Evento</Data></Cell>
<Cell><Data ss:Type="String">Horario</Data></Cell><Cell><Data ss:Type="String">Profesor</Data></Cell></Row>
<Row><Cell><Data ss:Type="String">CIT9999</Data></Cell><Cell><Data ss:Type="String">CURSO</Data></Cell>
<Cell><Data ss:Type="String">Sección 1</Data></Cell><Cell><Data ss:Type="String">CÁTEDRA 01</Data></Cell>
<Cell><Data ss:Type="String">LU JU 08:30 - 09:50</Data></Cell><Cell><Data ss:Type="String">PROFE UNO</Data></Cell></Row>
<Row><Cell><Data ss:Type="String">CIT9999</Data></Cell><Cell><Data ss:Type="String">CURSO</Data></Cell>
<Cell><Data ss:Type="String">Sección 1</Data></Cell><Cell><Data ss:Type="String">AYUDANTÍA OBLIGATORIA 01</Data></Cell>
<Cell><Data ss:Type="String">MI 10:00 - 11:20</Data></Cell></Row>
<Row/>
<Row><Cell><Data ss:Type="String">CIT9999</Data></Cell><Cell ss:Index="3"><Data ss:Type="String">Sección 2</Data></Cell>
<Cell><Data ss:Type="String">LABORATORIO 02</Data></Cell><Cell><Data ss:Type="String">VI 14:30 - 15:50</Data></Cell>
<Cell><Data ss:Type="Number">7</Data></Cell></Row>
</Table></Worksheet></Workbook>"""


def test_planilla_xml_de_excel_2003():
    import io
    tabla = datos.leer_planilla(io.BytesIO(_XML_SAP.encode()))
    assert list(tabla.columns) == list(datos.COLUMNAS_OFERTA)
    assert len(tabla) == 4                                   # incluye la fila vacía
    assert tabla.iloc[3]["Sección"] == "Sección 2"           # ss:Index salta la columna vacía
    assert tabla.iloc[3]["Profesor"] == 7.0                  # ss:Type="Number" -> número
    of = datos.cargar_oferta(io.BytesIO(_XML_SAP.encode()))
    assert of.loc["CIT9999-CAT-G01", "bloque"] == "MI 10:00"
    assert of.loc["CIT9999-CAT-G01", "profesor"] == "PROFE UNO"
    assert of.loc["CIT9999-LAB-02", "bloque"] == "VI 14:30"


# --- números con coma decimal y valores inválidos en las postulaciones ------------

def _postulaciones_texto(nota="5,3", promedio=" 5,8 ", ranking="2"):
    """Postulaciones mínimas con las notas como texto (como podría exportarlas otra plataforma)."""
    import io
    df = pd.DataFrame({
        "ID alumno": ["P1", "P2", "P3"], "Código": "CIT9999", "Asignatura": "CURSO", "Sección": [1, 1, "2 "],
        "Tipo de ayudante": "Cátedra", "Nota en el ramo": [nota, "A", ""], "Promedio": [promedio, "6.1", "4,9"],
        "Ranking del alumno": [ranking, "1", "1"], "Ranking del profesor": ["1", "", "2,0"],
    })
    b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0)
    return b


def test_postulaciones_con_coma_decimal():
    d = datos.cargar_postulaciones(_postulaciones_texto())
    assert d["nota"].tolist()[0] == 5.3 and pd.isna(d["nota"].tolist()[1]) and pd.isna(d["nota"].tolist()[2])
    assert d["nota_convalidada"].tolist() == [True if i == 1 else False for i in range(3)]
    assert d["promedio"].tolist() == [5.8, 6.1, 4.9]
    assert d["prio_profe"].tolist()[2] == 2.0 and pd.isna(d["prio_profe"].tolist()[1])
    assert d["num_seccion"].tolist() == [1, 1, 2]


@pytest.mark.parametrize("cambio, columna, valor", [
    ({"nota": "cinco"}, "Nota en el ramo", "cinco"),
    ({"promedio": "5,8x"}, "Promedio", "5,8x"),
    ({"ranking": "primero"}, "Ranking del alumno", "primero"),
])
def test_postulaciones_valor_invalido_indica_fila_y_valor(cambio, columna, valor):
    # el valor inválido está en la primera fila de datos: fila 2 de la planilla, alumno P1
    with pytest.raises(ValueError) as error:
        datos.cargar_postulaciones(_postulaciones_texto(**cambio))
    mensaje = str(error.value)
    assert f"«{columna}»" in mensaje
    assert f"fila 2 (alumno P1): «{valor}»" in mensaje
    assert "Corríjalos en esta fila:" in mensaje


def test_postulaciones_lista_todas_las_filas_invalidas():
    import io
    df = pd.read_excel(_postulaciones_texto(), engine="calamine")
    df["Promedio"] = ["5,8", "seis", "x"]
    b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0)
    with pytest.raises(ValueError) as error:
        datos.cargar_postulaciones(b)
    mensaje = str(error.value)
    assert "fila 3 (alumno P2): «seis»" in mensaje and "fila 4 (alumno P3): «x»" in mensaje
    assert "fila 2" not in mensaje


def test_postulaciones_informa_todas_las_columnas_con_problemas():
    with pytest.raises(ValueError) as error:
        datos.cargar_postulaciones(_postulaciones_texto(nota="cinco", promedio="5,8x"))
    mensaje = str(error.value)
    assert "«Nota en el ramo»" in mensaje and "«Promedio»" in mensaje


def test_postulaciones_lista_errores_sin_resumir():
    # 40 valores inválidos: se listan los 40, sin «… y N más»
    serie = pd.Series(["x"] * 40)
    with pytest.raises(ValueError) as error:
        datos._numeros(serie, "Promedio", pd.Series([f"P{i}" for i in range(40)]))
    mensaje = str(error.value)
    assert "Corríjalos en estas 40 filas:" in mensaje
    assert mensaje.count("\n- fila ") == 40 and "fila 41 (alumno P39)" in mensaje
    assert "más" not in mensaje


def _con_columnas(renombres, quitar=()):
    import io
    b = _postulaciones_texto()
    df = pd.read_excel(b, engine="calamine").rename(columns=renombres).drop(columns=list(quitar))
    salida = io.BytesIO(); df.to_excel(salida, index=False); salida.seek(0)
    return salida


def test_columnas_ignoran_mayusculas_acentos_y_espacios():
    original = datos.cargar_postulaciones(_postulaciones_texto())
    d = datos.cargar_postulaciones(_con_columnas({
        "ID alumno": "id ALUMNO", "Sección": " Seccion", "Nota en el ramo": "Nota  en el ramo ",
        "Ranking del profesor": "RANKING DEL PROFESOR"}))
    pd.testing.assert_frame_equal(d, original)
    assert d.attrs["opcionales_faltantes"] == ["Seleccionado", "Causal de eliminación"]


def test_columna_que_coincide_dos_veces_se_rechaza():
    import io
    df = pd.read_excel(_postulaciones_texto(), engine="calamine")
    df["seccion"] = df["Sección"]
    b = io.BytesIO(); df.to_excel(b, index=False); b.seek(0)
    with pytest.raises(ValueError, match="«Sección»: «Sección», «seccion»"):
        datos.cargar_postulaciones(b)


def test_columna_opcional_con_otro_nombre_se_informa():
    d = datos.cargar_postulaciones(_con_columnas({"Ranking del profesor": "Ranking profesor"}))
    assert "Ranking del profesor" in d.attrs["opcionales_faltantes"]
    assert d["prio_profe"].isna().all()
