"""
03_cargar_bd.py
---------------
Carga los CSVs normalizados de 02_datos_limpios/ en 03_base_datos/presupuestos_cuech.db
registrando cada archivo fuente (con su SHA-256) en `archivos_fuente` para garantizar
trazabilidad completa e idempotencia (cero duplicados en re-ejecuciones).

También expone funciones reutilizables (`cargar_dataframe_presupuesto`,
`cargar_dataframe_remuneraciones`) usadas por el módulo de carga del dashboard
en Streamlit (05_dashboard/app.py).

Uso CLI:
    python 04_scripts_etl/03_cargar_bd.py
    python 04_scripts_etl/03_cargar_bd.py --recargar
"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from config import DIR_CRUDOS, DIR_LIMPIOS, RUTA_BD, RUTA_SCHEMA, conectar


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as fh:
        for bloque in iter(lambda: fh.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def _mapa_universidades(con: sqlite3.Connection) -> Dict[str, int]:
    return {sigla: uid for uid, sigla in con.execute("SELECT id, sigla FROM universidades")}


def asegurar_esquema() -> None:
    if not RUTA_BD.exists():
        RUTA_BD.parent.mkdir(parents=True, exist_ok=True)
        with conectar() as con:
            con.executescript(RUTA_SCHEMA.read_text(encoding="utf-8"))


def cargar_dataframe_presupuesto(
    df: pd.DataFrame,
    nombre_archivo: str,
    tipo_archivo: str,
    hash_hex: str,
    observaciones: str = "",
    recargar: bool = False,
) -> Tuple[str, int]:
    """
    Inserta un DataFrame normalizado en `presupuesto` registrando el archivo en
    `archivos_fuente`. Si `hash_hex` ya existe y `recargar=False`, omite la carga.

    Retorna: (estado: 'INSERTADO' | 'OMITIDO_DUPLICADO', n_registros_insertados)
    """
    asegurar_esquema()
    tipo_arch = tipo_archivo.upper().lstrip(".")
    if tipo_arch not in {"PDF", "CSV", "XLSX", "XLS"}:
        tipo_arch = "CSV"

    with conectar() as con:
        existente = con.execute(
            "SELECT id, registros_insertados FROM archivos_fuente WHERE hash_sha256 = ?",
            (hash_hex,),
        ).fetchone()
        if existente:
            if not recargar:
                return ("OMITIDO_DUPLICADO", 0)
            # Borrar carga anterior en cascada
            con.execute("DELETE FROM archivos_fuente WHERE id = ?", (existente[0],))

        mapa_uni = _mapa_universidades(con)
        cur = con.execute(
            """
            INSERT INTO archivos_fuente
                (nombre_archivo, tipo, categoria, hash_sha256, registros_insertados, observaciones)
            VALUES (?, ?, 'PRESUPUESTO', ?, 0, ?)
            """,
            (nombre_archivo, tipo_arch, hash_hex, observaciones),
        )
        id_archivo = cur.lastrowid

        filas_sql = []
        for _, r in df.iterrows():
            id_uni = mapa_uni.get(str(r["sigla"]).strip().upper())
            if id_uni is None:
                raise ValueError(f"Sigla desconocida: {r['sigla']}")
            filas_sql.append(
                (
                    id_uni,
                    int(r["anio"]),
                    str(r["tipo"]).strip().upper(),
                    str(r["codigo_item"]).strip(),
                    int(r["nivel"]),
                    str(r["concepto"]).strip(),
                    float(r["monto_miles_pesos"]),
                    int(r["monto_original"]),
                    str(r["unidad_original"]).strip(),
                    str(r["version_presupuesto"]).strip().upper(),
                    str(r["fuente"]).strip(),
                    id_archivo,
                )
            )

        con.executemany(
            """
            INSERT OR REPLACE INTO presupuesto
                (id_uni, anio, tipo, codigo_item, nivel, concepto,
                 monto_miles_pesos, monto_original, unidad_original,
                 version_presupuesto, fuente, id_archivo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            filas_sql,
        )
        con.execute(
            "UPDATE archivos_fuente SET registros_insertados = ? WHERE id = ?",
            (len(filas_sql), id_archivo),
        )
    return ("INSERTADO", len(filas_sql))


def cargar_ley_2027(
    ruta_csv: Path,
    ruta_pdf_origen: Optional[Path] = None,
    recargar: bool = False,
) -> Tuple[str, int]:
    """Carga el CSV auditado del Proyecto de Ley de Presupuestos 2027 (Partida 09 Cap. 90)."""
    asegurar_esquema()
    df = pd.read_csv(ruta_csv, dtype={"partida": str, "capitulo": str, "programa": str, "subtitulo": str, "item": str, "asignacion": str, "codigo_completo": str, "glosa": str})
    df = df.fillna("")

    if ruta_pdf_origen and ruta_pdf_origen.exists():
        hash_hex = sha256_archivo(ruta_pdf_origen)
        nombre_arch = ruta_pdf_origen.name
        tipo_arch = "PDF"
    else:
        hash_hex = sha256_archivo(ruta_csv)
        nombre_arch = ruta_csv.name
        tipo_arch = "CSV"

    with conectar() as con:
        existente = con.execute(
            "SELECT id FROM archivos_fuente WHERE hash_sha256 = ?", (hash_hex,)
        ).fetchone()
        if existente:
            if not recargar:
                return ("OMITIDO_DUPLICADO", 0)
            con.execute("DELETE FROM archivos_fuente WHERE id = ?", (existente[0],))

        cur = con.execute(
            """
            INSERT INTO archivos_fuente
                (nombre_archivo, tipo, categoria, hash_sha256, registros_insertados, observaciones)
            VALUES (?, ?, 'LEY_PRESUPUESTO', ?, 0, ?)
            """,
            (nombre_arch, tipo_arch, hash_hex, "Partida 09 Cap. 90 - Subsecretaría de Educación Superior (Ley 2027)"),
        )
        id_archivo = cur.lastrowid

        filas_sql = [
            (
                str(r["partida"]),
                str(r["capitulo"]),
                str(r["programa"]),
                str(r["nombre_programa"]),
                str(r["tipo"]),
                str(r["subtitulo"]),
                str(r["item"]),
                str(r["asignacion"]),
                str(r["codigo_completo"]),
                int(r["nivel"]),
                str(r["denominacion"]),
                str(r["glosa"]),
                int(r["monto_miles_pesos"]),
                int(r["aplica_cuech"]),
                str(r["categoria_cuech"]),
                str(r["fuente"]),
                id_archivo,
            )
            for _, r in df.iterrows()
        ]
        con.executemany(
            """
            INSERT OR REPLACE INTO ley_presupuesto_2027
                (partida, capitulo, programa, nombre_programa, tipo, subtitulo,
                 item, asignacion, codigo_completo, nivel, denominacion, glosa,
                 monto_miles_pesos, aplica_cuech, categoria_cuech, fuente, id_archivo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            filas_sql,
        )
        con.execute(
            "UPDATE archivos_fuente SET registros_insertados = ? WHERE id = ?",
            (len(filas_sql), id_archivo),
        )
    return ("INSERTADO", len(filas_sql))


def cargar_todo_desde_limpios(recargar: bool = False) -> None:
    """
    Carga en SQLite todos los presupuestos limpios (texto + escaneados + ingestas)
    agrupándolos por `archivo_origen` para registrar exactamente 1 trazabilidad por PDF/CSV.
    """
    asegurar_esquema()
    marcos: List[pd.DataFrame] = []
    for nombre in ("presupuestos_pdf_texto.csv", "presupuestos_pdf_escaneados.csv"):
        ruta = DIR_LIMPIOS / nombre
        if ruta.exists():
            marcos.append(pd.read_csv(ruta, dtype={"codigo_item": str}))

    for extra in sorted(DIR_LIMPIOS.glob("ingesta_*.csv")):
        marcos.append(pd.read_csv(extra, dtype={"codigo_item": str}))

    if not marcos:
        print("[ERROR] No se encontraron CSVs limpios en 02_datos_limpios/. Ejecute primero 01 y 01b.", file=sys.stderr)
        sys.exit(1)

    df_all = pd.concat(marcos, ignore_index=True)

    print("=" * 84)
    print("  03_cargar_bd.py — Carga idempotente a presupuestos_cuech.db")
    print("=" * 84)

    total_insertados = 0
    total_omitidos = 0

    for archivo_origen, grp in df_all.groupby("archivo_origen", sort=True):
        ruta_orig = DIR_CRUDOS / str(archivo_origen)
        if ruta_orig.exists():
            hash_hex = sha256_archivo(ruta_orig)
            tipo_arch = ruta_orig.suffix.lstrip(".").upper()
        else:
            hash_hex = sha256_bytes(grp.to_csv(index=False).encode("utf-8"))
            tipo_arch = "CSV"

        siglas = sorted(grp["sigla"].unique().tolist())
        anios = sorted(grp["anio"].unique().tolist())
        obs = f"Universidades: {','.join(siglas)} | Años: {','.join(map(str, anios))}"
        estado, n = cargar_dataframe_presupuesto(
            df=grp,
            nombre_archivo=str(archivo_origen),
            tipo_archivo=tipo_arch,
            hash_hex=hash_hex,
            observaciones=obs,
            recargar=recargar,
        )
        if estado == "INSERTADO":
            total_insertados += n
        else:
            total_omitidos += 1
        print(f"[{estado:17s}] {str(archivo_origen)[:48]:48s} | filas={n:3d} | {obs}")

    # Cargar Proyecto Ley de Presupuestos 2027 (Partida 09 Cap. 90)
    ruta_ley = DIR_LIMPIOS / "ley_presupuesto_2027_partida09_cap90.csv"
    if ruta_ley.exists():
        estado_l, n_l = cargar_ley_2027(
            ruta_csv=ruta_ley,
            ruta_pdf_origen=DIR_CRUDOS / "09_Educacion.pdf",
            recargar=recargar,
        )
        print(f"[{estado_l:17s}] {'09_Educacion.pdf (Partida 09 Cap. 90)':48s} | filas={n_l:3d}")

    print("-" * 84)
    print(f"Resumen carga: {total_insertados} filas de presupuesto insertadas | {total_omitidos} archivos omitidos (ya cargados)")
    auditar_base_datos()


def auditar_base_datos() -> None:
    """Ejecuta verificación integral directamente sobre las tablas y vistas de SQLite."""
    print("=" * 84)
    print("  AUDITORÍA POST-CARGA EN SQLITE (presupuestos_cuech.db)")
    print("=" * 84)
    with conectar() as con:
        comp = pd.read_sql_query("SELECT * FROM v_comparativo_2025_2026 ORDER BY gastos_2026 DESC", con)
        n_arch = con.execute("SELECT COUNT(*) FROM archivos_fuente").fetchone()[0]
        n_pres = con.execute("SELECT COUNT(*) FROM presupuesto").fetchone()[0]
        n_ley = con.execute("SELECT COUNT(*) FROM ley_presupuesto_2027").fetchone()[0]
        tot_ley = con.execute(
            "SELECT SUM(monto_miles_pesos) FROM ley_presupuesto_2027 WHERE tipo='GASTO' AND nivel=1"
        ).fetchone()[0]
        ic = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk = con.execute("PRAGMA foreign_key_check").fetchall()

    assert ic == "ok", f"PRAGMA integrity_check falló: {ic}"
    assert not fk, f"PRAGMA foreign_key_check falló: {fk}"

    # Verificar que todas las 18 universidades tienen 2025 y 2026 y que Ingresos == Gastos
    for _, r in comp.iterrows():
        assert r["ingresos_2025"] > 0 and r["gastos_2025"] > 0, f"Falta 2025 para {r['sigla']}"
        assert r["ingresos_2026"] > 0 and r["gastos_2026"] > 0, f"Falta 2026 para {r['sigla']}"
        assert abs(r["ingresos_2025"] - r["gastos_2025"]) < 0.01, f"Descuadre 2025 en {r['sigla']}"
        assert abs(r["ingresos_2026"] - r["gastos_2026"]) < 0.01, f"Descuadre 2026 en {r['sigla']}"

    # Validación explícita exacta de ULS en SQLite
    uls = comp[comp["sigla"] == "ULS"].iloc[0]
    assert abs(uls["gastos_2025"] - 72_435_405.0) < 1e-6, f"ULS 2025 SQLite={uls['gastos_2025']}"
    assert abs(uls["gastos_2026"] - 80_285_001.0) < 1e-6, f"ULS 2026 SQLite={uls['gastos_2026']}"

    tot_2025 = comp["gastos_2025"].sum()
    tot_2026 = comp["gastos_2026"].sum()
    var_pct = ((tot_2026 - tot_2025) / tot_2025) * 100.0

    print(f"  Universidades cubiertas (2025 y 2026): {len(comp)} / 18")
    print(f"  Registros en presupuesto:              {n_pres:,}")
    print(f"  Registros en ley_presupuesto_2027:     {n_ley:,} (Total Cap. 90 = {tot_ley:,.0f} M$)")
    print(f"  Archivos trazados en archivos_fuente:  {n_arch}")
    print(f"  [ULS VALIDADA EN SQLITE] 2025 = {uls['gastos_2025']:,.0f} M$ | 2026 = {uls['gastos_2026']:,.0f} M$ ({uls['var_pct_gastos']:+.2f}%)")
    print(f"  [SISTEMA CUECH 18 UES]   2025 = {tot_2025:,.3f} M$ | 2026 = {tot_2026:,.3f} M$ ({var_pct:+.2f}%)")
    print("-" * 84)
    print(
        f"{'SIGLA':6s} {'VER25':10s} {'PPTO 2025 (M$)':>15s} {'VER26':10s} {'PPTO 2026 (M$)':>15s} {'VAR %':>8s} {'PERS 26 (M$)':>14s} {'INV.REAL 26':>13s}"
    )
    for _, r in comp.iterrows():
        print(
            f"{r['sigla']:6s} {str(r['version_2025']):10s} {r['gastos_2025']:15,.1f} "
            f"{str(r['version_2026']):10s} {r['gastos_2026']:15,.1f} {r['var_pct_gastos']:+7.2f}% "
            f"{r['personal_2026']:14,.1f} {r['inv_real_2026']:13,.1f}"
        )


if __name__ == "__main__":
    recargar_flag = "--recargar" in sys.argv
    cargar_todo_desde_limpios(recargar=recargar_flag)
