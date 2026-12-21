"""Configuración común de las pruebas.

El semestre actual de las causales se toma de la fecha de hoy; las pruebas lo fijan en 2-2026 (diciembre de
2026) para que sus resultados no cambien según el día en que se ejecutan.
"""
import datetime

import pytest

from ayudantias import causales


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    monkeypatch.setattr(causales, "hoy", lambda: datetime.date(2026, 12, 1))
