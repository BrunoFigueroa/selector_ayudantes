"""Flujo completo del selector: datos -> red -> asignación -> métricas -> Excel.

Lo usan tanto la línea de comandos (main.py) como la interfaz web (app.py),
así ambas producen exactamente el mismo resultado con los mismos parámetros.
"""
import io
import time
from dataclasses import dataclass

import pandas as pd

from . import costos, datos, metricas, modelo

METODOS = ("Histórico (manual)", "Greedy por sección", "Flujo costo mínimo")


@dataclass
class Resultado:
    p: object
    post: pd.DataFrame
    secciones: pd.DataFrame
    oferta: pd.DataFrame | None
    horarios: dict | None
    asign: pd.DataFrame
    greedy: pd.DataFrame
    hist: pd.DataFrame
    info: dict
    comparacion: pd.DataFrame
    sin_cubrir: pd.DataFrame
    manual: pd.DataFrame
    carga: pd.DataFrame


def cargar(ruta_postulaciones, ruta_oferta=None):
    """Lee las entradas (lo lento y que no depende de los parámetros)."""
    post = datos.cargar_postulaciones(ruta_postulaciones)
    oferta = datos.cargar_oferta(ruta_oferta) if ruta_oferta is not None else None
    return post, oferta


def plantilla_elegibilidad(post):
    """Una fila por alumno con los criterios básicos y una columna para decidir a mano."""
    g = post.groupby("alumno")
    t = pd.DataFrame({
        "promedio_general": g["promedio"].first(),
        "cumple_promedio": g["cumple_promedio"].first().map({True: "SI", False: "NO"}),
        "postulaciones": g.size(),
        "postulaciones_cumplen_nota": g["cumple_nota"].sum().astype(int),
        "postulaciones_elegibles": g["elegible_calculado"].sum().astype(int),
    })
    bajo = post.loc[~post["cumple_nota"]].groupby("alumno")["sigla"].agg(lambda s: ";".join(sorted(set(s))))
    t["ramos_bajo_nota_minima"] = bajo.reindex(t.index).fillna("")
    if "causal_reciente" in post:
        t["causal_eliminacion"] = g["causal"].first().fillna("").astype(str)
        t["causal_reciente"] = g["causal_reciente"].first().map({True: "SI", False: "NO"})
    t["elegible_manual"] = ""
    return t.reset_index()


def ejecutar(post_crudo, oferta, p):
    """Resuelve el modelo con los parámetros `p` y calcula todo lo que se reporta.

    `info["segundos"]` mide solo el algoritmo de flujo; `info["segundos_calculo"]`, todo este cálculo
    (costos, flujo, greedy, métricas y tablas)."""
    t0 = time.perf_counter()
    post = costos.anotar(post_crudo, p)
    secciones = datos.tabla_secciones(post, p.cupos, oferta)
    horarios = datos.horarios_de_oferta(secciones) if oferta is not None else None

    asign, info = modelo.resolver(post, secciones, p, horarios)
    greedy = modelo.greedy_por_seccion(post, secciones, p, horarios)
    hist = modelo.historico(post)
    comparacion = pd.DataFrame({
        nombre: metricas.calcular(a, secciones, p, horarios)
        for nombre, a in zip(METODOS, (hist, greedy, asign))
    })

    carga = (asign.groupby("alumno").size().rename("asignadas").to_frame()
             .join(post.groupby("alumno")["total_postulaciones"].first())
             .join(hist.groupby("alumno").size().rename("asignadas_historico"))
             .fillna(0).astype(int).sort_values("asignadas", ascending=False))

    r = Resultado(p=p, post=post, secciones=secciones, oferta=oferta, horarios=horarios,
                  asign=asign, greedy=greedy, hist=hist, info=info, comparacion=comparacion,
                  sin_cubrir=modelo.no_cubiertas(asign, secciones),
                  manual=modelo.decision_manual(post, asign, secciones, p), carga=carga)
    info["segundos_calculo"] = time.perf_counter() - t0
    return r


def a_excel(r, destino=None):
    """Escribe el libro de resultados. Sin `destino` devuelve los bytes (para descargar)."""
    salida = destino if destino is not None else io.BytesIO()
    eleg_cols = ["alumno", "sigla", "tipo", "seccion", "promedio", "nota", "cumple_promedio", "cumple_nota",
                 "nota_convalidada", "elegible_calculado", "elegible", "gravedad", "causal", "causal_ultima", "causal_antiguedad",
                 "causal_reciente"]
    eleg_cols = [c for c in eleg_cols if c in r.post]
    with pd.ExcelWriter(salida) as xls:
        modelo.a_tabla(r.asign, r.secciones).to_excel(xls, sheet_name="Asignación", index=False)
        r.comparacion.to_excel(xls, sheet_name="Comparación")
        r.manual.to_excel(xls, sheet_name="Decisión manual", index=False)
        r.post[eleg_cols].to_excel(xls, sheet_name="Elegibilidad", index=False)
        plantilla_elegibilidad(r.post).to_excel(xls, sheet_name="Elegibilidad por alumno", index=False)
        r.carga.to_excel(xls, sheet_name="Carga por alumno")
        modelo.a_tabla(r.greedy, r.secciones).to_excel(xls, sheet_name="Greedy", index=False)
        r.secciones.to_excel(xls, sheet_name="Secciones")
        if r.oferta is not None:
            r.oferta.to_excel(xls, sheet_name="Oferta")
        pd.Series(vars(r.p), name="valor").astype(str).to_frame().to_excel(xls, sheet_name="Parámetros")
    return None if destino is not None else salida.getvalue()
