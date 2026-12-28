"""Carga de postulaciones y secciones.

Cada fila de postulaciones trae la sección a la que se postuló y la causal de
eliminación del alumno. La sección coincide con el grupo de ayudantía
(cátedra/corrector) o de laboratorio de la programación SAP, así que el bloque
horario de cada unidad se conoce con exactitud: no hay ninguna parte aleatoria.
"""
import io
import unicodedata
import xml.etree.ElementTree as ET

import pandas as pd

COLUMNAS = {
    "ID alumno": "alumno",
    "Código": "sigla",
    "Asignatura": "curso",
    "Sección": "num_seccion",
    "Tipo de ayudante": "tipo",
    "Nota en el ramo": "nota",
    "Promedio": "promedio",
    "Ranking del alumno": "prio_alumno",
    "Ranking del profesor": "prio_profe",
    "Seleccionado": "seleccionado",
    "Causal de eliminación": "causal",
}
# pueden faltar en un semestre nuevo: sin "Seleccionado" (aún no se asigna), sin
# "Ranking del profesor" (los profesores todavía no rankean) o sin causales
OPCIONALES = ("Ranking del profesor", "Seleccionado", "Causal de eliminación")
PREFIJO_TIPO = {"Cátedra": "CAT", "Corrector": "COR", "Laboratorio": "LAB"}
VALORES_SELECCIONADO = ("SÍ", "SI", "S", "1", "TRUE", "VERDADERO")  # «Seleccionado» = Sí
# calamine lee .xls y .xlsx (xlrd, el lector de .xls de pandas, está obsoleto)
MOTOR_EXCEL = "calamine"
COLUMNAS_OFERTA = ("Asignatura", "Nombre Asig.", "Sección", "Descrip. Evento", "Horario", "Profesor")
# qué deja de funcionar si el archivo no trae una columna opcional (se avisa: puede ser un cambio de nombre)
EFECTO_OPCIONAL = {
    "Ranking del profesor": "no se usarán los rankings de los profesores (se ordena por notas)",
    "Seleccionado": "no hay asignación previa con qué comparar (escenario «Histórico»)",
    "Causal de eliminación": "no se aplicará la regla de causal de eliminación: ningún alumno queda excluido por causal",
}
# SAP también exporta «.xls» que en realidad son planillas XML de Excel 2003 (SpreadsheetML): texto, no un
# Excel binario. Ni calamine ni xlrd las leen, así que se interpretan aquí con la librería estándar.
_NS_SS = "urn:schemas-microsoft-com:office:spreadsheet"


def _es_spreadsheetml(contenido):
    inicio = contenido[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    return inicio.startswith(b"<?xml") and _NS_SS.encode() in contenido[:4096]


def _leer_spreadsheetml(contenido):
    """Primera hoja de una planilla XML de Excel 2003 como DataFrame (la primera fila son los encabezados)."""
    ns = {"ss": _NS_SS}
    hoja = ET.fromstring(contenido).find("ss:Worksheet/ss:Table", ns)
    if hoja is None:
        raise ValueError("La planilla XML no tiene ninguna hoja con datos.")
    filas = []
    for fila in hoja.findall("ss:Row", ns):
        salto = fila.get(f"{{{_NS_SS}}}Index")     # filas vacías omitidas: el índice salta (base 1)
        while salto and len(filas) < int(salto) - 1:
            filas.append({})
        valores, col = {}, 0
        for celda in fila.findall("ss:Cell", ns):
            indice = celda.get(f"{{{_NS_SS}}}Index")   # celdas vacías omitidas: el índice salta (base 1)
            col = int(indice) - 1 if indice else col
            dato = celda.find("ss:Data", ns)
            if dato is not None and dato.text is not None:
                texto = dato.text
                if dato.get(f"{{{_NS_SS}}}Type") == "Number":
                    try:
                        texto = float(texto)
                    except ValueError:
                        pass
                valores[col] = texto
            col += 1 + int(celda.get(f"{{{_NS_SS}}}MergeAcross", 0))
        filas.append(valores)
    if not filas:
        raise ValueError("La planilla XML está vacía.")
    ancho = max((max(f) + 1 for f in filas if f), default=0)
    tabla = [[f.get(i) for i in range(ancho)] for f in filas]
    encabezados = [str(h).strip() if h is not None else f"Columna {i + 1}" for i, h in enumerate(tabla[0])]
    return pd.DataFrame(tabla[1:], columns=encabezados)


def leer_planilla(fuente):
    """Lee un .xls/.xlsx (ruta o archivo subido). Acepta también las planillas XML de Excel 2003 que SAP
    exporta con extensión .xls."""
    if hasattr(fuente, "read"):
        contenido = fuente.read()
        if hasattr(fuente, "seek"):
            fuente.seek(0)
    else:
        with open(fuente, "rb") as f:
            contenido = f.read()
    if _es_spreadsheetml(contenido):
        return _leer_spreadsheetml(contenido)
    return pd.read_excel(io.BytesIO(contenido), engine=MOTOR_EXCEL)


def _clave_columna(nombre):
    """Nombre de columna sin mayúsculas, acentos ni espacios sobrantes: «Sección » = «seccion»."""
    texto = unicodedata.normalize("NFKD", str(nombre))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.split()).casefold()


def _alinear_columnas(df, esperadas, archivo):
    """Renombra a su nombre oficial las columnas que coinciden salvo mayúsculas, acentos o espacios.

    Solo toca las columnas que usa el programa. Si dos columnas del archivo corresponden a la misma, se detiene
    en vez de elegir una."""
    oficial = {_clave_columna(c): c for c in esperadas}
    encontradas = {}
    for col in df.columns:
        destino = oficial.get(_clave_columna(col))
        if destino is not None:
            encontradas.setdefault(destino, []).append(col)
    repetidas = {d: cols for d, cols in encontradas.items() if len(cols) > 1}
    if repetidas:
        detalle = "; ".join(f"«{d}»: " + ", ".join(f"«{c}»" for c in cols) for d, cols in repetidas.items())
        raise ValueError(f"El archivo de {archivo} tiene varias columnas que corresponden a la misma ({detalle}). "
                         "Deje solo una de cada una.")
    return df.rename(columns={cols[0]: d for d, cols in encontradas.items() if cols[0] != d})


def _faltantes(df, columnas, archivo):
    faltan = [c for c in columnas if c not in df.columns]
    if faltan:
        raise ValueError(f"Al archivo de {archivo} le faltan las columnas: {', '.join(faltan)}. "
                         "Revise el formato (la página de inicio de la aplicación lista las columnas).")


def _fila_excel(indice):
    """Fila de la planilla tal como se ve al abrirla: la 1 es el encabezado, los datos parten en la 2."""
    return int(indice) + 2


def _en_filas(filas):
    return "en esta fila" if len(filas) == 1 else f"en estas {len(filas)} filas"


def _lista_errores(filas):
    """Todas las filas con problema, una por línea (sin resumir: hay que corregirlas todas)."""
    return "\n".join(f"- {f}" for f in filas)


def _numeros(serie, columna, alumnos=None, permitidos=(), obligatoria=False):
    """Convierte una columna a número aceptando coma decimal («5,3») y espacios («5.3 »).

    Las celdas vacías quedan vacías (sin nota, sin ranking). Los textos de `permitidos` (p. ej. la «A» de
    convalidado) también quedan vacíos. Cualquier otro valor que no sea número detiene la carga con un
    mensaje: así un formato inesperado no se convierte en silencio en notas vacías."""
    texto = serie.astype("string").str.strip()
    vacio = serie.isna() | texto.eq("")
    permitido = texto.str.upper().isin([v.upper() for v in permitidos])
    numero = pd.to_numeric(texto.str.replace(",", ".", regex=False), errors="coerce")
    def donde(i):
        quien = f" (alumno {alumnos.loc[i]})" if alumnos is not None and pd.notna(alumnos.loc[i]) else ""
        return f"fila {_fila_excel(i)}{quien}"

    invalidos = serie[numero.isna() & ~vacio & ~permitido]
    if len(invalidos):
        filas = [f"{donde(i)}: «{v}»" for i, v in invalidos.items()]
        extra = f" o «{permitidos[0]}»" if permitidos else ""
        raise ValueError(f"La columna «{columna}» del archivo de postulaciones tiene valores que no son números"
                         f"{extra}. Corríjalos {_en_filas(filas)}:\n" + _lista_errores(filas))
    if obligatoria and numero.isna().any():
        filas = [donde(i) for i in serie.index[numero.isna()]]
        raise ValueError(f"La columna «{columna}» del archivo de postulaciones no puede estar vacía. "
                         f"Complétela {_en_filas(filas)}:\n" + _lista_errores(filas))
    return numero.astype("float64")


def cargar_postulaciones(ruta):
    df = leer_planilla(ruta)
    if df.empty:
        raise ValueError("El archivo de postulaciones no tiene filas.")
    df = _alinear_columnas(df, COLUMNAS, "postulaciones")
    _faltantes(df, [c for c in COLUMNAS if c not in OPCIONALES], "postulaciones")
    opcionales_faltantes = [c for c in OPCIONALES if c not in df.columns]
    for c in opcionales_faltantes:
        df[c] = None
    df = df[list(COLUMNAS)].rename(columns=COLUMNAS)
    desconocidos = set(df["tipo"]) - set(PREFIJO_TIPO)
    if desconocidos:
        raise ValueError(f"Tipos de ayudante desconocidos: {sorted(desconocidos)} "
                         f"(se esperan {', '.join(PREFIJO_TIPO)})")
    # columnas numéricas: se revisan todas y se informan juntos los problemas de todas las columnas
    texto_nota = df["nota"].astype(str).str.strip().str.upper()
    df["nota_convalidada"] = texto_nota.eq("A")  # "A" = convalidado: aprobado, sin nota
    errores, convertidas = [], {}
    for col, nombre, extra in (("num_seccion", "Sección", {"obligatoria": True}),
                               ("nota", "Nota en el ramo", {"permitidos": ("A",)}),
                               ("promedio", "Promedio", {}),
                               ("prio_profe", "Ranking del profesor", {}),
                               ("prio_alumno", "Ranking del alumno", {})):
        try:
            convertidas[col] = _numeros(df[col], nombre, df["alumno"], **extra)
        except ValueError as e:
            errores.append(str(e))
    if errores:
        raise ValueError("\n\n".join(errores))
    for col, valores in convertidas.items():
        df[col] = valores
    df["num_seccion"] = df["num_seccion"].astype(int)
    # sin orden del alumno: después de las que sí ordenó
    sin_prio = df["prio_alumno"].isna()
    if sin_prio.any():
        df.loc[sin_prio, "prio_alumno"] = df.groupby("alumno")["prio_alumno"].transform("max").fillna(0)[sin_prio] + 1
    df["elegido_historico"] = (df["seleccionado"].fillna("").astype(str).str.strip().str.upper()
                               .isin(VALORES_SELECCIONADO))
    df["seccion"] = [f"{s}-{PREFIJO_TIPO[t]}-{n:02d}" for s, t, n in zip(df["sigla"], df["tipo"], df["num_seccion"])]
    df["total_postulaciones"] = df.groupby("alumno")["alumno"].transform("size")
    df = df.reset_index(drop=True).reset_index(names="id_postulacion")
    # columnas opcionales que no vinieron (o vinieron con otro nombre): la aplicación lo avisa
    df.attrs["opcionales_faltantes"] = opcionales_faltantes
    return df


def tabla_secciones(df, modo_cupos="historico", oferta=None):
    """Una fila por sección con su capacidad (cupos).

    Con `oferta` (ver cargar_oferta) cada sección se vincula a su unidad real de
    la programación (bloque horario, profesor) y se agregan las unidades
    ofertadas que no recibieron postulantes.
    """
    agregados = dict(
        sigla=("sigla", "first"),
        curso=("curso", "first"),
        tipo=("tipo", "first"),
        postulantes=("alumno", "size"),
        rankeados=("prio_profe", "count"),
        elegidos_historico=("elegido_historico", "sum"),
        num_seccion=("num_seccion", "first"),
    )
    sec = df.groupby("seccion").agg(**agregados)
    sec["unidad"] = None
    if oferta is not None:
        sec = _vincular(sec, oferta)
    if modo_cupos == "historico":
        sec["cupos"] = (sec["elegidos_historico"] > 0).astype(int)
    elif modo_cupos == "todas":
        sec["cupos"] = (sec["rankeados"] > 0).astype(int)
    elif modo_cupos == "oferta":
        if oferta is None:
            raise ValueError("el modo de cupos 'oferta' requiere la programación académica")
        # toda unidad ofertada demanda un ayudante; las secciones de postulación
        # sin par en la oferta conservan el criterio "todas"
        sec["cupos"] = (sec["unidad"].notna() | (sec["rankeados"] > 0)).astype(int)
    else:
        raise ValueError(f"modo de cupos desconocido: {modo_cupos}")
    return sec


# ---------------------------------------------------------------------------
# Programación académica (SAP): "Horarios Ing_inf.xls"
# ---------------------------------------------------------------------------

def _bloque(horario):
    """'MI 11:30 - 12:50' -> 'MI 11:30' (bloques estándar de 80 min)."""
    partes = horario.split()
    return f"{partes[0]} {partes[1]}"


def cargar_oferta(ruta, prefijo="CIT"):
    """Unidades que demandan ayudante, una fila por (unidad, tipo).

    - Cátedra: un ayudante por evento AYUDANTÍA distinto. En cursos con
      laboratorio dos secciones SAP comparten cátedra y ayudantía ("MADRE"),
      por eso la unidad es el evento y no la sección SAP. Bloque = el de la ayudantía.
    - Corrector: mismo grupo que la cátedra; sin bloque (corrige fuera de horario).
      Si el curso no tiene ayudantía, un corrector por sección SAP.
    - Laboratorio: un ayudante por evento LABORATORIO. Bloque = el del laboratorio.
    """
    h = _alinear_columnas(leer_planilla(ruta).dropna(how="all"), COLUMNAS_OFERTA, "programación académica")
    _faltantes(h, COLUMNAS_OFERTA, "programación académica")
    h = h[h["Asignatura"].astype(str).str.startswith(prefijo)].copy()
    if h.empty:
        raise ValueError(f"La programación académica no tiene asignaturas {prefijo}.")
    h["evento"] = h["Descrip. Evento"].str.replace(r"\s*\d+$", "", regex=True)
    filas = []
    for sigla, g in h.groupby("Asignatura"):
        curso = g["Nombre Asig."].iloc[0]
        catedra = g[g["evento"].str.startswith("CÁTEDRA")]
        ayud = g[g["evento"].str.startswith("AYUDANTÍA")]
        grupos = ayud.groupby("Descrip. Evento")
        for evento, e in grupos:
            num = evento.split()[-1]
            secs = sorted(e["Sección"].unique())
            prof = catedra[catedra["Sección"].isin(secs)]["Profesor"].dropna()
            base = dict(sigla=sigla, curso=curso, secciones_sap=", ".join(secs),
                        profesor=prof.iloc[0] if len(prof) else None)
            filas.append(dict(base, unidad=f"{sigla}-CAT-G{num}", tipo="Cátedra", grupo=int(num),
                              bloque=_bloque(e["Horario"].iloc[0])))
            filas.append(dict(base, unidad=f"{sigla}-COR-G{num}", tipo="Corrector", grupo=int(num), bloque=None))
        if not len(ayud):
            for s, e in g.groupby("Sección"):
                prof = e["Profesor"].dropna()
                filas.append(dict(sigla=sigla, curso=curso, secciones_sap=s,
                                  profesor=prof.iloc[0] if len(prof) else None,
                                  unidad=f"{sigla}-COR-S{s.split()[-1]}", tipo="Corrector",
                                  grupo=int(s.split()[-1]), bloque=None))
        for evento, e in g[g["evento"].str.startswith("LABORATORIO")].groupby("Descrip. Evento"):
            prof = e["Profesor"].dropna()
            filas.append(dict(sigla=sigla, curso=curso,
                              secciones_sap=", ".join(sorted(e["Sección"].unique())),
                              profesor=prof.iloc[0] if len(prof) else None,
                              unidad=f"{sigla}-LAB-{evento.split()[-1]}", tipo="Laboratorio",
                              grupo=int(evento.split()[-1]), bloque=_bloque(e["Horario"].iloc[0])))
    return pd.DataFrame(filas).set_index("unidad")


def _vincular(sec, oferta):
    """Cada sección de postulación es el grupo (sigla, tipo, número) de la programación.

    Las secciones sin par en la oferta (p. ej. un laboratorio que SAP no
    programa) se conservan como unidades sin bloque conocido; las unidades
    ofertadas sin postulantes se agregan con 0 postulantes.
    """
    sec = sec.copy()
    clave = oferta.reset_index().set_index(["sigla", "tipo", "grupo"])["unidad"]
    sec["unidad"] = [clave.get((s, t, n)) for s, t, n in zip(sec["sigla"], sec["tipo"], sec["num_seccion"])]
    usadas = set(sec["unidad"].dropna())
    vacias = [dict(sigla=f.sigla, curso=f.curso, tipo=f.tipo, unidad=u, postulantes=0, rankeados=0,
                   elegidos_historico=0, num_seccion=int(f.grupo),
                   seccion=f"{f.sigla}-{PREFIJO_TIPO[f.tipo]}-{int(f.grupo):02d}")
              for u, f in zip(oferta.index, oferta.itertuples()) if u not in usadas]
    if vacias:
        sec = pd.concat([sec, pd.DataFrame(vacias).set_index("seccion")])
    # map en vez de join: la clave tiene nulos (secciones sin par) y el join de pandas falla con
    # ellos en el navegador (Pyodide); el resultado es el mismo
    for col in ("bloque", "profesor", "secciones_sap"):
        sec[col] = sec["unidad"].map(oferta[col])
    sec["en_oferta"] = sec["unidad"].notna()
    return sec


def horarios_de_oferta(secciones):
    """Bloque horario por sección (solo las que tienen bloque en la oferta)."""
    b = secciones["bloque"].dropna()
    return dict(zip(b.index, b))
