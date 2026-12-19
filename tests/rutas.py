"""Ubicación de los datos de prueba.

Los datos del semestre no están en el repositorio (contienen información de
alumnos). Las pruebas que los necesitan los buscan en la carpeta indicada por la
variable de entorno SELECTOR_DATOS o, si no está definida, en la carpeta
hermana del repositorio «Datos_selector_ayudantes». Si no existen, esas pruebas
se omiten (skip); las demás corren igual.
"""
import os
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
DATOS = Path(os.environ.get("SELECTOR_DATOS", RAIZ.parent / "Datos_selector_ayudantes"))
POSTULACIONES = DATOS / "postulaciones_ayudantias.xlsx"
OFERTA = DATOS / "Horarios Ing_inf.xls"

requiere_datos = pytest.mark.skipif(
    not (POSTULACIONES.exists() and OFERTA.exists()),
    reason=f"faltan los datos de prueba en {DATOS} (definir SELECTOR_DATOS)")


def saltar_sin_datos():
    """Para usar dentro de fixtures (las marcas no aplican a fixtures)."""
    if not (POSTULACIONES.exists() and OFERTA.exists()):
        pytest.skip(f"faltan los datos de prueba en {DATOS} (definir SELECTOR_DATOS)")
