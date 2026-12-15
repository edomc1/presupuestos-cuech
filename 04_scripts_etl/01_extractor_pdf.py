"""
01_extractor_pdf.py
-------------------
Extrae tablas de Ingresos y Gastos (clasificador D.S. 180/1987) desde los
decretos presupuestarios en PDF de las Universidades del Estado (CUECH),
remueve timbres electrónicos de Contraloría ("TOMADO DE RAZÓN"), limpia
formatos chilenos de moneda, valida cuadratura aritmética exacta y exporta
CSVs normalizados a 02_datos_limpios/.

Uso CLI:
    python 04_scripts_etl/01_extractor_pdf.py
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import pdfplumber

from config import DIR_CRUDOS, DIR_LIMPIOS
from ds180_catalog import (
    COLUMNAS_PRESUPUESTO_CSV,
    auditar_presupuesto,
    consolidar_jerarquia,
    inferir_subitem_codigo,
    limpiar_monto_cl,
    nombre_canonico,
    sin_tildes,
)

# Silenciar avisos benignos de pdfminer sobre espacios de color
logging.getLogger("pdfminer").setLevel(logging.ERROR)

# Patrones de detección automática de universidad (útil para carga desde dashboard)
PATRONES_UNI: Dict[str, List[str]] = {
    "UTA": [r"universidad de tarapac", r"\buta\b"],
    "UNAP": [r"arturo prat", r"\bunap\b"],
    "UA": [r"universidad de antofagasta", r"\buantof"],
    "UDA": [r"universidad de atacama", r"\buda\b"],
    "ULS": [r"universidad de la serena", r"userena"],
    "UV": [r"universidad de valpara", r"\buv\.cl"],
    "UPLA": [r"playa ancha", r"\bupla\b"],
    "UCH": [r"universidad de chile\b", r"uchile"],
    "USACH": [r"universidad de santiago", r"usach"],
    "UMCE": [r"metropolitana de ciencias de la educaci", r"\bumce\b"],
    "UTEM": [r"tecnol[oó]gica metropolitana", r"\butem\b"],
    "UOH": [r"universidad de o.higgins", r"\buoh\b"],
    "UTALCA": [r"universidad de talca", r"utalca"],
    "UBB": [r"b[ií]o.?b[ií]o", r"\bubb\b"],
    "UFRO": [r"la frontera", r"\bufro\b"],
    "ULAGOS": [r"universidad de los lagos", r"ulagos"],
    "UAYSEN": [r"universidad de ays[eé]n", r"uaysen"],
    "UMAG": [r"universidad de magallanes", r"\bumag\b"],
}

# Expresión para capturar un monto al final de una línea (soporta espacios internos ej. '3 7.918.138', '$ 5 .375.000')
RE_MONTO_FINAL = re.compile(
    r"(?<!\d)(?<!\.)(?:\$\s*)?"
    r"(?P<val>"
    r"-?(?:\d\s)?\d{1,3}\s?(?:\.\d{3})+(?:\.-|-)?"   # ej. 72.435.405, 3 7.918.138, 5 .375.000, 132.897.901.703-
    r"|-?\d{1,3}(?:,\d{3})+"                        # ej. 1,553,000
    r"|-?\d+(?:\.0{1,2})?(?:\.-|-)?"                # ej. 0, 0.0, 358.-, 453036
    r"|-"                                           # guión = cero
    r")\s*$"
)

# Línea con código D.S. 180 al inicio: '1', '1.', '1.1', '1.1.', '1.3.1', '3,2'
RE_CODIGO_INICIO = re.compile(
    r"^(?P<cod>[1-8](?:[.,][1-8](?:[.,][1-5])?)?)\s*\.?\s+(?P<resto>.+)$"
)
# Caso pegado sin espacio: '1.INGRESOS DE OPERACIÓN' o '1.GASTOS EN PERSONAL'
RE_CODIGO_PEGADO = re.compile(
    r"^(?P<cod>[1-8](?:\.[1-8](?:\.[1-5])?)?)\.(?P<resto>[A-ZÁÉÍÓÚÑ].+)$"
)


@dataclass
class SpecDecretoTexto:
    sigla: str
    anio: int
    archivo: str
    unidad_original: str
    version_presupuesto: str
    fuente: str
    marcador_inicio: Optional[str] = None  # útil cuando un decreto trae narrativa + cuadro consolidado
    archivo_modificacion_deltas: Optional[str] = None
    fuente_modificacion: Optional[str] = None


# Decretos con texto limpio extraíble directamente con pdfplumber
DECRETOS_TEXTO: List[SpecDecretoTexto] = [
    SpecDecretoTexto(
        "ULS", 2025, "decreto_17_2024.pdf", "M$", "INICIAL",
        "Decreto N°17/2024 ULS (Presupuesto 2025)",
    ),
    SpecDecretoTexto(
        "ULS", 2026, "decreto_7_2025.pdf", "M$", "INICIAL",
        "Decreto N°007/2025 ULS (Presupuesto 2026)",
    ),
    SpecDecretoTexto(
        "UCH", 2025, "Presupuesto2025.pdf", "M$", "INICIAL",
        "Decreto Universitario Presupuesto 2025 UCH",
    ),
    SpecDecretoTexto(
        "UCH", 2026, "Presupuesto2026 (1).pdf", "M$", "INICIAL",
        "Decreto Universitario Presupuesto 2026 UCH",
    ),
    SpecDecretoTexto(
        "USACH", 2026,
        "Decreto N° 26 de 2025 _Aprueba presupuesto de ingresos y gastos del año 2026 de la Universidad de Santiago de Chile_.PDF",
        "M$", "INICIAL",
        "Decreto N°26/2025 USACH (Presupuesto 2026)",
    ),
    SpecDecretoTexto(
        "UBB", 2025, "DECRETO_22_2024.pdf", "M$", "INICIAL",
        "Decreto N°22/2024 UBB (Presupuesto 2025)",
    ),
    SpecDecretoTexto(
        "UTEM", 2025, "DTO.-7-2024-PRESUPUESTO-UTEM-2025.pdf", "M$", "MODIFICADO",
        "Decreto N°7/2024 + Modificación Decreto N°23/2025 UTEM (Vigente 2025)",
        archivo_modificacion_deltas="DECRETO-23-DE-2025-UNIVERSIDAD-TECNOLOGICA-METROPOLITANA.pdf",
        fuente_modificacion="Decreto N°23/2025 UTEM",
    ),
    SpecDecretoTexto(
        "UTEM", 2026, "DTO.-1-2026-UTEM-PRESUPUESTO-2026.pdf", "M$", "INICIAL",
        "Decreto N°1/2026 UTEM (Presupuesto 2026)",
    ),
    SpecDecretoTexto(
        "UMCE", 2025, "presupuesto_umce_2025.pdf", "M$", "INICIAL",
        "Resolución Afecta N°133/2024 UMCE (Presupuesto 2025)",
    ),
    SpecDecretoTexto(
        "UTALCA", 2025, "DU-24-2025.pdf", "M$", "REFORMULADO",
        "Decreto Universitario N°24/2025 UTALCA (Reformulación 2025)",
    ),
    SpecDecretoTexto(
        "UTALCA", 2026, "DU-22-2025.pdf", "M$", "INICIAL",
        "Decreto Universitario N°22/2025 UTALCA (Presupuesto 2026)",
    ),
    SpecDecretoTexto(
        "UFRO", 2025, "DECRETO N1-2026 UFRO_ Ajuste N2 PRESUPUESTO AO 2025.pdf", "$", "AJUSTE",
        "Decreto N°001/2026 UFRO (Ajuste N°2 Presupuesto 2025)",
        marcador_inicio="PRESUPUESTO AÑO 2025",
    ),
    SpecDecretoTexto(
        "UFRO", 2026, "DECRETO N2-2026 UFRO_Aprueba Presupuesto Universitario para 2026.pdf", "$", "INICIAL",
        "Decreto N°002/2026 UFRO (Presupuesto 2026)",
    ),
]


def _extraer_lineas_limpias_pagina(page: pdfplumber.page.Page) -> List[str]:
    """
    Extrae líneas ordenadas de arriba a abajo removiendo el timbre digital
    de Contraloría ('TOMADO DE RAZÓN') mediante filtrado por fuente/posición.
    """
    words = page.extract_words(extra_attrs=["fontname", "size"], keep_blank_chars=False)
    if not words:
        return []

    # Detectar caja del timbre de Contraloría (siempre Helvetica <= 7.5pt desde 'TOMADO')
    cajas_timbre: List[Tuple[float, float]] = []
    for w in words:
        fn = w.get("fontname") or ""
        sz = float(w.get("size") or 99)
        if w["text"] == "TOMADO" and "Helvetica" in fn and sz <= 7.6:
            cajas_timbre.append((float(w["x0"]) - 12.0, float(w["top"]) - 4.0))

    filtradas = []
    for w in words:
        fn = w.get("fontname") or ""
        sz = float(w.get("size") or 99)
        en_timbre = False
        if "Helvetica" in fn and sz <= 7.6:
            for sx, sy in cajas_timbre:
                if float(w["x0"]) >= sx and float(w["top"]) >= sy:
                    en_timbre = True
                    break
        if not en_timbre:
            filtradas.append(w)

    # Agrupar palabras por coordenada vertical (tolerancia 3.2 pt)
    filtradas.sort(key=lambda w: (round(float(w["top"]) / 3.2), float(w["x0"])))
    lineas_palabras: List[List[dict]] = []
    for w in filtradas:
        if not lineas_palabras or abs(float(w["top"]) - float(lineas_palabras[-1][0]["top"])) > 3.2:
            lineas_palabras.append([w])
        else:
            lineas_palabras[-1].append(w)

    lineas: List[str] = []
    for grupo in lineas_palabras:
        grupo.sort(key=lambda w: float(w["x0"]))
        texto = " ".join(w["text"] for w in grupo).strip()
        if texto:
            lineas.append(texto)
    return lineas


def extraer_lineas_pdf(ruta_pdf: Path) -> List[str]:
    """Extrae todas las líneas limpias (sin timbres CGR) de un PDF."""
    todas: List[str] = []
    with pdfplumber.open(ruta_pdf) as doc:
        for page in doc.pages:
            todas.extend(_extraer_lineas_limpias_pagina(page))
    return todas


def detectar_metadatos_pdf(ruta_pdf: Path) -> Tuple[Optional[str], Optional[int], str]:
    """Detecta automáticamente (sigla, anio, unidad_original) desde texto y nombre de archivo."""
    lineas = extraer_lineas_pdf(ruta_pdf)
    texto = "\n".join(lineas)
    t_low = (texto + " " + ruta_pdf.name).lower()

    sigla = None
    mejor = 0
    for s, pats in PATRONES_UNI.items():
        n = sum(len(re.findall(p, t_low)) for p in pats)
        if n > mejor:
            mejor = n
            sigla = s

    # Buscar año objetivo tras 'presupuesto ... 202X' o 'ejercicio 202X'
    m_anio = re.search(
        r"(?:presupuesto|ejercicio|para el a[ñn]o|a[ñn]o)\D{0,35}(202[4-9])",
        t_low,
    )
    anio = int(m_anio.group(1)) if m_anio else None

    # Detectar unidad: si hay números >= 1.000.000.000 (3 bloques de miles) -> '$'
    grandes = re.findall(r"\b\d{1,3}(?:\.\d{3}){3}\b", texto)
    unidad = "$" if len(grandes) >= 5 else "M$"
    return sigla, anio, unidad


def _separar_concepto_y_monto(texto: str) -> Tuple[str, Optional[int]]:
    """Separa el texto descriptivo y el monto numérico final de una línea."""
    s = texto.strip()
    # Si la línea es solo un código o no termina en monto/guión
    m = RE_MONTO_FINAL.search(s)
    if not m:
        return s, None
    val_str = m.group("val")
    # Evitar confundir referencias legales al final de línea como 'Ley N° 18.591' o 'Ley 18.768'
    previo = s[: m.start()].rstrip()
    prev_low = sin_tildes(previo)
    if re.search(
        r"(?:ley|d\.?f\.?l\.?|d\.?s\.?|art\.?|articulo|decreto)(?:\s*n[°ºo.]*)?\s*$",
        prev_low,
    ) or re.search(r"\bn[°º]\s*$", prev_low):
        return s, None
    # Si el monto coincide con '18.591' o '18.768' justo después de 'ley' sin signo '$'
    if val_str in {"18.591", "18.768", "21.094"} and "$" not in s[max(0, m.start() - 3): m.start() + 1]:
        return s, None
    # Evitar confundir el año '2025'/'2026' si no hay '$' antes y previo termina en 'año'
    if val_str in {"2024", "2025", "2026", "2027"} and re.search(r"ano\s*$", prev_low):
        return s, None
    monto = limpiar_monto_cl(val_str)
    if monto is None:
        return s, None
    return previo, monto


def _es_linea_ruido(linea: str) -> bool:
    t = sin_tildes(linea)
    if any(
        k in t
        for k in (
            "tomado de razon",
            "por orden de la contralora",
            "republica",
            "fecha:",
            "oficio:",
            "contralor",
            "pagina ",
            "decreto n",
            "codigo documento",
            "firma electronica",
            "url de verificacion",
            "pin de verificacion",
            "powered by tcpdf",
            "distribucion:",
            "anotese,",
            "tomese razon",
            "publiquese",
        )
    ):
        return True
    return False


def parsear_presupuesto_lineas(
    lineas: List[str],
    marcador_inicio: Optional[str] = None,
) -> Tuple[Dict[Tuple[str, str], Tuple[str, int]], Dict[str, Optional[int]]]:
    """
    Máquina de estados para extraer ítems D.S. 180 (INGRESO y GASTO) desde líneas limpias.
    Retorna:
      - items: {(tipo, codigo): (concepto, monto_original)}
      - totales_declarados: {'INGRESO': int|None, 'GASTO': int|None}
    """
    if marcador_inicio:
        mi = sin_tildes(marcador_inicio)
        for idx, l in enumerate(lineas):
            if mi in sin_tildes(l):
                lineas = lineas[idx:]
                break

    tipo_actual: Optional[str] = None
    ultimo_codigo: str = ""
    pendiente_codigo: Optional[Tuple[str, str]] = None  # (codigo, concepto) esperando monto en línea siguiente
    items: Dict[Tuple[str, str], Tuple[str, int]] = {}
    totales: Dict[str, Optional[int]] = {"INGRESO": None, "GASTO": None}

    for raw in lineas:
        linea = raw.strip()
        if not linea or _es_linea_ruido(linea):
            continue
        t = sin_tildes(linea)

        # Detectar cambio de sección INGRESOS / GASTOS
        if tipo_actual is None:
            if re.match(r"^(?:i\.?\s+)?ingresos\b", t) or t.startswith("total ingresos"):
                tipo_actual = "INGRESO"
                _, m_tot = _separar_concepto_y_monto(linea)
                if m_tot and m_tot > 1000:
                    totales["INGRESO"] = m_tot
                continue
            # Caso UBB 2025 donde el encabezado 'INGRESOS' aparece antes de '1. INGRESOS DE OPERACIÓN'
            if re.match(r"^1\.?\s+ingresos\s+de\s+operaci", t):
                tipo_actual = "INGRESO"
            else:
                continue
        else:
            # Detectar paso a GASTOS
            if tipo_actual == "INGRESO" and (
                re.match(r"^(?:ii\.?\s+)?(?:gastos|egresos)\b", t)
                or re.match(r"^a\s*[.)]?\s*de\s+operaci", t)
                or re.match(r"^total\s+(?:de\s+)?gastos\b", t)
                or re.match(r"^g\s+a\s+s\s+t\s+o\s+s", t)
            ):
                tipo_actual = "GASTO"
                pendiente_codigo = None
                ultimo_codigo = ""
                _, m_tot = _separar_concepto_y_monto(linea)
                if m_tot and m_tot > 1000 and not re.match(r"^a\s*[.)]?\s*de\s+operaci", t):
                    totales["GASTO"] = m_tot
                continue

        # Ignorar cabeceras de sección A/B/C/D o de columnas (limpia cualquier ítem pendiente)
        if re.match(r"^[a-d]\s*[.)]?\s*(de\s+operaci|de\s+inversi|de\s+amortizaci|otros)", t):
            pendiente_codigo = None
            continue
        if any(t.startswith(h) for h in ("codigo", "concepto", "denominacion")):
            pendiente_codigo = None
            continue

        # Ignorar números de página sueltos (1..9) cuando el ítem pendiente espera texto largo
        if re.fullmatch(r"[1-9]", linea) and pendiente_codigo is not None:
            continue

        # Si hay un ítem esperando monto en la siguiente línea (wrapping de texto, ej. ULS 2026 '5.3 Pagarés...')
        if pendiente_codigo is not None:
            cod_p, conc_p = pendiente_codigo
            if (
                not RE_CODIGO_INICIO.match(linea)
                and not RE_CODIGO_PEGADO.match(linea)
                and not linea.startswith("-")
                and not t.startswith(("total", "subtotal"))
            ):
                c2, m2 = _separar_concepto_y_monto(linea)
                if m2 is not None:
                    items[(tipo_actual, cod_p)] = ((conc_p + " " + c2).strip(), m2)
                    pendiente_codigo = None
                    continue
                elif len(linea) < 55:
                    pendiente_codigo = (cod_p, (conc_p + " " + linea).strip())
                    continue
            pendiente_codigo = None

        # Detectar líneas de TOTAL general
        if re.match(r"^total(?:es)?\b", t) or t.startswith("total igual"):
            _, m_tot = _separar_concepto_y_monto(linea)
            if m_tot and m_tot > 1000:
                if "igual" in t:
                    totales["GASTO"] = m_tot
                elif "ingreso" in t:
                    totales["INGRESO"] = m_tot
                elif "gasto" in t and "presupuesto de gastos" not in t:
                    totales["GASTO"] = m_tot
                elif totales[tipo_actual] is None:
                    totales[tipo_actual] = m_tot
            continue

        # Detectar líneas de SUBTOTAL de grupo (ej. ULS 2025 'Subtotal Gastos en Personal 37.975.182')
        if t.startswith("subtotal "):
            _, m_sub = _separar_concepto_y_monto(linea)
            if m_sub is not None and tipo_actual == "GASTO":
                if "personal" in t:
                    items[("GASTO", "1")] = (nombre_canonico("GASTO", "1"), m_sub)
                elif "bienes y servicios" in t:
                    items[("GASTO", "2")] = (nombre_canonico("GASTO", "2"), m_sub)
                elif "transferencia" in t:
                    items[("GASTO", "3")] = (nombre_canonico("GASTO", "3"), m_sub)
                elif "inversion real" in t:
                    items[("GASTO", "4")] = (nombre_canonico("GASTO", "4"), m_sub)
                elif "inversion financiera" in t:
                    items[("GASTO", "5")] = (nombre_canonico("GASTO", "5"), m_sub)
                elif "deuda" in t:
                    items[("GASTO", "6")] = (nombre_canonico("GASTO", "6"), m_sub)
            continue

        # Intentar extraer código al principio de línea
        m_cod = RE_CODIGO_INICIO.match(linea) or RE_CODIGO_PEGADO.match(linea)
        if m_cod:
            cod = m_cod.group("cod").replace(",", ".").rstrip(".")
            resto = m_cod.group("resto").strip()
            # Evitar falsos positivos legales tras finalizar la tabla (ej. '1. Comuníquese...', '2) Facultar...')
            if tipo_actual == "GASTO" and ultimo_codigo == "8" and cod in {"1", "2", "3", "4"}:
                break
            concepto, monto = _separar_concepto_y_monto(resto)
            ultimo_codigo = cod
            if monto is not None:
                # Si ya existía el mismo código con monto 0, sobreescribir; si ya tiene monto, solo conservar el primero
                if (tipo_actual, cod) not in items or items[(tipo_actual, cod)][1] == 0:
                    items[(tipo_actual, cod)] = (concepto, monto)
            else:
                pendiente_codigo = (cod, concepto)
            continue

        # Sub-ítems sin código numérico (guión o texto de 1.3.x, 3.5.x, 5.1.x)
        sub_cod = inferir_subitem_codigo(tipo_actual, linea.lstrip("-•–— "), ultimo_codigo)
        if sub_cod:
            concepto, monto = _separar_concepto_y_monto(linea.lstrip("-•–— "))
            ultimo_codigo = sub_cod
            if monto is not None:
                items[(tipo_actual, sub_cod)] = (concepto, monto)
            else:
                pendiente_codigo = (sub_cod, concepto)

    return items, totales


def _aplicar_modificacion_deltas_utem(
    items_base: Dict[Tuple[str, str], Tuple[str, int]],
    ruta_mod: Path,
) -> Dict[Tuple[str, str], Tuple[str, int]]:
    """
    Aplica un decreto de modificación en formato Mayor / Menor (dos columnas numéricas
    al final de cada línea, como Decreto N°23/2025 UTEM) sobre el presupuesto inicial.
    """
    lineas = extraer_lineas_pdf(ruta_mod)
    re_dos_montos = re.compile(
        r"^(?P<izq>.+?)\s+(?P<mayor>\d+(?:\.\d{3})*(?:\.0)?)\s+(?P<menor>\d+(?:\.\d{3})*(?:\.0)?)\s*$"
    )
    resultado = dict(items_base)
    tipo_actual: Optional[str] = None
    ultimo_codigo = ""

    for raw in lineas:
        linea = raw.strip()
        if not linea or _es_linea_ruido(linea):
            continue
        t = sin_tildes(linea)
        if tipo_actual is None:
            if "1.ingresos" in t or "1. ingresos" in t:
                tipo_actual = "INGRESO"
            else:
                continue
        elif tipo_actual == "INGRESO" and ("a.de operac" in t or "a. de operac" in t or t.startswith("gastos")):
            tipo_actual = "GASTO"
            ultimo_codigo = ""
            continue

        if t.startswith(("total", "mayores", "a.de", "b.de", "c.de", "d.otros")):
            continue

        m2 = re_dos_montos.match(linea)
        if not m2:
            continue
        izq = m2.group("izq").strip()
        mayor = limpiar_monto_cl(m2.group("mayor")) or 0
        menor = limpiar_monto_cl(m2.group("menor")) or 0
        delta = mayor - menor

        cod = None
        m_cod = RE_CODIGO_INICIO.match(izq) or RE_CODIGO_PEGADO.match(izq)
        if m_cod:
            cod = m_cod.group("cod").replace(",", ".").rstrip(".")
        else:
            cod = inferir_subitem_codigo(tipo_actual, izq.lstrip("-•–— "), ultimo_codigo)

        if cod:
            ultimo_codigo = cod
            conc_prev, val_prev = resultado.get((tipo_actual, cod), (nombre_canonico(tipo_actual, cod), 0))
            resultado[(tipo_actual, cod)] = (conc_prev, val_prev + delta)

    return resultado


def extraer_pdf_decreto(
    ruta_pdf: Path,
    sigla: Optional[str] = None,
    anio: Optional[int] = None,
    unidad_original: Optional[str] = None,
    version_presupuesto: str = "INICIAL",
    fuente: Optional[str] = None,
    marcador_inicio: Optional[str] = None,
    ruta_modificacion_deltas: Optional[Path] = None,
) -> Tuple[pd.DataFrame, Dict[str, Optional[int]], bool, List[str]]:
    """
    Extrae y valida un decreto presupuestario PDF en formato D.S. 180/1987.
    Puede ser llamado desde CLI o desde el dashboard de Streamlit.
    """
    det_sigla, det_anio, det_unidad = detectar_metadatos_pdf(ruta_pdf)
    sigla = sigla or det_sigla
    anio = anio or det_anio
    unidad_original = unidad_original or det_unidad
    fuente = fuente or ruta_pdf.stem

    if not sigla or not anio:
        raise ValueError(
            f"No se pudo detectar universidad/año en '{ruta_pdf.name}' "
            f"(detectado sigla={sigla}, anio={anio}). Indíquelos manualmente."
        )

    lineas = extraer_lineas_pdf(ruta_pdf)
    items, totales = parsear_presupuesto_lineas(lineas, marcador_inicio=marcador_inicio)

    if not items:
        raise ValueError(
            f"No se encontraron tablas D.S. 180 con texto legible en '{ruta_pdf.name}'. "
            "Es posible que el PDF sea una imagen escaneada."
        )

    if ruta_modificacion_deltas is not None:
        items = _aplicar_modificacion_deltas_utem(items, ruta_modificacion_deltas)
        # Al aplicar modificación, los totales iniciales ya no aplican directamente
        totales = {"INGRESO": None, "GASTO": None}

    df = consolidar_jerarquia(
        items=items,
        sigla=sigla,
        anio=anio,
        unidad_original=unidad_original,
        version_presupuesto=version_presupuesto,
        fuente=fuente,
        archivo_origen=ruta_pdf.name,
    )

    ok, errores = auditar_presupuesto(
        df,
        total_ing_esperado=totales.get("INGRESO"),
        total_gas_esperado=totales.get("GASTO"),
    )
    return df, totales, ok, errores


def ejecutar_extraccion_lote() -> pd.DataFrame:
    """Ejecuta la extracción sobre todos los decretos con texto limpio y valida totales."""
    DIR_LIMPIOS.mkdir(parents=True, exist_ok=True)
    marcos: List[pd.DataFrame] = []
    fallos: List[str] = []

    print("=" * 84)
    print("  01_extractor_pdf.py — Extracción de decretos D.S. 180/1987 (PDFs con texto)")
    print("=" * 84)

    for spec in DECRETOS_TEXTO:
        ruta = DIR_CRUDOS / spec.archivo
        ruta_mod = DIR_CRUDOS / spec.archivo_modificacion_deltas if spec.archivo_modificacion_deltas else None
        df, totales, ok, errores = extraer_pdf_decreto(
            ruta_pdf=ruta,
            sigla=spec.sigla,
            anio=spec.anio,
            unidad_original=spec.unidad_original,
            version_presupuesto=spec.version_presupuesto,
            fuente=spec.fuente,
            marcador_inicio=spec.marcador_inicio,
            ruta_modificacion_deltas=ruta_mod,
        )
        n1 = df[df["nivel"] == 1]
        ing_m = n1[n1["tipo"] == "INGRESO"]["monto_miles_pesos"].sum()
        gas_m = n1[n1["tipo"] == "GASTO"]["monto_miles_pesos"].sum()
        estado = "OK" if ok else "ALERTA"
        print(
            f"[{estado:6s}] {spec.sigla:6s} {spec.anio} ({spec.version_presupuesto:11s}, {spec.unidad_original:2s}) "
            f"| Ing={ing_m:14,.3f} M$ | Gas={gas_m:14,.3f} M$ | filas={len(df):2d}"
        )
        for e in errores:
            print(f"         -> {e}")
            # Caso conocido: UTALCA 2025 trae error de imprenta en línea 'TOTAL INGRESOS 155.455.536'
            if not (spec.sigla == "UTALCA" and spec.anio == 2025 and "155,455,536" in e):
                fallos.append(f"{spec.sigla} {spec.anio}: {e}")

        # Guardar CSV individual por universidad/año
        out_ind = DIR_LIMPIOS / f"presupuesto_{spec.sigla}_{spec.anio}.csv"
        df.to_csv(out_ind, index=False, encoding="utf-8-sig")
        marcos.append(df)

    # Validación explícita de totales ULS requeridos en Fase 2
    df_all = pd.concat(marcos, ignore_index=True)
    for anio_val, esperado in [(2025, 72_435_405.0), (2026, 80_285_001.0)]:
        for tipo in ("INGRESO", "GASTO"):
            suma = df_all[
                (df_all["sigla"] == "ULS")
                & (df_all["anio"] == anio_val)
                & (df_all["tipo"] == tipo)
                & (df_all["nivel"] == 1)
            ]["monto_miles_pesos"].sum()
            assert abs(suma - esperado) < 1e-6, f"ULS {anio_val} {tipo}: {suma} != {esperado}"
    print("-" * 84)
    print("[VALIDACIÓN ULS EXACTA] 2025 = 72.435.405 M$ | 2026 = 80.285.001 M$ (Ingresos y Gastos OK)")

    out_consolidado = DIR_LIMPIOS / "presupuestos_pdf_texto.csv"
    df_all.to_csv(out_consolidado, index=False, encoding="utf-8-sig")
    print(f"[EXPORTADO] {out_consolidado} ({len(df_all)} registros)")

    if fallos:
        print(f"[ATENCIÓN] {len(fallos)} alertas detectadas para revisión.")
    return df_all


if __name__ == "__main__":
    ejecutar_extraccion_lote()
