"""
00_crear_bd.py
--------------
Crea (o actualiza) la base de datos SQLite a partir de 03_base_datos/schema.sql
y precarga el catálogo de las 18 universidades estatales.

El esquema es idempotente: ejecutar este script varias veces no duplica datos.

Uso:
    python 04_scripts_etl/00_crear_bd.py
"""
from __future__ import annotations

import sys

from config import RUTA_BD, RUTA_SCHEMA, conectar


def crear_bd() -> None:
    RUTA_BD.parent.mkdir(parents=True, exist_ok=True)
    schema = RUTA_SCHEMA.read_text(encoding="utf-8")

    with conectar() as con:
        con.executescript(schema)
        n_uni = con.execute("SELECT COUNT(*) FROM universidades").fetchone()[0]
        n_cls = con.execute("SELECT COUNT(*) FROM clasificador_ds180").fetchone()[0]

    print(f"[OK] Base de datos: {RUTA_BD}")
    print(f"     universidades:      {n_uni}")
    print(f"     clasificador_ds180: {n_cls}")

    if n_uni != 18:
        print("[ERROR] Se esperaban 18 universidades.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    crear_bd()
