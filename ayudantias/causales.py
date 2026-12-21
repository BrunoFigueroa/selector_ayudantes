"""Causal de eliminación: lectura de la columna y antigüedad en semestres.

Formato de la columna "Causal de eliminación" (listas oficiales de SAP):
  "No"                          nunca cayó en causal.
  "Sí: 1-2021, 1-2022, 1-2026"  semestres en que cayó (semestre-año).
  "Posible: 2-2026 (en curso)"  solo posible en el semestre en curso (faltan notas).

El semestre actual sale de la fecha (enero a junio = semestre 1, julio a diciembre = semestre 2),
salvo que se fije a mano (`Parametros.semestre_actual`, p. ej. "2-2026").

La antigüedad de una causal es cuántos semestres pasaron desde la última:
con semestre actual 2-2026, una causal en 1-2026 tiene antigüedad 1, una en
2-2025 antigüedad 2, y así. Una causal "posible" del semestre en curso tiene
antigüedad 0.
"""
import datetime
import re

import pandas as pd

_SEMESTRE = re.compile(r"([12])-(\d{4})")


def indice(semestre, anio):
    """Número correlativo del semestre (para restar semestres)."""
    return int(anio) * 2 + int(semestre) - 1


def texto_semestre(idx):
    return f"{idx % 2 + 1}-{idx // 2}"


def leer(texto):
    """'Sí: 1-2021, 2-2023' -> ([índices], None); 'Posible: 2-2026 (en curso)' -> ([], índice)."""
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return [], None
    t = str(texto).strip()
    semestres = [indice(s, a) for s, a in _SEMESTRE.findall(t)]
    if t.lower().startswith("posible"):
        return [], (semestres[0] if semestres else None)
    if t.lower().startswith(("sí", "si")):
        return semestres, None
    return [], None


def hoy():
    """Fecha de hoy (función aparte para que las pruebas puedan fijarla)."""
    return datetime.date.today()


def semestre_de_fecha(fecha=None):
    """Índice del semestre de una fecha: enero a junio = semestre 1; julio a diciembre = semestre 2."""
    fecha = fecha or hoy()
    return indice(1 if fecha.month <= 6 else 2, fecha.year)


def semestre_actual(causales=None, configurado=None):
    """Índice del semestre en curso: el configurado ('2-2026') o, si no hay, el de la fecha de hoy.
    (`causales` se mantiene por compatibilidad; el semestre ya no se deduce del archivo.)"""
    if configurado:
        m = _SEMESTRE.fullmatch(str(configurado).strip())
        if not m:
            raise ValueError(f"semestre_actual debe tener la forma 2-2026 (es {configurado!r})")
        return indice(*m.groups())
    return semestre_de_fecha()


def semestre_en_archivo(causales):
    """Semestre que la columna marca «(en curso)», como texto ('2-2026'), o None. Sirve para avisar si
    no coincide con el semestre actual elegido."""
    marcados = [p for _, p in (leer(t) for t in causales) if p is not None]
    return texto_semestre(max(marcados)) if marcados else None


def anotar(post, configurado=None):
    """Columnas por postulación: última causal, antigüedad y si hay una posible en curso."""
    actual = semestre_actual(post["causal"], configurado)
    leidas = [leer(t) for t in post["causal"]]
    ultima = [max(s) if s else None for s, _ in leidas]
    post["causal_ultima"] = [texto_semestre(u) if u is not None else "" for u in ultima]
    post["causal_antiguedad"] = pd.array(
        [actual - u if (u is not None and actual is not None) else pd.NA for u in ultima], dtype="Int64")
    post["causal_posible"] = [p is not None for _, p in leidas]
    post.attrs["semestre_actual"] = texto_semestre(actual) if actual is not None else None
    return post
