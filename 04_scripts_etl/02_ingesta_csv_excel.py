"""
02_ingesta_csv_excel.py
-----------------------
Ingesta y normaliza archivos CSV o Excel (.csv, .xlsx, .xls) de presupuestos
(o remuneraciones, módulo opcional) manejando:
  - Separadores ';', ',', tabulación o '|'
  - Codificaciones UTF-8 (con o sin BOM), Latin-1 / CP1252
  - Formatos chilenos de moneda ('$ 1.234.567', '72.435.405.-', '(500.000)', '-')
  - Nombres flexibles de columnas y resolución automática de universidad a sigla CUECH

Puede usarse por CLI (procesando CSV/Excel en 01_datos_crudos/) o importarse
desde el dashboard de Streamlit (05_dashboard/app.py).

Uso CLI:
    python 04_scripts_etl/02_ingesta_csv_excel.py [ruta_archivo ...]
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import pandas as pd

from config import DIR_CRUDOS, DIR_LIMPIOS, conectar
from ds180_catalog import (
    COLUMNAS_PRESUPUESTO_CSV,
    a_miles_pesos,
    auditar_presupuesto,
    calcular_nivel,
    limpiar_monto_cl,
    nombre_canonico,
    sin_tildes,
)

# Mapa rápido de alias / nombres normalizados -> sigla CUECH
ALIAS_UNIS: Dict[str, str] = {
    "uta": "UTA", "tarapaca": "UTA", "universidad de tarapaca": "UTA",
    "unap": "UNAP", "arturo prat": "UNAP", "universidad arturo prat": "UNAP",
    "ua": "UA", "antofagasta": "UA", "universidad de antofagasta": "UA",
    "uda": "UDA", "atacama": "UDA", "universidad de atacama": "UDA",
    "uls": "ULS", "la serena": "ULS", "universidad de la serena": "ULS",
    "uv": "UV", "valparaiso": "UV", "universidad de valparaiso": "UV",
    "upla": "UPLA", "playa ancha": "UPLA", "universidad de playa ancha": "UPLA",
    "uch": "UCH", "uchile": "UCH", "universidad de chile": "UCH",
    "usach": "USACH", "santiago": "USACH", "universidad de santiago de chile": "USACH",
    "umce": "UMCE", "metropolitana de ciencias de la educacion": "UMCE",
    "utem": "UTEM", "tecnologica metropolitana": "UTEM",
    "uoh": "UOH", "ohiggins": "UOH", "o'higgins": "UOH", "universidad de o'higgins": "UOH",
    "utalca": "UTALCA", "utal": "UTALCA", "talca": "UTALCA", "universidad de talca": "UTALCA",
    "ubb": "UBB", "biobio": "UBB", "bio-bio": "UBB", "universidad del bio-bio": "UBB",
    "ufro": "UFRO", "la frontera": "UFRO", "universidad de la frontera": "UFRO",
    "ulagos": "ULAGOS", "ula": "ULAGOS", "los lagos": "ULAGOS", "universidad de los lagos": "ULAGOS",
    "uaysen": "UAYSEN", "aysen": "UAYSEN", "universidad de aysen": "UAYSEN",
    "umag": "UMAG", "magallanes": "UMAG", "universidad de magallanes": "UMAG",
}


def resolver_sigla(valor: object) -> Optional[str]:
    """Resuelve una sigla o nombre de universidad estatal a su sigla oficial CUECH."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    clave = sin_tildes(str(valor)).replace("'", "")
    if clave in ALIAS_UNIS:
        return ALIAS_UNIS[clave]
    for alias, sigla in ALIAS_UNIS.items():
        if len(alias) >= 4 and alias.replace("'", "") in clave:
            return sigla
    return None


def leer_tabular(
    origen: Union[Path, bytes],
    nombre_archivo: Optional[str] = None,
    hoja: Union[int, str] = 0,
) -> pd.DataFrame:
    """
    Lee un CSV o Excel detectando automáticamente codificación (UTF-8 / Latin-1)
    y separador (';', ',', tab, '|'). Acepta ruta Path o bytes en memoria.
    """
    if isinstance(origen, Path):
        nombre = nombre_archivo or origen.name
        raw = origen.read_bytes()
    else:
        nombre = nombre_archivo or "archivo.csv"
        raw = origen

    ext = Path(nombre).suffix.lower()
    if ext in {".xlsx", ".xls"}:
        engine = "openpyxl" if ext == ".xlsx" else None
        return pd.read_excel(io.BytesIO(raw), sheet_name=hoja, dtype=str, engine=engine)

    # Detección de codificación para CSV
    texto: Optional[str] = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            texto = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if texto is None:
        texto = raw.decode("latin-1", errors="replace")

    # Detección de separador en las primeras líneas no vacías
    muestra = "\n".join([l for l in texto.splitlines() if l.strip()][:15])
    sep = ";"
    try:
        dialect = csv.Sniffer().sniff(muestra, delimiters=";,\t|")
        sep = dialect.delimiter
    except csv.Error:
        counts = {c: muestra.count(c) for c in (";", ",", "\t", "|")}
        sep = max(counts, key=counts.get) if max(counts.values()) > 0 else ","

    return pd.read_csv(io.StringIO(texto), sep=sep, dtype=str)


def _buscar_col(columnas_norm: Dict[str, str], candidatos: List[str]) -> Optional[str]:
    for cand in candidatos:
        if cand in columnas_norm:
            return columnas_norm[cand]
    for cand in candidatos:
        for k, orig in columnas_norm.items():
            if cand in k:
                return orig
    return None


def normalizar_presupuesto_tabular(
    df_raw: pd.DataFrame,
    archivo_origen: str,
    sigla_default: Optional[str] = None,
    anio_default: Optional[int] = None,
    unidad_default: str = "M$",
    version_default: str = "INICIAL",
    fuente_default: Optional[str] = None,
) -> Tuple[pd.DataFrame, List[str]]:
    """
    Normaliza un DataFrame crudo (proveniente de CSV o Excel) al esquema
    canónico de la tabla `presupuesto`.
    """
    if df_raw.empty:
        raise ValueError(f"El archivo '{archivo_origen}' está vacío.")

    cols_norm = {sin_tildes(str(c)).replace(" ", "_"): c for c in df_raw.columns}

    c_uni = _buscar_col(cols_norm, ["sigla", "universidad", "institucion", "id_uni"])
    c_anio = _buscar_col(cols_norm, ["anio", "ano", "periodo", "ejercicio"])
    c_tipo = _buscar_col(cols_norm, ["tipo", "tipo_item", "naturaleza", "clase"])
    c_cod = _buscar_col(cols_norm, ["codigo_item", "codigo", "subtitulo", "cod", "item"])
    c_conc = _buscar_col(cols_norm, ["concepto", "denominacion", "descripcion", "glosa", "nombre_item"])
    c_monto = _buscar_col(cols_norm, ["monto_miles_pesos", "monto_original", "monto", "presupuesto", "valor"])
    c_unid = _buscar_col(cols_norm, ["unidad_original", "unidad", "moneda"])
    c_ver = _buscar_col(cols_norm, ["version_presupuesto", "version", "estado"])
    c_fnt = _buscar_col(cols_norm, ["fuente", "decreto", "documento", "origen"])
    c_niv = _buscar_col(cols_norm, ["nivel"])

    if not c_cod or not c_monto:
        raise ValueError(
            f"Columnas mínimas no encontradas en '{archivo_origen}'. "
            f"Se requiere al menos código y monto. Columnas leídas: {list(df_raw.columns)}"
        )

    filas = []
    for _, row in df_raw.iterrows():
        sigla = resolver_sigla(row[c_uni]) if c_uni else sigla_default
        if not sigla:
            continue
        anio_val = int(float(str(row[c_anio]).strip())) if c_anio and pd.notna(row[c_anio]) else anio_default
        if not anio_val:
            continue

        tipo_raw = sin_tildes(str(row[c_tipo])) if c_tipo and pd.notna(row[c_tipo]) else ""
        if "ing" in tipo_raw:
            tipo = "INGRESO"
        elif "gas" in tipo_raw or "egr" in tipo_raw:
            tipo = "GASTO"
        else:
            continue

        cod = str(row[c_cod]).strip().replace(",", ".").rstrip(".")
        if not cod or cod.lower() in {"nan", "none", "total"}:
            continue

        monto_orig = limpiar_monto_cl(row[c_monto])
        if monto_orig is None:
            continue

        unidad = str(row[c_unid]).strip().upper() if c_unid and pd.notna(row[c_unid]) else unidad_default
        unidad = "$" if unidad in {"$", "PESOS", "CLP"} else "M$"

        # Si el archivo ya traía monto_miles_pesos como float y monto_original aparte, respetarlo
        if c_monto == cols_norm.get("monto_miles_pesos") and "monto_original" in cols_norm:
            m_orig_real = limpiar_monto_cl(row[cols_norm["monto_original"]])
            if m_orig_real is not None:
                monto_orig = m_orig_real
            monto_m = float(str(row[c_monto]).replace(",", "."))
        else:
            monto_m = a_miles_pesos(monto_orig, unidad)

        nivel = int(float(row[c_niv])) if c_niv and pd.notna(row[c_niv]) else calcular_nivel(cod)
        concepto_raw = str(row[c_conc]).strip() if c_conc and pd.notna(row[c_conc]) else ""
        concepto = nombre_canonico(tipo, cod, concepto_raw)

        version = str(row[c_ver]).strip().upper() if c_ver and pd.notna(row[c_ver]) else version_default
        if version not in {"INICIAL", "MODIFICADO", "DEFINITIVO", "REFORMULADO", "AJUSTE"}:
            version = "INICIAL"

        fuente = str(row[c_fnt]).strip() if c_fnt and pd.notna(row[c_fnt]) else (fuente_default or Path(archivo_origen).stem)

        filas.append(
            {
                "sigla": sigla,
                "anio": anio_val,
                "tipo": tipo,
                "codigo_item": cod,
                "nivel": nivel,
                "concepto": concepto,
                "monto_miles_pesos": monto_m,
                "monto_original": int(monto_orig),
                "unidad_original": unidad,
                "version_presupuesto": version,
                "fuente": fuente,
                "archivo_origen": archivo_origen,
            }
        )

    df_out = pd.DataFrame(filas, columns=COLUMNAS_PRESUPUESTO_CSV)
    alertas: List[str] = []
    if not df_out.empty:
        for (s, a), grp in df_out.groupby(["sigla", "anio"]):
            ok, errs = auditar_presupuesto(grp)
            if not ok:
                alertas.extend([f"{s} {a}: {e}" for e in errs])
    return df_out, alertas


def normalizar_remuneraciones_tabular(
    df_raw: pd.DataFrame,
    archivo_origen: str,
    sigla_default: Optional[str] = None,
    anio_default: Optional[int] = None,
) -> pd.DataFrame:
    """Módulo opcional para normalizar planillas CSV/Excel de remuneraciones (Transparencia Activa)."""
    cols_norm = {sin_tildes(str(c)).replace(" ", "_"): c for c in df_raw.columns}
    c_uni = _buscar_col(cols_norm, ["sigla", "universidad", "organismo", "institucion"])
    c_anio = _buscar_col(cols_norm, ["anio", "ano"])
    c_mes = _buscar_col(cols_norm, ["mes"])
    c_est = _buscar_col(cols_norm, ["estamento", "calidad", "cargo", "grado"])
    c_con = _buscar_col(cols_norm, ["tipo_contrato", "contrato", "calidad_juridica", "planta"])
    c_rem = _buscar_col(cols_norm, ["remuneracion_bruta", "remuneracion", "bruta", "sueldo", "monto"])

    if not c_rem:
        raise ValueError(f"No se encontró columna de remuneración en '{archivo_origen}'.")

    meses_txt = {
        "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
        "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    }
    filas = []
    for _, row in df_raw.iterrows():
        sigla = resolver_sigla(row[c_uni]) if c_uni else sigla_default
        anio = int(float(str(row[c_anio]).strip())) if c_anio and pd.notna(row[c_anio]) else anio_default
        if not sigla or not anio:
            continue
        mes_raw = sin_tildes(str(row[c_mes])) if c_mes and pd.notna(row[c_mes]) else "1"
        mes = meses_txt.get(mes_raw) or (int(float(mes_raw)) if mes_raw.isdigit() else 1)
        bruta = limpiar_monto_cl(row[c_rem])
        if bruta is None or bruta < 0:
            continue
        filas.append(
            {
                "sigla": sigla,
                "anio": anio,
                "mes": max(1, min(12, mes)),
                "estamento": str(row[c_est]).strip() if c_est and pd.notna(row[c_est]) else "No informado",
                "tipo_contrato": str(row[c_con]).strip() if c_con and pd.notna(row[c_con]) else "No informado",
                "remuneracion_bruta": float(bruta),
                "archivo_origen": archivo_origen,
            }
        )
    return pd.DataFrame(filas)


def procesar_archivos_crudos(rutas: Optional[List[Path]] = None) -> List[Path]:
    """Procesa archivos CSV/Excel de presupuestos presentes en 01_datos_crudos/."""
    DIR_LIMPIOS.mkdir(parents=True, exist_ok=True)
    if rutas is None:
        rutas = [
            p
            for p in sorted(DIR_CRUDOS.iterdir())
            if p.is_file()
            and p.suffix.lower() in {".csv", ".xlsx", ".xls"}
            and not p.name.startswith("_")
        ]
    generados: List[Path] = []
    if not rutas:
        print("[INFO] No hay archivos CSV/Excel adicionales en 01_datos_crudos/ para ingerir.")
        return generados

    for ruta in rutas:
        df_raw = leer_tabular(ruta)
        df_norm, alertas = normalizar_presupuesto_tabular(df_raw, archivo_origen=ruta.name)
        out = DIR_LIMPIOS / f"ingesta_{ruta.stem}.csv"
        df_norm.to_csv(out, index=False, encoding="utf-8-sig")
        print(f"[OK] {ruta.name} -> {out.name} ({len(df_norm)} registros)")
        for a in alertas:
            print(f"     [ALERTA] {a}")
        generados.append(out)
    return generados


if __name__ == "__main__":
    args = [Path(a) for a in sys.argv[1:]] if len(sys.argv) > 1 else None
    procesar_archivos_crudos(args)
