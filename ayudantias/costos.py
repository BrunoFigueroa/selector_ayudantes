"""Costo de la arista H -> C:

  c_ij = a·P^O + b·P^E + c·P^A + [no elegible]·(d + g·gravedad)


Las tres preferencias son rankings normalizados a [0, 1] (0 = primera opción,
1 = última), así son comparables y, con a + b + c + d = 1, el costo de toda
arista queda en [0, 1]:

  P^O  oferta: posición del alumno en el ranking del profesor de la sección.
       Si el profesor no rankeó a algunos (o a nadie), esos postulantes van
       después de los rankeados, en el orden por defecto (P^A).
  P^E  estudiante: prioridad que el alumno le dio a esta postulación dentro
       de todas las suyas.
  P^A  asignatura: orden por defecto de la sección, por nota del ramo y luego
       promedio general (de mayor a menor).

Elegible: promedio general >= promedio_minimo y nota del ramo >= nota_minima_ramo
(nota faltante o convalidada no descalifica), salvo que el archivo de
elegibilidad diga otra cosa.

Gravedad (solo no elegibles, en [0, 1]): cuánto le falta al alumno para el
mínimo, con subpesos para la nota del ramo y el promedio general:

  gravedad = w_nota · déficit_nota + w_prom · déficit_promedio
  déficit  = min(1, max(0, mínimo − nota) / 2)   (2 puntos bajo el mínimo = déficit máximo)

Así, entre dos no elegibles, se prefiere al que está más cerca de cumplir, y
con w_nota > w_prom pesa más la nota del ramo (promedio 4,1 con 6,5 en el ramo
es mejor opción que promedio 4,9 con 4,1 en el ramo). d separa a elegibles de
no elegibles; g ordena a los no elegibles entre sí.

Causal de eliminación reciente (dentro de la ventana de semestres): según el
modo, la postulación no tiene arista ("excluir") o se le suma un costo tan
grande que solo se usa si no hay otra forma de cubrir el cupo ("ultimo_recurso",
orden lexicográfico: primero la cobertura, después la menor cantidad de
causales y recién después las preferencias).
"""
import pandas as pd

from . import causales

ESCALA = 1000  # los costos se redondean a enteros (milésimas) para el SSP
# costo de "último recurso": mayor que el costo de cualquier asignación completa
# sin causales (≤ (1 + g)·ESCALA por cupo), así nunca conviene una causal evitable
COSTO_ULTIMO_RECURSO = 10 ** 9


def _normalizar(rango, maximo):
    """(r - 1) / (R - 1), con 0 cuando la lista tiene un solo elemento."""
    den = (maximo - 1).where(maximo > 1)
    return ((rango - 1) / den).fillna(0.0).clip(0, 1)


def orden_por_defecto(post):
    """Posición de cada postulante en su sección por nota del ramo y promedio."""
    nota = post["nota"].fillna(post["promedio"])
    orden = post.assign(_n=nota).sort_values(["seccion", "_n", "promedio", "prio_alumno"],
                                             ascending=[True, False, False, True])
    return orden.groupby("seccion").cumcount().add(1).reindex(post.index)


def rank_profe_efectivo(post, orden_def):
    """Ranking del profesor; los no rankeados quedan al final, en el orden por defecto."""
    r = post["prio_profe"]
    max_rk = r.groupby(post["seccion"]).transform("max").fillna(0)
    sin = r.isna()
    pos_sin = orden_def.where(sin).groupby(post["seccion"]).rank(method="first")
    return r.where(~sin, max_rk + pos_sin)


def leer_elegibilidad_manual(ruta):
    """CSV (ruta o archivo abierto) con columnas alumno, elegible_manual (SI / NO / vacío)."""
    if ruta is None or ruta == "":
        return {}
    df = pd.read_csv(ruta, dtype=str).fillna("")
    if not {"alumno", "elegible_manual"} <= set(df.columns):
        raise ValueError("El CSV de elegibilidad debe tener las columnas «alumno» y «elegible_manual».")
    valores = {}
    for alumno, v in zip(df["alumno"], df["elegible_manual"]):
        v = v.strip().upper()
        if v in ("SI", "SÍ", "S", "1", "TRUE"):
            valores[alumno] = True
        elif v in ("NO", "N", "0", "FALSE"):
            valores[alumno] = False
        elif v:
            raise ValueError(f"elegible_manual inválido para {alumno}: {v!r} (use SI, NO o vacío)")
    return valores


def anotar(post, p):
    """Agrega a las postulaciones las columnas que usa el modelo."""
    post = post.copy()
    post["orden_defecto"] = orden_por_defecto(post)
    post["rank_profe_ef"] = rank_profe_efectivo(post, post["orden_defecto"])
    por_sec = post.groupby("seccion")
    post["P_O"] = _normalizar(post["rank_profe_ef"], por_sec["rank_profe_ef"].transform("max"))
    post["P_E"] = _normalizar(post["prio_alumno"], post.groupby("alumno")["prio_alumno"].transform("max"))
    post["P_A"] = _normalizar(post["orden_defecto"], por_sec["orden_defecto"].transform("max"))

    post["cumple_promedio"] = post["promedio"] >= p.promedio_minimo
    post["cumple_nota"] = post["nota"].isna() | (post["nota"] >= p.nota_minima_ramo)
    post["elegible_calculado"] = post["cumple_promedio"] & post["cumple_nota"]
    manual = {**leer_elegibilidad_manual(p.archivo_elegibilidad), **p.elegibilidad_manual}
    post["elegible"] = [manual.get(a, e) for a, e in zip(post["alumno"], post["elegible_calculado"])]
    post["gravedad"] = gravedad(post, p).where(~post["elegible"].astype(bool), 0.0)
    post["rankeado"] = post["prio_profe"].notna()

    if "causal" not in post:
        post["causal"] = None
    causales.anotar(post, p.semestre_actual)
    ant = post["causal_antiguedad"]
    dentro = ant.notna() & (ant >= 1) & (ant <= p.ventana_causal)
    post["causal_reciente"] = (dentro.fillna(False).astype(bool)
                               | (post["causal_posible"] & p.contar_causal_posible))
    return post


PUNTOS_DEFICIT_MAXIMO = 2.0  # puntos de nota bajo el mínimo que equivalen a la gravedad máxima


def _deficit(valor, minimo):
    return ((minimo - valor) / PUNTOS_DEFICIT_MAXIMO).clip(0, 1).fillna(0.0)


def gravedad(post, p):
    """Qué tan lejos está cada postulación de cumplir los mínimos, en [0, 1]."""
    s = p.subpeso_nota + p.subpeso_promedio
    wn, wp = (p.subpeso_nota / s, p.subpeso_promedio / s) if s else (0.5, 0.5)
    return (wn * _deficit(post["nota"], p.nota_minima_ramo)
            + wp * _deficit(post["promedio"], p.promedio_minimo)).round(6)


def costo_unitario(f, p, penalizar=True):
    """Costo de asignar la postulación f (fila de `anotar`): en [0, 1] si es elegible,
    hasta 1 + g si no lo es."""
    c = p.a * f.P_O + p.b * f.P_E + p.c * f.P_A
    if not f.elegible:
        c += p.peso_gravedad * getattr(f, "gravedad", 0.0)
        if penalizar:
            c += p.d
    return c


def costo_arista(f, p):
    """Costo entero de la arista H -> C."""
    c = round(ESCALA * costo_unitario(f, p, penalizar=p.modo_no_elegibles == "penalizar"))
    if p.modo_causal == "ultimo_recurso" and getattr(f, "causal_reciente", False):
        c += COSTO_ULTIMO_RECURSO
    return c


def arista_permitida(f, p, pasada=1):
    """Restricciones duras a nivel de postulación (si no se cumplen, no hay arista)."""
    if not f.rankeado and not p.incluir_no_rankeados:
        return False
    if p.modo_causal == "excluir" and getattr(f, "causal_reciente", False):
        return False
    if p.modo_no_elegibles == "excluir":
        return bool(f.elegible)
    if p.modo_no_elegibles == "dos_pasadas":
        return bool(f.elegible) == (pasada == 1)
    return True  # penalizar
