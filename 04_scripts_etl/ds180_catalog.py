"""
ds180_catalog.py
----------------
Taxonomía canónica del Clasificador Presupuestario Universitario
(Decreto Supremo N° 180/1987 del Ministerio de Hacienda), utilidades de
limpieza de montos chilenos, síntesis de totales de nivel 1 y auditoría
aritmética estricta.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

import pandas as pd

# Denominaciones canónicas de nivel 1 (D.S. 180/1987)
GRUPOS_INGRESO: Dict[str, str] = {
    "1": "Ingresos de Operación",
    "2": "Venta de Activos",
    "3": "Transferencias",
    "4": "Endeudamiento",
    "5": "Financiamiento Fiscal",
    "6": "Recuperación de Otros Préstamos",
    "7": "Otros Ingresos - Leyes Especiales",
    "8": "Saldo Inicial de Caja",
}

GRUPOS_GASTO: Dict[str, str] = {
    "1": "Gastos en Personal",
    "2": "Compra de Bienes y Servicios",
    "3": "Transferencias",
    "4": "Inversión Real",
    "5": "Inversión Financiera",
    "6": "Servicio de la Deuda",
    "7": "Compromisos Pendientes",
    "8": "Saldo Final de Caja",
}

ITEMS_INGRESO: Dict[str, str] = {
    "1.1": "Venta de Bienes y Servicios",
    "1.2": "Renta de Inversiones",
    "1.3": "Aranceles de Matrícula",
    "1.3.1": "Derechos Básicos de Matrícula",
    "1.3.2": "Aranceles por Pago Directo",
    "1.3.3": "Aranceles de Postgrado",
    "2.1": "Activos Físicos",
    "2.2": "Activos Financieros",
    "3.1": "Del Sector Privado",
    "3.2": "De Organismos del Sector Público y Entidades Públicas",
    "4.1": "Interno",
    "4.2": "Externo",
    "4.3": "Proveedores",
    "5.1": "Aporte Fiscal Directo",
    "5.2": "Aporte Fiscal Indirecto",
    "5.3": "Pagarés Universitarios de la Tesorería General de la República",
    "5.4": "Recuperación de Préstamos por Crédito Fiscal",
    "6.1": "Préstamos Inciso Tercero, Artículo 70, Ley N° 18.591",
    "6.2": "Otros Préstamos",
}

ITEMS_GASTO: Dict[str, str] = {
    "1.1": "Directivos",
    "1.2": "Académicos",
    "1.3": "No Académicos",
    "1.4": "Honorarios",
    "1.5": "Viáticos",
    "1.6": "Horas Extraordinarias",
    "1.7": "Jornales",
    "1.8": "Aportes Patronales",
    "2.1": "Consumos Básicos",
    "2.2": "Material de Enseñanza",
    "2.3": "Servicios de Impresión, Publicidad y Difusión",
    "2.4": "Arriendos de Inmuebles y Otros Arriendos",
    "2.5": "Gastos en Computación",
    "2.6": "Otros Servicios",
    "3.1": "Corporaciones de Televisión",
    "3.2": "Becas Estudiantiles",
    "3.3": "Fondos Centrales de Investigación",
    "3.4": "Fondos Centrales de Extensión",
    "3.5": "Otras Transferencias",
    "3.5.1": "Consejo de Rectores",
    "3.5.2": "Centros de Alumnos",
    "3.5.3": "Otros",
    "3.6": "Cumplimiento Art. 113 Ley N° 18.768",
    "4.1": "Maquinarias y Equipos",
    "4.2": "Vehículos",
    "4.3": "Terrenos y Edificios",
    "4.4": "Proyectos de Inversión",
    "4.5": "Operaciones de Leasing",
    "5.1": "Préstamos Estudiantiles",
    "5.1.1": "Préstamos Inciso Tercero, Artículo 70, Ley N° 18.591",
    "5.1.2": "Otros Préstamos",
    "5.2": "Compra de Títulos y Valores",
    "6.1": "Interna",
    "6.2": "Externa",
    "6.3": "Proveedores",
}

COLUMNAS_PRESUPUESTO_CSV = [
    "sigla",
    "anio",
    "tipo",
    "codigo_item",
    "nivel",
    "concepto",
    "monto_miles_pesos",
    "monto_original",
    "unidad_original",
    "version_presupuesto",
    "fuente",
    "archivo_origen",
]


def sin_tildes(texto: str) -> str:
    """Devuelve texto en minúsculas sin tildes ni caracteres de control."""
    nfkd = unicodedata.normalize("NFKD", texto or "")
    limpio = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", limpio).strip().lower()


def limpiar_monto_cl(valor: object) -> Optional[int]:
    """Convierte un texto de monto chileno (ej. '$ 72.435.405.-', '3 7.918.138', '-') a int."""
    if valor is None:
        return None
    if isinstance(valor, (int,)):
        return int(valor)
    if isinstance(valor, float):
        if pd.isna(valor):
            return None
        return int(round(valor))
    s = str(valor).strip()
    if not s or s in {"-", "–", "—", "$-", "$ -", "$", "N/A", "nan", "None"}:
        return 0
    # Quitar moneda, sufijos '.-', espacios internos (ej. '3 7.918.138')
    s = s.replace("M$", "").replace("m$", "").replace("$", "").strip()
    s = re.sub(r"\.-\s*$", "", s)
    s = re.sub(r"-\s*$", "", s)
    if not s:
        return 0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    elif s.startswith("-"):
        neg = True
        s = s[1:].strip()
    s = re.sub(r"\s+", "", s)
    # Caso decimal tipo '0.0' o '1234,00' (NUNCA truncar '.000' que es separador de miles)
    if re.fullmatch(r"\d+[.,]0{1,2}", s):
        s = re.split(r"[.,]", s)[0]
    # Quitar puntos de miles (o comas si vienen como miles estilo US, ej. 1,553,000)
    if "," in s and "." not in s:
        if re.fullmatch(r"\d{1,3}(,\d{3})+", s):
            s = s.replace(",", "")
        else:
            s = s.split(",")[0]
    elif "." in s and "," in s:
        # Formato chileno 1.234.567,89
        s = s.split(",")[0].replace(".", "")
    else:
        s = s.replace(".", "")
    if not re.fullmatch(r"\d+", s):
        return None
    val = int(s)
    return -val if neg else val


def calcular_nivel(codigo: str) -> int:
    partes = [p for p in str(codigo).strip().split(".") if p]
    return min(max(len(partes), 1), 3)


def nombre_canonico(tipo: str, codigo: str, fallback: str = "") -> str:
    if tipo == "INGRESO":
        return GRUPOS_INGRESO.get(codigo) or ITEMS_INGRESO.get(codigo) or fallback.strip()
    return GRUPOS_GASTO.get(codigo) or ITEMS_GASTO.get(codigo) or fallback.strip()


def inferir_subitem_codigo(tipo: str, texto: str, ultimo_codigo: str) -> Optional[str]:
    """Asigna código D.S. 180 a sub-ítems que vienen con guión ('- Derechos básicos...')."""
    t = sin_tildes(texto)
    if tipo == "INGRESO":
        if "derecho" in t and "matric" in t:
            return "1.3.1"
        if "pago directo" in t:
            return "1.3.2"
        if "post" in t and ("grado" in t or "titulo" in t):
            return "1.3.3"
        if ultimo_codigo.startswith("1.3"):
            if "directo" in t:
                return "1.3.2"
            if "basico" in t:
                return "1.3.1"
    else:
        if "consejo" in t and "rector" in t:
            return "3.5.1"
        if "centro" in t and "alumno" in t:
            return "3.5.2"
        if ultimo_codigo in {"3.5", "3.5.1", "3.5.2"} and "otro" in t:
            return "3.5.3"
        if ("inciso" in t or "inc." in t or "art" in t) and "70" in t and ultimo_codigo.startswith("5"):
            return "5.1.1"
        if ultimo_codigo in {"5.1", "5.1.1"} and "otro" in t and "prestam" in t:
            return "5.1.2"
    return None


def a_miles_pesos(monto_original: int, unidad_original: str) -> float:
    if unidad_original == "$":
        return round(monto_original / 1000.0, 3)
    return float(monto_original)


def consolidar_jerarquia(
    items: Dict[Tuple[str, str], Tuple[str, int]],
    sigla: str,
    anio: int,
    unidad_original: str,
    version_presupuesto: str,
    fuente: str,
    archivo_origen: str,
) -> pd.DataFrame:
    """
    Recibe un diccionario {(tipo, codigo): (concepto, monto_original)},
    reconcilia niveles 3 -> 2 -> 1 y completa los 8 grupos de nivel 1
    de INGRESO y GASTO para garantizar comparabilidad 100% uniforme.
    """
    datos = dict(items)

    # 1. Reconciliar padres de nivel 2 que tengan hijos de nivel 3 (1.3, 3.5, 5.1)
    padres_n2 = [("INGRESO", "1.3"), ("GASTO", "3.5"), ("GASTO", "5.1")]
    for tipo, cod_p in padres_n2:
        hijos = [v[1] for (t, c), v in datos.items() if t == tipo and c.startswith(cod_p + ".")]
        if hijos:
            suma_h = sum(hijos)
            actual = datos.get((tipo, cod_p))
            if actual is None or (actual[1] == 0 and suma_h != 0):
                datos[(tipo, cod_p)] = (nombre_canonico(tipo, cod_p), suma_h)

    # 2. Reconciliar/completar los 8 grupos de nivel 1 para INGRESO y GASTO
    for tipo, mapa_grupos in [("INGRESO", GRUPOS_INGRESO), ("GASTO", GRUPOS_GASTO)]:
        for g in [str(i) for i in range(1, 9)]:
            hijos_n2 = [
                v[1]
                for (t, c), v in datos.items()
                if t == tipo and calcular_nivel(c) == 2 and c.split(".")[0] == g
            ]
            actual = datos.get((tipo, g))
            if actual is None:
                val = sum(hijos_n2) if hijos_n2 else 0
                datos[(tipo, g)] = (mapa_grupos[g], val)
            elif actual[1] == 0 and hijos_n2 and sum(hijos_n2) != 0:
                datos[(tipo, g)] = (actual[0] or mapa_grupos[g], sum(hijos_n2))

    # 3. Ordenar limpiamente (INGRESO primero, luego GASTO; orden numérico de código)
    def clave_orden(kv: Tuple[Tuple[str, str], Tuple[str, int]]) -> Tuple[int, List[int]]:
        (tipo, cod), _ = kv
        partes = [int(p) if p.isdigit() else 99 for p in cod.split(".")]
        return (0 if tipo == "INGRESO" else 1, partes)

    filas = []
    for (tipo, cod), (concepto, monto_orig) in sorted(datos.items(), key=clave_orden):
        filas.append(
            {
                "sigla": sigla,
                "anio": int(anio),
                "tipo": tipo,
                "codigo_item": cod,
                "nivel": calcular_nivel(cod),
                "concepto": nombre_canonico(tipo, cod, concepto),
                "monto_miles_pesos": a_miles_pesos(monto_orig, unidad_original),
                "monto_original": int(monto_orig),
                "unidad_original": unidad_original,
                "version_presupuesto": version_presupuesto,
                "fuente": fuente,
                "archivo_origen": archivo_origen,
            }
        )
    return pd.DataFrame(filas, columns=COLUMNAS_PRESUPUESTO_CSV)


def auditar_presupuesto(
    df: pd.DataFrame,
    total_ing_esperado: Optional[int] = None,
    total_gas_esperado: Optional[int] = None,
) -> Tuple[bool, List[str]]:
    """
    Auditoría aritmética estricta sobre un DataFrame normalizado (1 universidad, 1 año).
    Verifica:
      1. Suma nivel 1 INGRESO == total_ing_esperado (si se entrega)
      2. Suma nivel 1 GASTO == total_gas_esperado (si se entrega)
      3. Suma nivel 1 INGRESO == Suma nivel 1 GASTO
      4. Para cada grupo 1..8 con hijos nivel 2, suma(hijos) == grupo nivel 1
      5. Para cada ítem nivel 2 con hijos nivel 3, suma(hijos) == ítem nivel 2
    """
    errores: List[str] = []
    n1 = df[df["nivel"] == 1]
    ing_tot = int(n1[n1["tipo"] == "INGRESO"]["monto_original"].sum())
    gas_tot = int(n1[n1["tipo"] == "GASTO"]["monto_original"].sum())

    if total_ing_esperado is not None and ing_tot != total_ing_esperado:
        errores.append(
            f"INGRESOS suma nivel1={ing_tot:,} != esperado={total_ing_esperado:,} (diff={ing_tot - total_ing_esperado:+,})"
        )
    if total_gas_esperado is not None and gas_tot != total_gas_esperado:
        errores.append(
            f"GASTOS suma nivel1={gas_tot:,} != esperado={total_gas_esperado:,} (diff={gas_tot - total_gas_esperado:+,})"
        )
    if ing_tot != gas_tot:
        errores.append(
            f"DESCUADRE INGRESO vs GASTO: ing={ing_tot:,} vs gas={gas_tot:,} (diff={ing_tot - gas_tot:+,})"
        )

    # Revisar consistencia jerárquica nivel 2 -> nivel 1 y nivel 3 -> nivel 2
    for tipo in ("INGRESO", "GASTO"):
        sub = df[df["tipo"] == tipo]
        mapa = dict(zip(sub["codigo_item"], sub["monto_original"]))
        for g in [str(i) for i in range(1, 9)]:
            h2 = sub[(sub["nivel"] == 2) & (sub["codigo_item"].str.startswith(g + "."))]
            if not h2.empty:
                s2 = int(h2["monto_original"].sum())
                if s2 != mapa.get(g, 0):
                    errores.append(
                        f"{tipo} grupo {g}: suma nivel2={s2:,} != grupo={mapa.get(g, 0):,} (diff={s2 - mapa.get(g, 0):+,})"
                    )
        for cod_p in ("1.3", "3.5", "5.1"):
            h3 = sub[(sub["nivel"] == 3) & (sub["codigo_item"].str.startswith(cod_p + "."))]
            if not h3.empty and cod_p in mapa:
                s3 = int(h3["monto_original"].sum())
                if s3 != mapa[cod_p]:
                    errores.append(
                        f"{tipo} ítem {cod_p}: suma nivel3={s3:,} != ítem={mapa[cod_p]:,} (diff={s3 - mapa[cod_p]:+,})"
                    )

    return (len(errores) == 0, errores)
