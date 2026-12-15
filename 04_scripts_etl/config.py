"""
Configuración compartida del proyecto (rutas relativas -> portable en Google Drive).

Todos los scripts del ETL y el dashboard importan este módulo para resolver
rutas sin depender del directorio desde donde se ejecuten.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

# Raíz del proyecto = carpeta padre de 04_scripts_etl/
RAIZ = Path(__file__).resolve().parent.parent

DIR_CRUDOS = RAIZ / "01_datos_crudos"
DIR_LIMPIOS = RAIZ / "02_datos_limpios"
DIR_BD = RAIZ / "03_base_datos"
DIR_ETL = RAIZ / "04_scripts_etl"
DIR_DASHBOARD = RAIZ / "05_dashboard"

RUTA_BD = DIR_BD / "presupuestos_cuech.db"
RUTA_SCHEMA = DIR_BD / "schema.sql"


def conectar(ruta: Path | str = RUTA_BD) -> sqlite3.Connection:
    """Abre una conexión SQLite con claves foráneas activadas."""
    con = sqlite3.connect(ruta)
    con.execute("PRAGMA foreign_keys = ON;")
    return con
