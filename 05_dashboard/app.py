"""
05_dashboard/app.py
-------------------
Gestor y Dashboard Analítico de Presupuestos de las 18 Universidades
del Estado de Chile (CUECH) — Años 2025 y 2026 + Proyección 2027
contrastada con Proyecto de Ley de Presupuestos 2027 (Partida 09 Cap. 90).

Ejecución portable:
    streamlit run 05_dashboard/app.py
"""
from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# -------------------------------------------------------------------------
# Rutas portables e importación de módulos ETL
# -------------------------------------------------------------------------
RAIZ = Path(__file__).resolve().parent.parent
DIR_ETL = RAIZ / "04_scripts_etl"
if str(DIR_ETL) not in sys.path:
    sys.path.insert(0, str(DIR_ETL))

from config import RUTA_BD, conectar  # noqa: E402
from ds180_catalog import COLUMNAS_PRESUPUESTO_CSV  # noqa: E402

extractor_pdf = importlib.import_module("01_extractor_pdf")
ingesta_tab = importlib.import_module("02_ingesta_csv_excel")
cargador_bd = importlib.import_module("03_cargar_bd")

# -------------------------------------------------------------------------
# Configuración de página y estilos institucionales
# -------------------------------------------------------------------------
st.set_page_config(
    page_title="Presupuestos CUECH | 2025–2026 & Proyección 2027",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    .cuech-header {
        background: linear-gradient(135deg, #0B2545 0%, #134074 60%, #1D6FA5 100%);
        color: #FFFFFF;
        padding: 1.25rem 1.6rem;
        border-radius: 12px;
        margin-bottom: 1.1rem;
        box-shadow: 0 4px 14px rgba(11, 37, 69, 0.14);
    }
    .cuech-header h1 { margin: 0; font-size: 1.55rem; font-weight: 700; color: #FFFFFF; }
    .cuech-header p  { margin: 0.3rem 0 0 0; font-size: 0.92rem; color: #DCE8F7; }
    div[data-testid="stMetric"] {
        background: var(--secondary-background-color);
        border: 1px solid rgba(128, 150, 180, 0.30);
        border-left: 4px solid #1D6FA5;
        border-radius: 10px;
        padding: 0.9rem 1rem;
        box-shadow: 0 2px 6px rgba(15, 42, 74, 0.08);
    }
    div[data-testid="stMetricLabel"],
    div[data-testid="stMetricLabel"] p,
    div[data-testid="stMetricLabel"] div {
        font-size: 0.84rem !important;
        font-weight: 600 !important;
        color: var(--text-color) !important;
        opacity: 0.88;
        white-space: normal !important;
        overflow: visible !important;
        text-overflow: unset !important;
    }
    div[data-testid="stMetricValue"],
    div[data-testid="stMetricValue"] div {
        font-size: 1.24rem !important;
        font-weight: 700 !important;
        color: var(--text-color) !important;
        white-space: nowrap;
    }
    div[data-testid="stMetricDelta"] { font-size: 0.78rem; }
    .stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 2px solid rgba(128, 150, 180, 0.30); }
    .stTabs [data-baseweb="tab"] {
        padding: 0.55rem 1.05rem;
        border-radius: 8px 8px 0 0;
        font-weight: 600;
        color: var(--text-color) !important;
        opacity: 0.78;
    }
    .stTabs [aria-selected="true"] {
        background-color: rgba(29, 111, 165, 0.20) !important;
        color: var(--text-color) !important;
        opacity: 1 !important;
        border-bottom: 3px solid #1D6FA5 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Paleta sobria para categorías D.S. 180/1987
COLORES_GASTO: Dict[str, str] = {
    "Gastos en Personal": "#0F4C81",
    "Compra de Bienes y Servicios": "#2A9D8F",
    "Transferencias": "#E9C46A",
    "Inversión Real": "#E76F51",
    "Inversión Financiera": "#8AB17D",
    "Servicio de la Deuda": "#6D597A",
    "Compromisos Pendientes": "#B56576",
    "Saldo Final de Caja": "#94A3B8",
}

COLORES_INGRESO: Dict[str, str] = {
    "Ingresos de Operación": "#0F4C81",
    "Transferencias": "#2A9D8F",
    "Saldo Inicial de Caja": "#94A3B8",
    "Financiamiento Fiscal": "#1D6FA5",
    "Otros Ingresos - Leyes Especiales": "#E9C46A",
    "Endeudamiento": "#E76F51",
    "Recuperación de Otros Préstamos": "#6D597A",
    "Venta de Activos": "#8AB17D",
}

MACROZONAS: Dict[str, List[str]] = {
    "Norte (UTA, UNAP, UA, UDA, ULS)": ["UTA", "UNAP", "UA", "UDA", "ULS"],
    "Centro y RM (UV, UPLA, UCH, USACH, UMCE, UTEM, UOH)": ["UV", "UPLA", "UCH", "USACH", "UMCE", "UTEM", "UOH"],
    "Centro-Sur y Sur (UTALCA, UBB, UFRO, ULAGOS)": ["UTALCA", "UBB", "UFRO", "ULAGOS"],
    "Austral (UAYSEN, UMAG)": ["UAYSEN", "UMAG"],
}


# -------------------------------------------------------------------------
# Utilidades de formato chileno
# -------------------------------------------------------------------------
def fmt_miles(valor: float, decimales: int = 0) -> str:
    """Formatea un monto en miles de pesos con puntos de miles (estilo chileno)."""
    if valor is None or pd.isna(valor):
        return "—"
    s = f"{valor:,.{decimales}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_mm(valor_miles: float) -> str:
    """Convierte miles de pesos (M$) a formato compacto en MM$ (millones) o B$ (billones)."""
    if valor_miles is None or pd.isna(valor_miles):
        return "—"
    abs_v = abs(valor_miles)
    if abs_v >= 1_000_000_000:
        return f"${fmt_miles(valor_miles / 1_000_000_000, 2)} Bill."
    if abs_v >= 1_000_000:
        return f"${fmt_miles(valor_miles / 1_000, 0)} MM$"
    return f"${fmt_miles(valor_miles, 0)} M$"


def fmt_pct(valor: float, con_signo: bool = True) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    signo = "+" if con_signo and valor > 0 else ""
    return f"{signo}{valor:.2f}%".replace(".", ",")


def df_a_csv_excel(df: pd.DataFrame) -> bytes:
    """Exporta CSV UTF-8 con BOM y ';' para abrir directo en Excel en español."""
    return df.to_csv(index=False, sep=";").encode("utf-8-sig")


# -------------------------------------------------------------------------
# Carga cacheada desde SQLite
# -------------------------------------------------------------------------
@st.cache_data(ttl=600)
def cargar_datos_bd() -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Lee todas las tablas y vistas analíticas desde presupuestos_cuech.db."""
    cargador_bd.asegurar_esquema()
    with conectar() as con:
        df_unis = pd.read_sql_query("SELECT * FROM universidades ORDER BY id", con)
        df_comp = pd.read_sql_query("SELECT * FROM v_comparativo_2025_2026 ORDER BY gastos_2026 DESC", con)
        df_gas = pd.read_sql_query("SELECT * FROM v_gasto_subtitulo", con)
        df_ing = pd.read_sql_query("SELECT * FROM v_ingreso_subtitulo", con)
        df_det = pd.read_sql_query(
            """
            SELECT p.id, u.sigla, u.nombre AS universidad, u.region,
                   p.anio, p.tipo, p.codigo_item, p.nivel, p.concepto,
                   p.monto_miles_pesos, p.monto_original, p.unidad_original,
                   p.version_presupuesto, p.fuente
            FROM presupuesto p
            JOIN universidades u ON u.id = p.id_uni
            ORDER BY u.sigla, p.anio, p.tipo, p.codigo_item
            """,
            con,
        )
        df_ley = pd.read_sql_query(
            "SELECT * FROM ley_presupuesto_2027 ORDER BY programa, tipo, codigo_completo",
            con,
        )
        df_arch = pd.read_sql_query(
            """
            SELECT id, nombre_archivo, tipo, categoria, fecha_carga,
                   registros_insertados, observaciones,
                   substr(hash_sha256, 1, 12) AS sha256_corto
            FROM archivos_fuente
            ORDER BY fecha_carga DESC, id DESC
            """,
            con,
        )
    return df_unis, df_comp, df_gas, df_ing, df_det, df_ley, df_arch


# Cargar datos
df_unis, df_comp, df_gas, df_ing, df_det, df_ley, df_arch = cargar_datos_bd()

# Enriquecer df_comp con métricas operacionales netas (sin Saldo Final de Caja) y Financiamiento Fiscal
if not df_det.empty:
    extra = (
        df_det[df_det["nivel"] == 1]
        .pivot_table(
            index="sigla",
            columns=["anio", "tipo", "codigo_item"],
            values="monto_miles_pesos",
            aggfunc="sum",
            fill_value=0.0,
        )
    )

    def _get_col(anio: int, tipo: str, cod: str) -> pd.Series:
        key = (anio, tipo, cod)
        if key in extra.columns:
            return df_comp["sigla"].map(extra[key]).fillna(0.0)
        return pd.Series(0.0, index=df_comp.index)

    df_comp["caja_final_2025"] = _get_col(2025, "GASTO", "8")
    df_comp["caja_final_2026"] = _get_col(2026, "GASTO", "8")
    df_comp["caja_inicial_2025"] = _get_col(2025, "INGRESO", "8")
    df_comp["caja_inicial_2026"] = _get_col(2026, "INGRESO", "8")
    df_comp["gasto_neto_2025"] = df_comp["gastos_2025"] - df_comp["caja_final_2025"]
    df_comp["gasto_neto_2026"] = df_comp["gastos_2026"] - df_comp["caja_final_2026"]
    df_comp["var_pct_neto"] = np.where(
        df_comp["gasto_neto_2025"] > 0,
        ((df_comp["gasto_neto_2026"] - df_comp["gasto_neto_2025"]) / df_comp["gasto_neto_2025"]) * 100.0,
        np.nan,
    )
    df_comp["fin_fiscal_2025"] = _get_col(2025, "INGRESO", "5")
    df_comp["fin_fiscal_2026"] = _get_col(2026, "INGRESO", "5")
    df_comp["ing_oper_2025"] = _get_col(2025, "INGRESO", "1")
    df_comp["ing_oper_2026"] = _get_col(2026, "INGRESO", "1")
    df_comp["transf_ing_2025"] = _get_col(2025, "INGRESO", "3")
    df_comp["transf_ing_2026"] = _get_col(2026, "INGRESO", "3")
    df_comp["leyes_esp_2025"] = _get_col(2025, "INGRESO", "7")
    df_comp["leyes_esp_2026"] = _get_col(2026, "INGRESO", "7")
    df_comp["pct_personal_2026"] = np.where(
        df_comp["gastos_2026"] > 0, df_comp["personal_2026"] / df_comp["gastos_2026"] * 100.0, 0.0
    )
    df_comp["pct_inv_real_2026"] = np.where(
        df_comp["gastos_2026"] > 0, df_comp["inv_real_2026"] / df_comp["gastos_2026"] * 100.0, 0.0
    )
    df_comp["pct_caja_2026"] = np.where(
        df_comp["gastos_2026"] > 0, df_comp["caja_final_2026"] / df_comp["gastos_2026"] * 100.0, 0.0
    )

# -------------------------------------------------------------------------
# Encabezado principal
# -------------------------------------------------------------------------
st.markdown(
    """
    <div class="cuech-header">
        <h1>🏛️ Observatorio Presupuestario CUECH — 18 Universidades del Estado de Chile</h1>
        <p>Gestión, análisis comparativo 2025–2026 (Clasificador D.S. 180/1987) y proyección 2027 contrastada con la Ley de Presupuestos (Partida 09 · Cap. 90)</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# -------------------------------------------------------------------------
# Barra lateral: filtros globales y estado de la BD
# -------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🎛️ Filtros de análisis")

    todas_siglas = df_comp["sigla"].tolist()
    preset = st.radio(
        "Selección rápida",
        [
            "Todas las estatales (18)",
            "Sin U. de Chile (17)",
            "Por Macrozona",
            "Personalizada",
        ],
        index=0,
    )

    if preset == "Todas las estatales (18)":
        siglas_sel = todas_siglas
    elif preset == "Sin U. de Chile (17)":
        siglas_sel = [s for s in todas_siglas if s != "UCH"]
    elif preset == "Por Macrozona":
        mz = st.selectbox("Macrozona", list(MACROZONAS.keys()))
        siglas_sel = [s for s in MACROZONAS[mz] if s in todas_siglas]
    else:
        siglas_sel = st.multiselect(
            "Universidades",
            options=todas_siglas,
            default=todas_siglas,
            format_func=lambda s: f"{s} — {df_unis.loc[df_unis['sigla']==s, 'nombre'].iloc[0]}",
        )

    st.divider()
    excluir_caja_global = st.toggle(
        "Analizar gasto neto (sin Saldo Final de Caja)",
        value=False,
        help="Útil para aislar la operación e inversión real de las fluctuaciones por saldos de caja arrastrados entre años.",
    )

    st.divider()
    st.markdown("### 🗄️ Estado de la base de datos")
    st.caption(
        f"**Archivo:** `{RUTA_BD.name}`  \n"
        f"**Universidades:** {df_comp['sigla'].nunique()} / 18  \n"
        f"**Ítems presupuestarios:** {fmt_miles(len(df_det))}  \n"
        f"**Partida 09 (Ley 2027):** {len(df_ley)} partidas  \n"
        f"**Archivos trazados:** {len(df_arch)}"
    )
    if st.button("🔄 Recargar datos desde SQLite", width="stretch"):
        st.cache_data.clear()
        st.rerun()

if not siglas_sel:
    st.warning("Seleccione al menos una universidad en la barra lateral para visualizar el análisis.")
    st.stop()

comp_f = df_comp[df_comp["sigla"].isin(siglas_sel)].copy()
gas_f = df_gas[df_gas["sigla"].isin(siglas_sel)].copy()
ing_f = df_ing[df_ing["sigla"].isin(siglas_sel)].copy()

# -------------------------------------------------------------------------
# Pestañas principales
# -------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "📊 Análisis 2025 vs. 2026",
        "⚖️ Comparativa Universidades",
        "🔮 Proyección 2027 & Partida 09",
        "🔎 Explorador y Descargas",
        "📥 Gestor de Carga y Trazabilidad",
    ]
)

# =========================================================================
# TAB 1: ANÁLISIS 2025 VS 2026
# =========================================================================
with tab1:
    col_tot_25 = "gasto_neto_2025" if excluir_caja_global else "gastos_2025"
    col_tot_26 = "gasto_neto_2026" if excluir_caja_global else "gastos_2026"
    col_var_pct = "var_pct_neto" if excluir_caja_global else "var_pct_gastos"
    etiqueta_ppto = "Presupuesto Neto 2026" if excluir_caja_global else "Presupuesto Total 2026"

    tot_25 = comp_f[col_tot_25].sum()
    tot_26 = comp_f[col_tot_26].sum()
    var_tot = ((tot_26 - tot_25) / tot_25 * 100.0) if tot_25 > 0 else 0.0

    pers_25 = comp_f["personal_2025"].sum()
    pers_26 = comp_f["personal_2026"].sum()
    var_pers = ((pers_26 - pers_25) / pers_25 * 100.0) if pers_25 > 0 else 0.0
    part_pers = (pers_26 / tot_26 * 100.0) if tot_26 > 0 else 0.0

    inv_25 = comp_f["inv_real_2025"].sum()
    inv_26 = comp_f["inv_real_2026"].sum()
    var_inv = ((inv_26 - inv_25) / inv_25 * 100.0) if inv_25 > 0 else 0.0
    part_inv = (inv_26 / tot_26 * 100.0) if tot_26 > 0 else 0.0

    bys_25 = comp_f["bienes_serv_2025"].sum()
    bys_26 = comp_f["bienes_serv_2026"].sum()
    var_bys = ((bys_26 - bys_25) / bys_25 * 100.0) if bys_25 > 0 else 0.0
    part_bys = (bys_26 / tot_26 * 100.0) if tot_26 > 0 else 0.0

    # KPIs principales (montos completos en M$ y variación absoluta + porcentual)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        f"{etiqueta_ppto} ({len(comp_f)} Ues)",
        f"{fmt_miles(tot_26)} M$",
        f"{fmt_pct(var_tot)} ({fmt_miles(tot_26 - tot_25)} M$)",
    )
    k2.metric(
        f"Gasto en Personal 2026 ({fmt_pct(part_pers, False)})",
        f"{fmt_miles(pers_26)} M$",
        f"{fmt_pct(var_pers)} ({fmt_miles(pers_26 - pers_25)} M$)",
    )
    k3.metric(
        f"Inversión Real 2026 ({fmt_pct(part_inv, False)})",
        f"{fmt_miles(inv_26)} M$",
        f"{fmt_pct(var_inv)} ({fmt_miles(inv_26 - inv_25)} M$)",
    )
    k4.metric(
        f"Bienes y Servicios 2026 ({fmt_pct(part_bys, False)})",
        f"{fmt_miles(bys_26)} M$",
        f"{fmt_pct(var_bys)} ({fmt_miles(bys_26 - bys_25)} M$)",
    )

    modo_txt = "Vista Gasto Neto (excluye Saldo Final de Caja)" if excluir_caja_global else "Vista Presupuesto Total (incluye Saldo Final de Caja)"
    st.caption(
        f"**{modo_txt} ({len(comp_f)} Ues):** "
        f"2025 = `{fmt_miles(tot_25)} M$` · 2026 = `{fmt_miles(tot_26)} M$` "
        f"(cifras en miles de pesos). "
        "Nota: los decretos 2025 de UTA, UNAP, UV, UPLA, UTEM, UOH, UTALCA y UFRO corresponden a su versión vigente/modificada más reciente."
    )

    # Fila 1 de gráficos: Variación % por universidad + Comparativo 2025 vs 2026
    c_izq, c_der = st.columns([1.05, 1.2])

    with c_izq:
        st.subheader("Variación porcentual 2025 → 2026 por universidad")
        df_var = comp_f.sort_values(col_var_pct, ascending=True).copy()
        df_var["color"] = np.where(df_var[col_var_pct] >= 0, "Aumento", "Disminución")
        df_var["diff_m"] = df_var[col_tot_26] - df_var[col_tot_25]

        fig_var = px.bar(
            df_var,
            x=col_var_pct,
            y="sigla",
            orientation="h",
            color="color",
            color_discrete_map={"Aumento": "#1E8449", "Disminución": "#C0392B"},
            text=df_var[col_var_pct].map(lambda v: fmt_pct(v)),
            custom_data=["nombre", col_tot_25, col_tot_26, "diff_m", "version_2025", "version_2026"],
        )
        fig_var.update_traces(
            textposition="outside",
            textfont=dict(size=11),
            cliponaxis=False,
            hovertemplate=(
                "<b>%{y} — %{customdata[0]}</b><br>"
                "2025 (%{customdata[4]}): %{customdata[1]:,.0f} M$<br>"
                "2026 (%{customdata[5]}): %{customdata[2]:,.0f} M$<br>"
                "Variación: %{x:+.2f}% (%{customdata[3]:+,.0f} M$)<extra></extra>"
            ),
        )
        fig_var.add_vline(x=0, line_width=1.2, line_color="#94A3B8")
        min_v = float(df_var[col_var_pct].min()) if not df_var.empty else -10.0
        max_v = float(df_var[col_var_pct].max()) if not df_var.empty else 10.0
        fig_var.update_layout(
            height=540,
            separators=",.",
            margin=dict(l=15, r=65, t=15, b=25),
            xaxis_title="Variación % (2025 → 2026)",
            yaxis_title="",
            showlegend=False,
            xaxis=dict(
                zeroline=False,
                tickangle=0,
                ticksuffix="%",
                range=[min(min_v * 1.42 - 5, -10), max(max_v * 1.35 + 5, 10)],
            ),
        )
        st.plotly_chart(fig_var, config={"displayModeBar": False})

    with c_der:
        st.subheader("Comparativo 2025 vs. 2026 por componente (montos completos en M$)")
        sel_c1, sel_c2 = st.columns([2.2, 1.0])
        with sel_c1:
            metrica_cmp = st.selectbox(
                "Componente a comparar",
                options=[
                    ("Presupuesto Total", "gastos_2025", "gastos_2026"),
                    ("Gasto Neto (sin Saldo Caja)", "gasto_neto_2025", "gasto_neto_2026"),
                    ("Gastos en Personal (Cód. 1)", "personal_2025", "personal_2026"),
                    ("Compra de Bienes y Servicios (Cód. 2)", "bienes_serv_2025", "bienes_serv_2026"),
                    ("Inversión Real (Cód. 4)", "inv_real_2025", "inv_real_2026"),
                    ("Ingresos de Operación / Aranceles (Ing. 1)", "ing_oper_2025", "ing_oper_2026"),
                    ("Transferencias Recibidas (Ing. 3)", "transf_ing_2025", "transf_ing_2026"),
                    ("Financiamiento Fiscal / AFD (Ing. 5)", "fin_fiscal_2025", "fin_fiscal_2026"),
                ],
                format_func=lambda x: x[0],
            )
        with sel_c2:
            mostrar_etq_cmp = st.checkbox("Etiquetas en barras", value=True)

        _, c25, c26 = metrica_cmp
        df_m = comp_f.sort_values(c26, ascending=False)[["sigla", "nombre", c25, c26]].copy()
        df_m_long = df_m.melt(
            id_vars=["sigla", "nombre"],
            value_vars=[c25, c26],
            var_name="anio",
            value_name="monto_m",
        )
        df_m_long["anio"] = df_m_long["anio"].map({c25: "2025", c26: "2026"})
        df_m_long["etq"] = df_m_long["monto_m"].map(lambda v: fmt_miles(v))

        fig_cmp = px.bar(
            df_m_long,
            x="sigla",
            y="monto_m",
            color="anio",
            barmode="group",
            text="etq" if mostrar_etq_cmp else None,
            color_discrete_map={"2025": "#94B3D1", "2026": "#0F4C81"},
            custom_data=["nombre"],
        )
        if mostrar_etq_cmp:
            fig_cmp.update_traces(
                textposition="outside",
                textangle=-90 if len(comp_f) > 7 else 0,
                textfont_size=10,
                cliponaxis=False,
            )
        fig_cmp.update_traces(
            hovertemplate="<b>%{x} — %{customdata[0]}</b><br>Año %{fullData.name}: %{y:,.0f} M$<extra></extra>"
        )
        max_y = float(df_m_long["monto_m"].max()) if not df_m_long.empty else 1.0
        fig_cmp.update_layout(
            height=495,
            separators=",.",
            margin=dict(l=10, r=10, t=25, b=45),
            xaxis_title="",
            xaxis=dict(type="category", tickmode="linear", tickangle=-45),
            yaxis_title="Miles de pesos (M$)",
            yaxis=dict(tickformat=",.0f", range=[0, max_y * (1.28 if mostrar_etq_cmp else 1.1)]),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, title=""),
        )
        st.plotly_chart(fig_cmp, config={"displayModeBar": False})

    # Tabla resumen completa de montos 2025 vs 2026 por universidad (visible directamente)
    st.markdown(f"#### Tabla completa de montos 2025 vs. 2026 ({len(comp_f)} universidades · cifras exactas en M$)")
    tbl_t1 = comp_f[
        [
            "sigla", "nombre", "version_2025", col_tot_25, "version_2026", col_tot_26,
            col_var_pct, "personal_2025", "personal_2026", "inv_real_2025", "inv_real_2026",
            "bienes_serv_2026", "caja_final_2026",
        ]
    ].copy()
    tbl_t1["var_abs"] = tbl_t1[col_tot_26] - tbl_t1[col_tot_25]
    tbl_t1 = tbl_t1[
        [
            "sigla", "nombre", "version_2025", col_tot_25, "version_2026", col_tot_26,
            "var_abs", col_var_pct, "personal_2025", "personal_2026", "inv_real_2025",
            "inv_real_2026", "bienes_serv_2026", "caja_final_2026",
        ]
    ]
    tbl_t1.columns = [
        "Sigla", "Universidad", "Ver. 25", "2025 (M$)", "Ver. 26", "2026 (M$)",
        "Diferencia (M$)", "Var. %", "Personal 25 (M$)", "Personal 26 (M$)",
        "Inv. Real 25 (M$)", "Inv. Real 26 (M$)", "Bienes y Serv. 26 (M$)", "Saldo Caja 26 (M$)",
    ]
    # Agregar fila TOTAL consolidada
    fila_tot = pd.DataFrame(
        [
            {
                "Sigla": "TOTAL",
                "Universidad": f"Consolidado selección ({len(comp_f)} universidades)",
                "Ver. 25": "—",
                "2025 (M$)": tbl_t1["2025 (M$)"].sum(),
                "Ver. 26": "—",
                "2026 (M$)": tbl_t1["2026 (M$)"].sum(),
                "Diferencia (M$)": tbl_t1["Diferencia (M$)"].sum(),
                "Var. %": ((tbl_t1["2026 (M$)"].sum() - tbl_t1["2025 (M$)"].sum()) / tbl_t1["2025 (M$)"].sum() * 100.0)
                if tbl_t1["2025 (M$)"].sum() > 0 else 0.0,
                "Personal 25 (M$)": tbl_t1["Personal 25 (M$)"].sum(),
                "Personal 26 (M$)": tbl_t1["Personal 26 (M$)"].sum(),
                "Inv. Real 25 (M$)": tbl_t1["Inv. Real 25 (M$)"].sum(),
                "Inv. Real 26 (M$)": tbl_t1["Inv. Real 26 (M$)"].sum(),
                "Bienes y Serv. 26 (M$)": tbl_t1["Bienes y Serv. 26 (M$)"].sum(),
                "Saldo Caja 26 (M$)": tbl_t1["Saldo Caja 26 (M$)"].sum(),
            }
        ]
    )
    tbl_t1_full = pd.concat([tbl_t1, fila_tot], ignore_index=True)
    cols_num_t1 = [
        "2025 (M$)", "2026 (M$)", "Diferencia (M$)", "Personal 25 (M$)", "Personal 26 (M$)",
        "Inv. Real 25 (M$)", "Inv. Real 26 (M$)", "Bienes y Serv. 26 (M$)", "Saldo Caja 26 (M$)",
    ]
    fmt_dict_t1 = {c: (lambda v: fmt_miles(v)) for c in cols_num_t1}
    fmt_dict_t1["Var. %"] = lambda v: fmt_pct(v)
    st.dataframe(
        tbl_t1_full.style.format(fmt_dict_t1),
        hide_index=True,
        height=min(710, 44 + len(tbl_t1_full) * 35),
    )

    st.divider()

    # Fila 2: Composición del Gasto y del Ingreso (D.S. 180/1987)
    st.subheader("Composición estructural del Gasto y del Ingreso (Clasificador D.S. 180/1987)")
    ctrl1, ctrl2 = st.columns([1, 2])
    with ctrl1:
        anio_comp = st.radio("Año de composición", [2026, 2025], horizontal=True)
    with ctrl2:
        lado_comp = st.radio("Vista estructural", ["Gastos (D.S. 180)", "Ingresos (D.S. 180)"], horizontal=True)

    df_est = (gas_f if lado_comp.startswith("Gastos") else ing_f).copy()
    df_est_anio = df_est[df_est["anio"] == anio_comp].copy()
    paleta = COLORES_GASTO if lado_comp.startswith("Gastos") else COLORES_INGRESO

    g_izq, g_der = st.columns([1.45, 0.95])
    with g_izq:
        # Barras apiladas al 100% por universidad
        tot_u = df_est_anio.groupby("sigla")["monto_miles_pesos"].transform("sum")
        df_est_anio["pct"] = np.where(tot_u > 0, df_est_anio["monto_miles_pesos"] / tot_u * 100.0, 0.0)
        orden_u = comp_f.sort_values("gastos_2026", ascending=False)["sigla"].tolist()

        fig_stack = px.bar(
            df_est_anio,
            x="sigla",
            y="pct",
            color="denominacion",
            category_orders={"sigla": orden_u},
            color_discrete_map=paleta,
            custom_data=["monto_miles_pesos"],
        )
        fig_stack.update_traces(
            hovertemplate="<b>%{x}</b> — %{fullData.name}<br>Participación: %{y:.1f}%<br>Monto: %{customdata[0]:,.0f} M$<extra></extra>"
        )
        fig_stack.update_layout(
            height=450,
            barmode="stack",
            separators=",.",
            margin=dict(l=10, r=10, t=15, b=95),
            xaxis_title="",
            xaxis=dict(type="category", tickmode="linear", tickangle=-45),
            yaxis_title="Participación (%)",
            yaxis=dict(range=[0, 100]),
            legend=dict(orientation="h", yanchor="top", y=-0.24, xanchor="center", x=0.5, title=""),
        )
        st.plotly_chart(fig_stack, config={"displayModeBar": False})

    # Resumen consolidado por grupo con variación 2025 vs 2026
    res_grp = (
        df_est.pivot_table(
            index=["codigo_grupo", "denominacion"],
            columns="anio",
            values="monto_miles_pesos",
            aggfunc="sum",
            fill_value=0.0,
        )
        .reset_index()
    )
    for y in (2025, 2026):
        if y not in res_grp.columns:
            res_grp[y] = 0.0
    res_grp["Diferencia (M$)"] = res_grp[2026] - res_grp[2025]
    res_grp["Var %"] = np.where(res_grp[2025] > 0, (res_grp[2026] - res_grp[2025]) / res_grp[2025] * 100.0, np.nan)
    tot_sel_y = res_grp[anio_comp].sum()
    res_grp["Peso %"] = np.where(tot_sel_y > 0, res_grp[anio_comp] / tot_sel_y * 100.0, 0.0)

    with g_der:
        fig_donut = px.pie(
            res_grp[res_grp[anio_comp] > 0],
            names="denominacion",
            values=anio_comp,
            hole=0.60,
            color="denominacion",
            color_discrete_map=paleta,
        )
        fig_donut.update_traces(
            textposition="inside",
            textinfo="percent",
            insidetextorientation="horizontal",
            hovertemplate="<b>%{label}</b><br>Monto: %{value:,.0f} M$ (%{percent})<extra></extra>",
        )
        fig_donut.update_layout(
            height=450,
            separators=",.",
            uniformtext_minsize=10,
            uniformtext_mode="hide",
            margin=dict(l=10, r=10, t=15, b=20),
            showlegend=False,
            annotations=[
                dict(
                    text=f"<b>{anio_comp}</b><br>{fmt_miles(tot_sel_y)}<br>M$",
                    x=0.5, y=0.5, font_size=12, showarrow=False,
                )
            ],
        )
        st.plotly_chart(fig_donut, config={"displayModeBar": False})

    # Tabla D.S. 180 a ancho completo debajo de ambos gráficos (sin recortes horizontales)
    tbl_res = res_grp[["codigo_grupo", "denominacion", 2025, 2026, "Diferencia (M$)", "Var %", "Peso %"]].copy()
    tbl_res.columns = ["Cód.", "Grupo D.S. 180", "2025 (M$)", "2026 (M$)", "Diferencia (M$)", "Var. %", f"Peso {anio_comp}"]
    t_res_25 = tbl_res["2025 (M$)"].sum()
    t_res_26 = tbl_res["2026 (M$)"].sum()
    fila_tot_res = pd.DataFrame(
        [
            {
                "Cód.": "—",
                "Grupo D.S. 180": "TOTAL CONSOLIDADO",
                "2025 (M$)": t_res_25,
                "2026 (M$)": t_res_26,
                "Diferencia (M$)": t_res_26 - t_res_25,
                "Var. %": ((t_res_26 - t_res_25) / t_res_25 * 100.0) if t_res_25 > 0 else 0.0,
                f"Peso {anio_comp}": 100.0,
            }
        ]
    )
    tbl_res_full = pd.concat([tbl_res, fila_tot_res], ignore_index=True)
    st.dataframe(
        tbl_res_full.style.format(
            {
                "2025 (M$)": lambda v: fmt_miles(v),
                "2026 (M$)": lambda v: fmt_miles(v),
                "Diferencia (M$)": lambda v: fmt_miles(v),
                "Var. %": lambda v: fmt_pct(v),
                f"Peso {anio_comp}": lambda v: fmt_pct(v, False),
            }
        ),
        hide_index=True,
        height=355,
    )

# =========================================================================
# TAB 2: COMPARATIVA ENTRE UNIVERSIDADES (1 A 18 — BENCHMARKING)
# =========================================================================
with tab2:
    st.subheader("Benchmarking y comparación directa entre universidades (1 a 18)")

    bc1, bc2 = st.columns([1.15, 2.0])
    with bc1:
        preset_bench = st.radio(
            "Grupo rápido a comparar",
            [
                "Todas las estatales (18)",
                "Sin U. de Chile (17)",
                "Regionales fuera de RM (14)",
                "Personalizada (1 a 18)",
            ],
            index=0,
            key="preset_bench",
        )

    if preset_bench == "Todas las estatales (18)":
        bench_default = todas_siglas
    elif preset_bench == "Sin U. de Chile (17)":
        bench_default = [s for s in todas_siglas if s != "UCH"]
    elif preset_bench == "Regionales fuera de RM (14)":
        bench_default = df_unis[df_unis["region"] != "Metropolitana de Santiago"]["sigla"].tolist()
    else:
        bench_default = [s for s in ["ULS", "UDA", "UOH", "UBB", "ULAGOS"] if s in todas_siglas]

    with bc2:
        if preset_bench == "Personalizada (1 a 18)":
            bench_unis = st.multiselect(
                "Seleccione de 1 a 18 universidades",
                options=todas_siglas,
                default=bench_default,
                format_func=lambda s: f"{s} — {df_unis.loc[df_unis['sigla']==s, 'nombre'].iloc[0]}",
                key="bench_multi_custom",
            )
        else:
            bench_unis = bench_default
            st.info(
                f"Comparando **{len(bench_unis)} universidades** ({', '.join(bench_unis)}). "
                "Cambie a **Personalizada (1 a 18)** si desea elegir un subconjunto específico."
            )

    if len(bench_unis) >= 1:
        b_comp = df_comp[df_comp["sigla"].isin(bench_unis)].copy()
        b_comp["pct_fin_fiscal_26"] = np.where(b_comp["gastos_2026"] > 0, b_comp["fin_fiscal_2026"] / b_comp["gastos_2026"] * 100.0, 0.0)
        b_comp["pct_ing_oper_26"] = np.where(b_comp["gastos_2026"] > 0, b_comp["ing_oper_2026"] / b_comp["gastos_2026"] * 100.0, 0.0)
        b_comp["var_abs_gastos"] = b_comp["gastos_2026"] - b_comp["gastos_2025"]

        # Tabla comparativa ejecutiva (1 a 18 universidades + fila TOTAL)
        tbl_bench = b_comp[
            [
                "sigla", "region", "version_2025", "gastos_2025", "version_2026", "gastos_2026",
                "var_abs_gastos", "var_pct_gastos", "var_pct_neto", "pct_personal_2026",
                "pct_inv_real_2026", "pct_ing_oper_26", "pct_fin_fiscal_26", "pct_caja_2026",
            ]
        ].copy()
        tbl_bench.columns = [
            "Sigla", "Región", "Ver. 25", "Ppto 2025 (M$)", "Ver. 26", "Ppto 2026 (M$)",
            "Dif. 25→26 (M$)", "Var. Total %", "Var. Neto %", "% Personal 26",
            "% Inv. Real 26", "% Ing. Oper. 26", "% Fin. Fiscal 26", "% Caja Final 26",
        ]
        if len(b_comp) > 1:
            t25_b = b_comp["gastos_2025"].sum()
            t26_b = b_comp["gastos_2026"].sum()
            tn25_b = b_comp["gasto_neto_2025"].sum()
            tn26_b = b_comp["gasto_neto_2026"].sum()
            fila_tot_b = pd.DataFrame(
                [
                    {
                        "Sigla": "TOTAL / PROM.",
                        "Región": f"{len(b_comp)} universidades",
                        "Ver. 25": "—",
                        "Ppto 2025 (M$)": t25_b,
                        "Ver. 26": "—",
                        "Ppto 2026 (M$)": t26_b,
                        "Dif. 25→26 (M$)": t26_b - t25_b,
                        "Var. Total %": (t26_b - t25_b) / t25_b * 100.0 if t25_b > 0 else 0.0,
                        "Var. Neto %": (tn26_b - tn25_b) / tn25_b * 100.0 if tn25_b > 0 else 0.0,
                        "% Personal 26": b_comp["personal_2026"].sum() / t26_b * 100.0 if t26_b > 0 else 0.0,
                        "% Inv. Real 26": b_comp["inv_real_2026"].sum() / t26_b * 100.0 if t26_b > 0 else 0.0,
                        "% Ing. Oper. 26": b_comp["ing_oper_2026"].sum() / t26_b * 100.0 if t26_b > 0 else 0.0,
                        "% Fin. Fiscal 26": b_comp["fin_fiscal_2026"].sum() / t26_b * 100.0 if t26_b > 0 else 0.0,
                        "% Caja Final 26": b_comp["caja_final_2026"].sum() / t26_b * 100.0 if t26_b > 0 else 0.0,
                    }
                ]
            )
            tbl_bench_show = pd.concat([tbl_bench, fila_tot_b], ignore_index=True)
        else:
            tbl_bench_show = tbl_bench

        st.dataframe(
            tbl_bench_show.style.format(
                {
                    "Ppto 2025 (M$)": lambda v: fmt_miles(v),
                    "Ppto 2026 (M$)": lambda v: fmt_miles(v),
                    "Dif. 25→26 (M$)": lambda v: fmt_miles(v),
                    "Var. Total %": lambda v: fmt_pct(v),
                    "Var. Neto %": lambda v: fmt_pct(v),
                    "% Personal 26": lambda v: fmt_pct(v, False),
                    "% Inv. Real 26": lambda v: fmt_pct(v, False),
                    "% Ing. Oper. 26": lambda v: fmt_pct(v, False),
                    "% Fin. Fiscal 26": lambda v: fmt_pct(v, False),
                    "% Caja Final 26": lambda v: fmt_pct(v, False),
                }
            ),
            hide_index=True,
            height=min(710, 44 + len(tbl_bench_show) * 35),
        )
        st.download_button(
            f"⬇️ Descargar comparativa ({len(bench_unis)} Ues · CSV Excel)",
            data=df_a_csv_excel(tbl_bench_show),
            file_name=f"benchmarking_cuech_{len(bench_unis)}_ues.csv",
            mime="text/csv",
        )

        # Drill-down Nivel 2 por grupo D.S. 180 (adaptado para 1 a 18 universidades)
        st.markdown("#### Desglose comparativo por ítem (Nivel 2 D.S. 180)")
        d1, d2, d3, d4 = st.columns([1.15, 1.85, 0.9, 1.2])
        with d1:
            dd_tipo = st.radio("Naturaleza", ["GASTO", "INGRESO"], horizontal=True, key="dd_tipo")
        grupos_disp = (
            df_det[(df_det["tipo"] == dd_tipo) & (df_det["nivel"] == 1)][["codigo_item", "concepto"]]
            .drop_duplicates()
            .sort_values("codigo_item")
        )
        opciones_grp = [f"{r['codigo_item']} — {r['concepto']}" for _, r in grupos_disp.iterrows()]
        with d2:
            grp_sel = st.selectbox("Grupo D.S. 180", opciones_grp, index=0)
            cod_grp_sel = grp_sel.split(" — ")[0]
        with d3:
            dd_anio = st.radio("Año", [2026, 2025], horizontal=True, key="dd_anio")
        with d4:
            dd_modo = st.radio("Escala", ["Montos (M$)", "% del grupo"], horizontal=True, key="dd_modo")

        dd_sub = df_det[
            (df_det["sigla"].isin(bench_unis))
            & (df_det["anio"] == dd_anio)
            & (df_det["tipo"] == dd_tipo)
            & (df_det["nivel"] == 2)
            & (df_det["codigo_item"].str.startswith(cod_grp_sel + "."))
        ].copy()

        if dd_sub.empty:
            st.info("Este grupo no tiene sub-ítems de nivel 2 (es una cuenta directa de nivel 1).")
        else:
            dd_sub["etiqueta"] = dd_sub["codigo_item"] + " " + dd_sub["concepto"]
            orden_b = b_comp.sort_values("gastos_2026", ascending=False)["sigla"].tolist()
            if dd_modo == "% del grupo":
                tot_g = dd_sub.groupby("sigla")["monto_miles_pesos"].transform("sum")
                dd_sub["valor_plot"] = np.where(tot_g > 0, dd_sub["monto_miles_pesos"] / tot_g * 100.0, 0.0)
                y_title = "Participación en el grupo (%)"
            else:
                dd_sub["valor_plot"] = dd_sub["monto_miles_pesos"]
                y_title = "Miles de pesos (M$)"

            vista_dd = st.radio(
                "Tipo de gráfico Nivel 2",
                ["Apilado por universidad (ideal para muchas Ues)", "Agrupado por ítem"],
                index=0 if len(bench_unis) > 6 else 1,
                horizontal=True,
                key="vista_dd",
            )

            if vista_dd.startswith("Apilado"):
                fig_dd = px.bar(
                    dd_sub,
                    x="sigla",
                    y="valor_plot",
                    color="etiqueta",
                    barmode="stack",
                    category_orders={"sigla": orden_b},
                    custom_data=["monto_miles_pesos"],
                )
                fig_dd.update_traces(
                    hovertemplate="<b>%{x}</b> — %{fullData.name}<br>Monto: %{customdata[0]:,.0f} M$<br>Valor: %{y:,.1f}<extra></extra>"
                )
            else:
                fig_dd = px.bar(
                    dd_sub,
                    x="etiqueta",
                    y="valor_plot",
                    color="sigla",
                    barmode="group",
                    custom_data=["monto_miles_pesos"],
                )
                fig_dd.update_traces(
                    hovertemplate="<b>%{fullData.name}</b><br>%{x}<br>Monto: %{customdata[0]:,.0f} M$<br>Valor: %{y:,.1f}<extra></extra>"
                )

            fig_dd.update_layout(
                height=500,
                separators=",.",
                margin=dict(l=10, r=10, t=20, b=115),
                xaxis_title="",
                xaxis=dict(type="category", tickmode="linear", tickangle=-45),
                yaxis_title=y_title,
                yaxis=dict(tickformat=",.0f" if dd_modo == "Montos (M$)" else ".1f"),
                legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="center", x=0.5, title=""),
            )
            st.plotly_chart(fig_dd, config={"displayModeBar": False})

            # Matriz exacta Nivel 2 (Universidades x Ítems en M$)
            matriz_n2 = dd_sub.pivot_table(
                index="sigla",
                columns="etiqueta",
                values="monto_miles_pesos",
                aggfunc="sum",
                fill_value=0.0,
            ).reindex(orden_b)
            matriz_n2["TOTAL GRUPO (M$)"] = matriz_n2.sum(axis=1)
            matriz_n2 = matriz_n2.reset_index().rename(columns={"sigla": "Sigla"})
            with st.expander(f"📋 Ver tabla exacta Nivel 2 — {grp_sel} ({dd_anio}, en M$)", expanded=len(bench_unis) <= 8):
                cols_m2 = [c for c in matriz_n2.columns if c != "Sigla"]
                st.dataframe(
                    matriz_n2.style.format({c: (lambda v: fmt_miles(v)) for c in cols_m2}),
                    hide_index=True,
                    height=min(680, 44 + len(matriz_n2) * 35),
                )
    else:
        st.warning("Seleccione al menos 1 universidad para visualizar la comparativa.")

    st.divider()
    # Mapa estructural de las 18 CUECH: % Gasto Personal vs % Inversión Real
    st.subheader("Mapa estructural CUECH 2026: Peso de Personal vs. Inversión Real")
    fig_scat = px.scatter(
        comp_f,
        x="pct_personal_2026",
        y="pct_inv_real_2026",
        size="gastos_2026",
        color="var_pct_gastos",
        color_continuous_scale="RdYlGn",
        color_continuous_midpoint=0,
        text="sigla",
        size_max=54,
        custom_data=["nombre", "gastos_2026", "personal_2026", "inv_real_2026", "var_pct_gastos"],
    )
    fig_scat.update_traces(
        textposition="top center",
        hovertemplate=(
            "<b>%{text} — %{customdata[0]}</b><br>"
            "Presupuesto 2026: %{customdata[1]:,.0f} M$<br>"
            "Personal: %{x:.1f}% (%{customdata[2]:,.0f} M$)<br>"
            "Inversión Real: %{y:.1f}% (%{customdata[3]:,.0f} M$)<br>"
            "Var. 2025→2026: %{customdata[4]:+.2f}%<extra></extra>"
        ),
    )
    prom_pers = comp_f["personal_2026"].sum() / comp_f["gastos_2026"].sum() * 100.0
    prom_inv = comp_f["inv_real_2026"].sum() / comp_f["gastos_2026"].sum() * 100.0
    fig_scat.add_vline(
        x=prom_pers,
        line_dash="dash",
        line_color="#94A3B8",
        annotation_text=f"Prom. Personal: {prom_pers:.1f}%",
        annotation_position="top right",
        annotation_font_size=11,
    )
    fig_scat.add_hline(
        y=prom_inv,
        line_dash="dash",
        line_color="#94A3B8",
        annotation_text=f"Prom. Inv. Real: {prom_inv:.1f}%",
        annotation_position="bottom right",
        annotation_font_size=11,
    )
    max_y_sc = float(comp_f["pct_inv_real_2026"].max()) if not comp_f.empty else 30.0
    min_x_sc = float(comp_f["pct_personal_2026"].min()) if not comp_f.empty else 20.0
    max_x_sc = float(comp_f["pct_personal_2026"].max()) if not comp_f.empty else 70.0
    fig_scat.update_layout(
        height=520,
        separators=",.",
        margin=dict(l=10, r=20, t=20, b=20),
        xaxis_title="Gasto en Personal (% del Presupuesto 2026)",
        yaxis_title="Inversión Real (% del Presupuesto 2026)",
        xaxis=dict(range=[max(0, min_x_sc - 5), max_x_sc + 7]),
        yaxis=dict(range=[-1.5, max_y_sc * 1.18 + 2]),
        coloraxis_colorbar_title="Var. 25→26 (%)",
    )
    st.plotly_chart(fig_scat, config={"displayModeBar": False})

# =========================================================================
# TAB 3: PROYECCIÓN 2027 Y CONTRASTE PARTIDA 09 (LEY DE PRESUPUESTOS 2027)
# =========================================================================
with tab3:
    st.subheader("Escenarios de Proyección Presupuestaria 2027 (CUECH)")

    p_col1, p_col2, p_col3 = st.columns([1.3, 1.0, 1.0])
    with p_col1:
        metodo_proy = st.radio(
            "Metodología para el escenario Base 2027",
            [
                "Tendencia 2025–2026 por universidad",
                "Tasas uniformes del sistema (IPC / marco fiscal)",
            ],
            index=0,
        )

    if metodo_proy.startswith("Tendencia"):
        with p_col2:
            amortiguar = st.checkbox(
                "Amortiguar extremos (tope ±%)",
                value=True,
                help="Evita proyectar caídas o saltos extraordinarios (ej. por saldo de caja o modificaciones 2025) más allá del techo seleccionado.",
            )
            tope_var = st.slider("Tope variación anual (±%)", 5.0, 30.0, 12.0, 1.0, disabled=not amortiguar)
        with p_col3:
            spread_esc = st.slider("Amplitud escenarios (± pp)", 1.0, 6.0, 2.5, 0.5)

        proy = comp_f[["sigla", "nombre", "gastos_2025", "gastos_2026", "var_pct_gastos", "version_2025", "version_2026"]].copy()
        tasa_base = proy["var_pct_gastos"].fillna(0.0)
        if amortiguar:
            tasa_base = tasa_base.clip(lower=-tope_var, upper=tope_var)
        proy["tasa_conservador"] = tasa_base - spread_esc
        proy["tasa_base"] = tasa_base
        proy["tasa_optimista"] = tasa_base + spread_esc
    else:
        with p_col2:
            t_cons = st.number_input("Tasa Conservador (%)", value=2.5, step=0.5)
            t_base = st.number_input("Tasa Base (%)", value=4.0, step=0.5)
        with p_col3:
            t_opt = st.number_input("Tasa Optimista (%)", value=6.0, step=0.5)

        proy = comp_f[["sigla", "nombre", "gastos_2025", "gastos_2026", "var_pct_gastos", "version_2025", "version_2026"]].copy()
        proy["tasa_conservador"] = t_cons
        proy["tasa_base"] = t_base
        proy["tasa_optimista"] = t_opt

    proy["ppto_2027_cons"] = proy["gastos_2026"] * (1.0 + proy["tasa_conservador"] / 100.0)
    proy["ppto_2027_base"] = proy["gastos_2026"] * (1.0 + proy["tasa_base"] / 100.0)
    proy["ppto_2027_opt"] = proy["gastos_2026"] * (1.0 + proy["tasa_optimista"] / 100.0)

    s25 = proy["gastos_2025"].sum()
    s26 = proy["gastos_2026"].sum()
    s27_c = proy["ppto_2027_cons"].sum()
    s27_b = proy["ppto_2027_base"].sum()
    s27_o = proy["ppto_2027_opt"].sum()

    pk1, pk2, pk3, pk4 = st.columns(4)
    pk1.metric("Base 2026 Real", f"{fmt_miles(s26)} M$", f"{fmt_pct((s26 - s25)/s25*100 if s25 else 0)} vs 2025")
    pk2.metric("2027 Conservador", f"{fmt_miles(s27_c)} M$", f"{fmt_pct((s27_c - s26)/s26*100 if s26 else 0)} vs 2026")
    pk3.metric("2027 Base", f"{fmt_miles(s27_b)} M$", f"{fmt_pct((s27_b - s26)/s26*100 if s26 else 0)} vs 2026")
    pk4.metric("2027 Optimista", f"{fmt_miles(s27_o)} M$", f"{fmt_pct((s27_o - s26)/s26*100 if s26 else 0)} vs 2026")

    ch_izq, ch_der = st.columns([1.05, 1.35])
    with ch_izq:
        st.markdown("#### Trayectoria consolidada selección CUECH")
        df_tray = pd.DataFrame(
            {
                "Escenario": ["2025 Real", "2026 Real", "2027 Cons.", "2027 Base", "2027 Opt."],
                "Monto_M": [s25, s26, s27_c, s27_b, s27_o],
                "Color": ["#94A3B8", "#0F4C81", "#D97706", "#1D6FA5", "#1E8449"],
            }
        )
        fig_tray = go.Figure(
            go.Bar(
                x=df_tray["Escenario"],
                y=df_tray["Monto_M"],
                marker_color=df_tray["Color"],
                text=[f"{fmt_miles(v)}" for v in df_tray["Monto_M"]],
                textposition="outside",
                textfont=dict(size=10),
                cliponaxis=False,
                hovertemplate="<b>%{x}</b><br>%{y:,.0f} M$<extra></extra>",
            )
        )
        fig_tray.update_layout(
            height=385,
            separators=",.",
            margin=dict(l=10, r=10, t=25, b=25),
            xaxis=dict(tickangle=0),
            yaxis_title="Miles de pesos (M$)",
            yaxis=dict(tickformat=",.0f", range=[0, max(df_tray["Monto_M"]) * 1.18]),
        )
        st.plotly_chart(fig_tray, config={"displayModeBar": False})

    with ch_der:
        st.markdown("#### Proyección 2027 por universidad (Escenarios)")
        proy_ord = proy.sort_values("ppto_2027_base", ascending=False)
        fig_puni = go.Figure()
        fig_puni.add_trace(
            go.Bar(name="2026 Real", x=proy_ord["sigla"], y=proy_ord["gastos_2026"], marker_color="#94B3D1")
        )
        fig_puni.add_trace(
            go.Bar(name="2027 Base", x=proy_ord["sigla"], y=proy_ord["ppto_2027_base"], marker_color="#0F4C81")
        )
        fig_puni.add_trace(
            go.Scatter(
                name="2027 Conservador",
                x=proy_ord["sigla"],
                y=proy_ord["ppto_2027_cons"],
                mode="markers",
                marker=dict(color="#D97706", size=8, symbol="triangle-down"),
            )
        )
        fig_puni.add_trace(
            go.Scatter(
                name="2027 Optimista",
                x=proy_ord["sigla"],
                y=proy_ord["ppto_2027_opt"],
                mode="markers",
                marker=dict(color="#1E8449", size=8, symbol="triangle-up"),
            )
        )
        fig_puni.update_layout(
            barmode="group",
            height=385,
            separators=",.",
            margin=dict(l=10, r=10, t=25, b=45),
            xaxis=dict(type="category", tickmode="linear", tickangle=-45),
            yaxis_title="Miles de pesos (M$)",
            yaxis=dict(tickformat=",.0f"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_puni, config={"displayModeBar": False})

    with st.expander("📋 Ver y descargar tabla detallada de proyección 2027 por universidad", expanded=False):
        tbl_proy = proy[
            [
                "sigla", "nombre", "gastos_2025", "gastos_2026", "var_pct_gastos",
                "tasa_base", "ppto_2027_cons", "ppto_2027_base", "ppto_2027_opt",
            ]
        ].copy()
        tbl_proy.columns = [
            "Sigla", "Universidad", "2025 (M$)", "2026 (M$)", "Var. 25→26 %",
            "Tasa Base 27 %", "2027 Conservador (M$)", "2027 Base (M$)", "2027 Optimista (M$)",
        ]
        st.dataframe(
            tbl_proy.style.format(
                {
                    "2025 (M$)": lambda v: fmt_miles(v),
                    "2026 (M$)": lambda v: fmt_miles(v),
                    "Var. 25→26 %": lambda v: fmt_pct(v),
                    "Tasa Base 27 %": lambda v: fmt_pct(v),
                    "2027 Conservador (M$)": lambda v: fmt_miles(v),
                    "2027 Base (M$)": lambda v: fmt_miles(v),
                    "2027 Optimista (M$)": lambda v: fmt_miles(v),
                }
            ),
            hide_index=True,
        )
        st.download_button(
            "⬇️ Descargar proyección 2027 (CSV Excel)",
            data=df_a_csv_excel(tbl_proy),
            file_name="proyeccion_cuech_2027.csv",
            mime="text/csv",
        )

    st.divider()

    # ---------------------------------------------------------------------
    # Contraste con Proyecto de Ley de Presupuestos 2027 (Partida 09 Cap. 90)
    # ---------------------------------------------------------------------
    st.subheader("📜 Contraste con Proyecto de Ley de Presupuestos 2027 — Partida 09 · Cap. 90")
    st.caption(
        "Fuente oficial cargada en SQLite: `09_Educacion.pdf` — Ministerio de Educación, Capítulo 90 (Subsecretaría de Educación Superior), Programas 01, 02 y 03."
    )

    if not df_ley.empty:
        ley_g = df_ley[df_ley["tipo"] == "GASTO"].copy()
        tot_cap90 = int(ley_g[ley_g["nivel"] == 1]["monto_miles_pesos"].sum())
        tot_p02 = int(ley_g[(ley_g["programa"] == "02") & (ley_g["nivel"] == 1)]["monto_miles_pesos"].sum())
        p02_cuech = ley_g[(ley_g["programa"] == "02") & (ley_g["nivel"] == 3) & (ley_g["aplica_cuech"] == 1)].copy()
        tot_p02_cuech = int(p02_cuech["monto_miles_pesos"].sum())
        afd_ley27 = int(p02_cuech[p02_cuech["codigo_completo"] == "24.03.196"]["monto_miles_pesos"].sum())
        grat_ley27 = int(ley_g[ley_g["codigo_completo"] == "24.03.198"]["monto_miles_pesos"].sum())

        # Suma de Aporte Fiscal Directo (5.1) declarado por las 18 Ues en 2025 y 2026
        afd_ues = (
            df_det[(df_det["tipo"] == "INGRESO") & (df_det["codigo_item"] == "5.1")]
            .groupby("anio")["monto_miles_pesos"]
            .sum()
        )
        afd_ues_25 = float(afd_ues.get(2025, 0.0))
        afd_ues_26 = float(afd_ues.get(2026, 0.0))

        lk1, lk2, lk3, lk4 = st.columns(4)
        lk1.metric("Subsecretaría Ed. Superior 2027", f"{fmt_miles(tot_cap90)} M$", "Cap. 90 (Prog. 01 + 02 + 03)")
        lk2.metric("Prog. 02 — Directo CUECH", f"{fmt_miles(tot_p02_cuech)} M$", f"Total P02: {fmt_mm(tot_p02)}")
        lk3.metric(
            "AFD Estatales 2027 (24.03.196)",
            f"{fmt_miles(afd_ley27)} M$",
            f"{fmt_pct((afd_ley27 - afd_ues_26)/afd_ues_26*100 if afd_ues_26 else 0)} vs 5.1 Ues 2026",
        )
        lk4.metric("Gratuidad Ues 2027 (24.03.198)", f"{fmt_miles(grat_ley27)} M$", "Estatales + privadas")

        # Gráfico Programa 02 a ancho completo (evita comprimir barras y solapar ejes)
        st.markdown("#### Desglose Programa 02 — Transferencias Directas a Universidades Estatales (Ley 2027)")
        p02_plot = p02_cuech.sort_values("monto_miles_pesos", ascending=True).copy()
        p02_plot["etiqueta"] = p02_plot["codigo_completo"] + " · " + p02_plot["denominacion"].str.slice(0, 44)
        p02_plot["tipo_gasto"] = p02_plot["subtitulo"].map({"24": "Subt. 24 · Corriente", "33": "Subt. 33 · Capital"})
        max_p02 = float(p02_plot["monto_miles_pesos"].max()) if not p02_plot.empty else 1.0
        fig_p02 = px.bar(
            p02_plot,
            x="monto_miles_pesos",
            y="etiqueta",
            orientation="h",
            color="tipo_gasto",
            color_discrete_map={"Subt. 24 · Corriente": "#0F4C81", "Subt. 33 · Capital": "#E76F51"},
            text=p02_plot["monto_miles_pesos"].map(lambda v: f"{fmt_miles(v)} M$"),
            custom_data=["denominacion"],
        )
        fig_p02.update_traces(
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{customdata[0]}</b><br>Proyecto Ley 2027: %{x:,.0f} M$<extra></extra>",
        )
        fig_p02.update_layout(
            height=460,
            separators=",.",
            margin=dict(l=10, r=125, t=15, b=60),
            xaxis_title="Miles de pesos (M$)",
            xaxis=dict(tickformat=",.0f", tickangle=0, nticks=5, range=[0, max_p02 * 1.22]),
            yaxis_title="",
            legend=dict(orientation="h", yanchor="top", y=-0.16, xanchor="center", x=0.5, title=""),
        )
        st.plotly_chart(fig_p02, config={"displayModeBar": False})

        # Simulador editable a ancho completo (todas las columnas visibles sin scroll horizontal)
        st.markdown("#### Simulador editable de indicaciones — Ley 2027 (Partida 09 · Cap. 90)")
        st.caption(
            "Edite la última columna (**Escenario / Indicación M\\$**) para simular indicaciones parlamentarias frente al Proyecto de Ley oficial y medir su cobertura sobre el presupuesto proyectado CUECH."
        )
        base_edit = ley_g[
            ((ley_g["programa"] == "02") & (ley_g["nivel"] == 3) & (ley_g["aplica_cuech"] == 1))
            | (ley_g["codigo_completo"].isin(["24.03.198", "24.03.200", "24.03.052", "24.03.802"]))
        ][["programa", "codigo_completo", "denominacion", "monto_miles_pesos", "aplica_cuech"]].copy()
        base_edit["escenario_usuario_m"] = base_edit["monto_miles_pesos"]
        base_edit.columns = ["Prog.", "Código", "Asignación Ley 2027", "Proyecto Ley 2027 (M$)", "Directo CUECH", "Escenario / Indicación (M$)"]

        editado = st.data_editor(
            base_edit,
            hide_index=True,
            disabled=["Prog.", "Código", "Asignación Ley 2027", "Proyecto Ley 2027 (M$)", "Directo CUECH"],
            column_config={
                "Prog.": st.column_config.TextColumn(width="small"),
                "Código": st.column_config.TextColumn(width="small"),
                "Asignación Ley 2027": st.column_config.TextColumn(width="large"),
                "Proyecto Ley 2027 (M$)": st.column_config.NumberColumn(format="%d", width="medium"),
                "Directo CUECH": st.column_config.CheckboxColumn(width="small"),
                "Escenario / Indicación (M$)": st.column_config.NumberColumn(format="%d", step=100000, width="medium"),
            },
            height=420,
        )

        # Resumen de contraste dinámico
        dir_ley = editado[editado["Prog."] == "02"]["Proyecto Ley 2027 (M$)"].sum()
        dir_usr = editado[editado["Prog."] == "02"]["Escenario / Indicación (M$)"].sum()
        diff_dir = dir_usr - dir_ley
        cobertura_base = (dir_usr / s27_b * 100.0) if s27_b > 0 else 0.0

        st.info(
            f"**Transferencias directas Prog. 02 (Escenario):** `{fmt_miles(dir_usr)} M$` "
            f"(variación vs. Proyecto de Ley: `{fmt_miles(diff_dir)} M$`).  \n"
            f"**Cobertura fiscal directa sobre Presupuesto 2027 Base de la selección:** **{fmt_pct(cobertura_base, False)}**  \n"
            f"**Aporte Fiscal Directo (5.1) 18 Ues:** 2025 = `{fmt_miles(afd_ues_25)} M$` · 2026 = `{fmt_miles(afd_ues_26)} M$` · Ley 2027 (`24.03.196`) = `{fmt_miles(afd_ley27)} M$`"
        )
    else:
        st.warning("No hay registros cargados en `ley_presupuesto_2027`.")

# =========================================================================
# TAB 4: EXPLORADOR DE DATOS Y DESCARGAS
# =========================================================================
with tab4:
    st.subheader("Explorador granular de presupuestos (SQLite)")

    f1, f2, f3, f4, f5 = st.columns([1.2, 0.9, 0.9, 1.0, 1.4])
    with f1:
        exp_unis = st.multiselect("Universidad", options=todas_siglas, default=siglas_sel, key="exp_u")
    with f2:
        exp_anios = st.multiselect("Año", options=sorted(df_det["anio"].unique().tolist()), default=sorted(df_det["anio"].unique().tolist()), key="exp_a")
    with f3:
        exp_tipos = st.multiselect("Tipo", options=["INGRESO", "GASTO"], default=["INGRESO", "GASTO"], key="exp_t")
    with f4:
        exp_niveles = st.multiselect(
            "Nivel D.S. 180",
            options=[1, 2, 3],
            default=[1],
            format_func=lambda n: {1: "1 — Grupo", 2: "2 — Ítem", 3: "3 — Sub-ítem"}[n],
            key="exp_n",
        )
    with f5:
        exp_buscar = st.text_input("Buscar concepto o código", placeholder="ej. Honorarios, Inversión, 1.3...")

    vista = df_det[
        (df_det["sigla"].isin(exp_unis))
        & (df_det["anio"].isin(exp_anios))
        & (df_det["tipo"].isin(exp_tipos))
        & (df_det["nivel"].isin(exp_niveles))
    ].copy()

    if exp_buscar.strip():
        q = exp_buscar.strip().lower()
        vista = vista[
            vista["concepto"].str.lower().str.contains(q, na=False)
            | vista["codigo_item"].str.lower().str.contains(q, na=False)
            | vista["fuente"].str.lower().str.contains(q, na=False)
        ]

    m1, m2, m3 = st.columns(3)
    m1.metric("Registros filtrados", fmt_miles(len(vista)))
    if len(exp_niveles) == 1 and len(exp_tipos) == 1:
        m2.metric(f"Suma monto filtrado (Nivel {exp_niveles[0]})", f"{fmt_miles(vista['monto_miles_pesos'].sum())} M$")
    else:
        m2.metric("Suma Nivel 1 (GASTO)", f"{fmt_miles(vista[(vista['nivel']==1) & (vista['tipo']=='GASTO')]['monto_miles_pesos'].sum())} M$")
    m3.metric("Universidades en vista", str(vista["sigla"].nunique()))

    if len(exp_niveles) > 1:
        st.caption("⚠️ Tiene más de un nivel jerárquico seleccionado: recuerde sumar solo **Nivel 1** para evitar doble conteo.")

    cols_mostrar = [
        "sigla", "universidad", "anio", "tipo", "nivel", "codigo_item", "concepto",
        "monto_miles_pesos", "monto_original", "unidad_original", "version_presupuesto", "fuente",
    ]
    st.dataframe(
        vista[cols_mostrar].style.format(
            {
                "monto_miles_pesos": lambda v: fmt_miles(v, 3) if abs(v - round(v)) > 1e-6 else fmt_miles(v, 0),
                "monto_original": lambda v: fmt_miles(v, 0),
            }
        ),
        hide_index=True,
        height=440,
    )

    dl1, dl2, dl3 = st.columns(3)
    with dl1:
        st.download_button(
            "⬇️ Vista filtrada (CSV)",
            data=df_a_csv_excel(vista[cols_mostrar]),
            file_name="presupuesto_cuech_filtrado.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl2:
        st.download_button(
            "⬇️ Comparativo 2025–2026 (CSV)",
            data=df_a_csv_excel(df_comp),
            file_name="comparativo_cuech_2025_2026.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl3:
        st.download_button(
            "⬇️ Ley 2027 · Partida 09 (CSV)",
            data=df_a_csv_excel(df_ley),
            file_name="ley_presupuestos_2027_partida09_cap90.csv",
            mime="text/csv",
            width="stretch",
        )

# =========================================================================
# TAB 5: GESTOR DE CARGA Y TRAZABILIDAD (ARCHIVOS_FUENTE)
# =========================================================================
with tab5:
    st.subheader("Módulo de carga de nuevos decretos o planillas (PDF / CSV / Excel)")

    up_izq, up_der = st.columns([1.3, 1.0])
    with up_izq:
        archivo_subido = st.file_uploader(
            "Subir nuevo archivo de presupuesto (.pdf, .csv, .xlsx, .xls)",
            type=["pdf", "csv", "xlsx", "xls"],
            help="Los PDFs con texto en formato D.S. 180/1987 se extraen y auditan automáticamente; los CSV/Excel admiten separadores ';' o ',' y formato chileno de moneda.",
        )

        u1, u2, u3, u4 = st.columns(4)
        with u1:
            sigla_ov = st.selectbox("Universidad (opcional si viene en archivo)", ["(Auto)"] + todas_siglas)
        with u2:
            anio_ov = st.number_input("Año (0 = auto)", min_value=0, max_value=2035, value=0, step=1)
        with u3:
            unid_ov = st.selectbox("Unidad original", ["(Auto)", "M$", "$"])
        with u4:
            ver_ov = st.selectbox("Versión", ["INICIAL", "MODIFICADO", "DEFINITIVO", "REFORMULADO", "AJUSTE"])

        fuente_ov = st.text_input("Nombre de fuente / decreto (opcional)", placeholder="ej. Decreto N°12/2026 ULS (Modificación 2026)")
        recargar_ov = st.checkbox("Reemplazar si el archivo ya fue cargado anteriormente (mismo SHA-256)", value=False)

        if archivo_subido is not None:
            raw_bytes = archivo_subido.getvalue()
            ext = Path(archivo_subido.name).suffix.lower()
            hash_up = cargador_bd.sha256_bytes(raw_bytes)

            try:
                if ext == ".pdf":
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                        tmp.write(raw_bytes)
                        tmp_path = Path(tmp.name)
                    try:
                        df_prev, _, ok_aud, errs_aud = extractor_pdf.extraer_pdf_decreto(
                            ruta_pdf=tmp_path,
                            sigla=None if sigla_ov == "(Auto)" else sigla_ov,
                            anio=None if anio_ov == 0 else int(anio_ov),
                            unidad_original=None if unid_ov == "(Auto)" else unid_ov,
                            version_presupuesto=ver_ov,
                            fuente=fuente_ov.strip() or Path(archivo_subido.name).stem,
                        )
                        df_prev["archivo_origen"] = archivo_subido.name
                    finally:
                        tmp_path.unlink(missing_ok=True)
                else:
                    df_raw_up = ingesta_tab.leer_tabular(raw_bytes, nombre_archivo=archivo_subido.name)
                    df_prev, errs_aud = ingesta_tab.normalizar_presupuesto_tabular(
                        df_raw_up,
                        archivo_origen=archivo_subido.name,
                        sigla_default=None if sigla_ov == "(Auto)" else sigla_ov,
                        anio_default=None if anio_ov == 0 else int(anio_ov),
                        unidad_default="M$" if unid_ov == "(Auto)" else unid_ov,
                        version_default=ver_ov,
                        fuente_default=fuente_ov.strip() or None,
                    )
                    ok_aud = len(errs_aud) == 0

                if df_prev.empty:
                    st.error("No se extrajeron filas válidas del archivo. Revise el formato o indique universidad/año.")
                else:
                    n1_p = df_prev[df_prev["nivel"] == 1]
                    ing_p = n1_p[n1_p["tipo"] == "INGRESO"]["monto_miles_pesos"].sum()
                    gas_p = n1_p[n1_p["tipo"] == "GASTO"]["monto_miles_pesos"].sum()
                    if ok_aud:
                        st.success(
                            f"Auditoría OK — {len(df_prev)} filas detectadas | "
                            f"Ingresos: `{fmt_miles(ing_p)} M$` | Gastos: `{fmt_miles(gas_p)} M$`"
                        )
                    else:
                        st.warning(
                            f"Vista previa con alertas ({len(df_prev)} filas | Ing: `{fmt_miles(ing_p)} M$`, Gas: `{fmt_miles(gas_p)} M$`): "
                            + " ; ".join(errs_aud)
                        )

                    st.dataframe(df_prev.head(20), hide_index=True, height=240)

                    if st.button("✅ Confirmar y cargar en presupuestos_cuech.db", type="primary"):
                        siglas_u = ",".join(sorted(df_prev["sigla"].unique().tolist()))
                        anios_u = ",".join(map(str, sorted(df_prev["anio"].unique().tolist())))
                        estado_c, n_ins = cargador_bd.cargar_dataframe_presupuesto(
                            df=df_prev,
                            nombre_archivo=archivo_subido.name,
                            tipo_archivo=ext.lstrip(".").upper(),
                            hash_hex=hash_up,
                            observaciones=f"Carga desde Streamlit | Ues: {siglas_u} | Años: {anios_u}",
                            recargar=recargar_ov,
                        )
                        if estado_c == "OMITIDO_DUPLICADO":
                            st.warning("Archivo omitido: ya existe una carga idéntica (mismo SHA-256) en `archivos_fuente`.")
                        else:
                            st.success(f"Carga completada: {n_ins} registros insertados en SQLite.")
                            st.cache_data.clear()
                            st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Error al procesar '{archivo_subido.name}': {exc}")

    with up_der:
        st.markdown("#### Plantilla estándar CSV/Excel")
        st.caption(
            "Para subir presupuestos nuevos o modificaciones de años futuros (ej. 2027), puede usar esta plantilla con las columnas reconocidas automáticamente por `02_ingesta_csv_excel.py`."
        )
        plantilla = pd.DataFrame(
            [
                {"sigla": "ULS", "anio": 2027, "tipo": "INGRESO", "codigo_item": "1", "concepto": "Ingresos de Operación", "monto": "9.200.000", "unidad": "M$", "version": "INICIAL", "fuente": "Decreto ULS 2027"},
                {"sigla": "ULS", "anio": 2027, "tipo": "GASTO", "codigo_item": "1", "concepto": "Gastos en Personal", "monto": "38.000.000", "unidad": "M$", "version": "INICIAL", "fuente": "Decreto ULS 2027"},
            ]
        )
        st.dataframe(plantilla[["sigla", "anio", "tipo", "codigo_item", "monto", "unidad"]], hide_index=True)
        st.download_button(
            "⬇️ Descargar plantilla CSV (separador ;)",
            data=df_a_csv_excel(plantilla),
            file_name="plantilla_presupuesto_cuech.csv",
            mime="text/csv",
            width="stretch",
        )

    st.divider()
    st.subheader(f"Historial de archivos procesados (`archivos_fuente` — {len(df_arch)} archivos)")
    st.dataframe(
        df_arch.rename(
            columns={
                "id": "ID",
                "nombre_archivo": "Archivo fuente",
                "tipo": "Tipo",
                "categoria": "Categoría",
                "fecha_carga": "Fecha carga",
                "registros_insertados": "Registros",
                "observaciones": "Observaciones",
                "sha256_corto": "SHA-256",
            }
        ),
        hide_index=True,
        height=380,
    )
