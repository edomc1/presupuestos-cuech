# Observatorio Presupuestario CUECH (2025–2026 · Proyección 2027)

Proyecto portable (**Python + SQLite + Streamlit + Plotly**) para la gestión, auditoría y análisis comparativo de los presupuestos de las **18 Universidades del Estado de Chile (CUECH)** correspondientes a los años **2025 y 2026**, junto con la **proyección 2027** contrastada contra el **Proyecto de Ley de Presupuestos 2027 (Partida 09 · Capítulo 90 – Subsecretaría de Educación Superior)**.

Todo el proyecto usa **rutas relativas** (`04_scripts_etl/config.py`), por lo que la carpeta `presupuestos_cuech/` puede subirse completa a **Google Drive** y ejecutarse desde cualquier equipo sin cambiar rutas.

---

## Estructura del proyecto

```
presupuestos_cuech/
├── .streamlit/
│   └── config.toml                     # Tema visual institucional
├── 01_datos_crudos/                    # Decretos PDF originales + 09_Educacion.pdf + catálogo
│   └── _catalogo_fuentes.csv           # Inventario de decretos y criterio de inclusión
├── 02_datos_limpios/                   # CSVs normalizados y auditados (D.S. 180/1987 + Ley 2027)
├── 03_base_datos/
│   ├── schema.sql                      # Esquema SQLite, catálogo 18 Ues, clasificador D.S. 180 y vistas
│   └── presupuestos_cuech.db           # Base de datos SQLite lista para consultar
├── 04_scripts_etl/
│   ├── config.py                       # Rutas relativas y conexión SQLite con FK
│   ├── ds180_catalog.py                # Taxonomía D.S. 180/1987, limpieza moneda CL y auditoría
│   ├── 00_crear_bd.py                  # Inicializa presupuestos_cuech.db desde schema.sql
│   ├── 01_extractor_pdf.py             # Extractor automático pdfplumber (13 decretos con texto)
│   ├── 01b_transcripcion_escaneados.py # Transcripción auditada (23 escaneados + Partida 09 Cap. 90)
│   ├── 02_ingesta_csv_excel.py         # Ingesta flexible de nuevos CSV/Excel (';'/',', UTF-8/Latin-1)
│   └── 03_cargar_bd.py                 # Carga idempotente (SHA-256) y auditoría post-carga
├── 05_dashboard/
│   └── app.py                          # Gestor y dashboard interactivo en Streamlit + Plotly
├── iniciar_dashboard.bat               # Lanzador rápido en Windows
├── requirements.txt
└── README.md
```

---

## Instalación y ejecución rápida

### 1. Instalar dependencias (solo la primera vez)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / Mac:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Levantar el dashboard

```bash
streamlit run 05_dashboard/app.py
```

En Windows también puedes hacer doble clic sobre `iniciar_dashboard.bat` (usa `.venv` si existe o el `python` del sistema).

### 3. Re-ejecutar el pipeline ETL completo (opcional)

La base de datos `03_base_datos/presupuestos_cuech.db` ya viene cargada y auditada. Si agregas archivos o quieres reconstruirla desde cero:

```bash
python 04_scripts_etl/00_crear_bd.py
python 04_scripts_etl/01_extractor_pdf.py
python 04_scripts_etl/01b_transcripcion_escaneados.py
python 04_scripts_etl/02_ingesta_csv_excel.py
python 04_scripts_etl/03_cargar_bd.py
```

Para forzar la recarga de archivos ya registrados en `archivos_fuente`, ejecuta:

```bash
python 04_scripts_etl/03_cargar_bd.py --recargar
```

---

## Modelo de datos (`03_base_datos/presupuestos_cuech.db`)

| Tabla / Vista | Descripción |
|---|---|
| `universidades` | Catálogo de las 18 universidades estatales de Chile (`id`, `nombre`, `sigla`, `region`). |
| `presupuesto` | Ingresos y gastos D.S. 180/1987 normalizados en **miles de pesos (M\$)** (`monto_miles_pesos`), conservando `monto_original`, `unidad_original` (`M\$`/`\$`), `version_presupuesto` (`INICIAL`/`MODIFICADO`/`DEFINITIVO`/`REFORMULADO`/`AJUSTE`) y `nivel` (1, 2, 3). |
| `clasificador_ds180` | Catálogo de los 8 grupos de Ingresos y 8 grupos de Gastos del Decreto Supremo N° 180/1987 (Hacienda). |
| `ley_presupuesto_2027` | Partida 09 · Capítulo 90 (Subsecretaría de Educación Superior: Programas 01, 02 y 03) del Proyecto de Ley de Presupuestos 2027 (`09_Educacion.pdf`). |
| `archivos_fuente` | Trazabilidad de cada archivo cargado (`nombre_archivo`, `tipo`, `categoria`, `hash_sha256`, `fecha_carga`, `registros_insertados`) para evitar duplicados. |
| `remuneraciones` | Tabla preparada (módulo opcional) para ingesta futura de dotación desde Transparencia Activa. |
| `v_totales_anuales`, `v_gasto_subtitulo`, `v_ingreso_subtitulo`, `v_comparativo_2025_2026` | Vistas analíticas listas para el dashboard (suman **solo `nivel = 1`** para evitar doble conteo). |

---

## Validación y cobertura cargada

- **Cobertura:** 18 / 18 universidades estatales con presupuestos 2025 y 2026 completos (`2.467` registros; `INGRESO == GASTO` en todos los casos).
- **Validación exacta ULS:** `2025 = 72.435.405 M$` | `2026 = 80.285.001 M$` (`+10,84%`).
- **Consolidado CUECH (18 Ues):** `2025 = 2.675.102.965 M$` | `2026 = 2.709.501.186 M$` (`+1,29%`).
- **Proyecto de Ley 2027 (Partida 09 · Cap. 90):** `4.420.180.457 M$` totales; `336.011.507 M$` en transferencias directas del Programa 02 a Universidades Estatales (sin CFT).

---

## Funcionalidades del Dashboard (`05_dashboard/app.py`)

1. **Análisis 2025 vs. 2026:** KPIs consolidados (total, gasto neto sin caja, personal, inversión real, bienes y servicios), variación porcentual por universidad, comparador por componente y composición estructural D.S. 180/1987 (barras apiladas al 100%, gráfico circular y tabla).
2. **Comparativa Universidades (Benchmarking):** comparación directa de 1 a 18 universidades (con presets Todas 18, Sin U. de Chile 17, Regionales 14 o personalizada), desglose de Nivel 2 (apilado, agrupado y tabla matriz exacta) y mapa estructural (% Gasto Personal vs. % Inversión Real).
3. **Proyección 2027 & Partida 09:** escenarios Conservador, Base y Optimista (tendencia 2025–2026 con amortiguación opcional o tasas macro uniformes) y contraste interactivo editable con la Ley de Presupuestos 2027 (Partida 09 · Cap. 90).
4. **Explorador y Descargas:** filtros multidimensionales con exportación directa a CSV (UTF-8 BOM con `;`, listo para Excel).
5. **Gestor de Carga y Trazabilidad:** carga interactiva de nuevos archivos PDF, CSV o Excel con auditoría previa e historial completo de `archivos_fuente`.
