-- =====================================================================
--  presupuestos_cuech.db
--  Presupuestos (2025-2026) y proyección 2027 de las 18 Universidades
--  del Estado de Chile (CUECH), más Partida 09 Cap. 90 (Ley 2027).
--
--  Convenciones:
--    * Clasificador universitario: Decreto Supremo N° 180/1987 (Hacienda).
--    * monto_miles_pesos: REAL en miles de pesos (M$).
--        - Exacto (.0) cuando el decreto viene en M$.
--        - Exacto a 3 decimales (monto_original / 1000.0) cuando viene en $,
--          eliminando errores de redondeo al sumar ítems.
--    * nivel en presupuesto:
--        1 = Grupo principal D.S. 180 (1..8 en Ingresos y 1..8 en Gastos)
--        2 = Ítem (ej. 1.1, 1.2, 4.4)
--        3 = Sub-ítem / asignación (ej. 1.3.1, 3.5.1, 5.1.1)
--      REGLA ANTI DOBLE CONTEO: para totales sumar SOLO nivel = 1.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 1. Catálogo de las 18 Universidades del Estado (CUECH)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS universidades (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT    NOT NULL UNIQUE,
    sigla   TEXT    NOT NULL UNIQUE,
    region  TEXT    NOT NULL
);

-- ---------------------------------------------------------------------
-- 2. Trazabilidad de archivos procesados (control de duplicados)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS archivos_fuente (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_archivo        TEXT    NOT NULL,
    tipo                  TEXT    NOT NULL
                          CHECK (tipo IN ('PDF', 'CSV', 'XLSX', 'XLS')),
    categoria             TEXT    NOT NULL
                          CHECK (categoria IN ('PRESUPUESTO', 'REMUNERACIONES', 'LEY_PRESUPUESTO')),
    hash_sha256           TEXT    NOT NULL UNIQUE,
    fecha_carga           TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    registros_insertados  INTEGER NOT NULL DEFAULT 0,
    observaciones         TEXT
);

-- ---------------------------------------------------------------------
-- 3. Presupuesto universitario (D.S. 180/1987) en miles de pesos (M$)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS presupuesto (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    id_uni               INTEGER NOT NULL REFERENCES universidades(id),
    anio                 INTEGER NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    tipo                 TEXT    NOT NULL CHECK (tipo IN ('INGRESO', 'GASTO')),
    codigo_item          TEXT    NOT NULL,          -- ej. '1', '1.1', '1.3.1', '4', '4.4'
    nivel                INTEGER NOT NULL DEFAULT 1 CHECK (nivel IN (1, 2, 3)),
    concepto             TEXT    NOT NULL,
    monto_miles_pesos    REAL    NOT NULL,          -- estandarizado en M$
    monto_original       INTEGER NOT NULL,          -- valor exacto del documento original
    unidad_original      TEXT    NOT NULL DEFAULT 'M$' CHECK (unidad_original IN ('M$', '$')),
    version_presupuesto  TEXT    NOT NULL DEFAULT 'INICIAL'
                         CHECK (version_presupuesto IN ('INICIAL', 'MODIFICADO', 'DEFINITIVO', 'REFORMULADO', 'AJUSTE')),
    fuente               TEXT    NOT NULL,
    id_archivo           INTEGER REFERENCES archivos_fuente(id) ON DELETE CASCADE,
    UNIQUE (id_uni, anio, tipo, codigo_item, fuente)
);

CREATE INDEX IF NOT EXISTS ix_presupuesto_uni_anio ON presupuesto (id_uni, anio, tipo, nivel);
CREATE INDEX IF NOT EXISTS ix_presupuesto_codigo   ON presupuesto (codigo_item);

-- ---------------------------------------------------------------------
-- 4. Remuneraciones (módulo opcional, listo para ingesta futura)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS remuneraciones (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    id_uni              INTEGER NOT NULL REFERENCES universidades(id),
    anio                INTEGER NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    mes                 INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    estamento           TEXT    NOT NULL,
    tipo_contrato       TEXT    NOT NULL,
    remuneracion_bruta  REAL    NOT NULL CHECK (remuneracion_bruta >= 0),
    id_archivo          INTEGER REFERENCES archivos_fuente(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_remu_uni_periodo ON remuneraciones (id_uni, anio, mes);

-- ---------------------------------------------------------------------
-- 5. Clasificador presupuestario D.S. 180/1987 (Hacienda)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS clasificador_ds180 (
    tipo          TEXT NOT NULL CHECK (tipo IN ('INGRESO', 'GASTO')),
    codigo_grupo  TEXT NOT NULL,
    seccion       TEXT NOT NULL,
    denominacion  TEXT NOT NULL,
    grupo_kpi     TEXT NOT NULL,
    PRIMARY KEY (tipo, codigo_grupo)
);

-- ---------------------------------------------------------------------
-- 6. Proyecto de Ley de Presupuestos 2027 (Partida 09 - Cap. 90)
--    Subsecretaría de Educación Superior (montos en miles de pesos)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ley_presupuesto_2027 (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    partida            TEXT    NOT NULL DEFAULT '09',
    capitulo           TEXT    NOT NULL DEFAULT '90',
    programa           TEXT    NOT NULL,          -- '01', '02', '03'
    nombre_programa    TEXT    NOT NULL,
    tipo               TEXT    NOT NULL CHECK (tipo IN ('INGRESO', 'GASTO')),
    subtitulo          TEXT    NOT NULL,          -- ej. '24', '33', '09'
    item               TEXT    NOT NULL DEFAULT '',
    asignacion         TEXT    NOT NULL DEFAULT '',
    codigo_completo    TEXT    NOT NULL,          -- ej. '24', '24.03', '24.03.196'
    nivel              INTEGER NOT NULL CHECK (nivel IN (1, 2, 3)),
    denominacion       TEXT    NOT NULL,
    glosa              TEXT    NOT NULL DEFAULT '',
    monto_miles_pesos  INTEGER NOT NULL,
    aplica_cuech       INTEGER NOT NULL DEFAULT 0 CHECK (aplica_cuech IN (0, 1)),
    categoria_cuech    TEXT    NOT NULL DEFAULT 'OTROS',
    fuente             TEXT    NOT NULL DEFAULT 'Proyecto Ley Presupuestos 2027 - Partida 09 Cap. 90',
    id_archivo         INTEGER REFERENCES archivos_fuente(id) ON DELETE CASCADE,
    UNIQUE (programa, tipo, codigo_completo)
);

CREATE INDEX IF NOT EXISTS ix_ley2027_prog ON ley_presupuesto_2027 (programa, tipo, nivel);

-- =====================================================================
--  DATOS DE REFERENCIA
-- =====================================================================

-- 18 Universidades del Estado de Chile (CUECH)
INSERT OR IGNORE INTO universidades (id, nombre, sigla, region) VALUES
 ( 1, 'Universidad de Tarapacá',                                    'UTA',     'Arica y Parinacota'),
 ( 2, 'Universidad Arturo Prat',                                    'UNAP',    'Tarapacá'),
 ( 3, 'Universidad de Antofagasta',                                 'UA',      'Antofagasta'),
 ( 4, 'Universidad de Atacama',                                     'UDA',     'Atacama'),
 ( 5, 'Universidad de La Serena',                                   'ULS',     'Coquimbo'),
 ( 6, 'Universidad de Valparaíso',                                  'UV',      'Valparaíso'),
 ( 7, 'Universidad de Playa Ancha de Ciencias de la Educación',     'UPLA',    'Valparaíso'),
 ( 8, 'Universidad de Chile',                                       'UCH',     'Metropolitana de Santiago'),
 ( 9, 'Universidad de Santiago de Chile',                           'USACH',   'Metropolitana de Santiago'),
 (10, 'Universidad Metropolitana de Ciencias de la Educación',      'UMCE',    'Metropolitana de Santiago'),
 (11, 'Universidad Tecnológica Metropolitana',                      'UTEM',    'Metropolitana de Santiago'),
 (12, 'Universidad de O''Higgins',                                  'UOH',     'Libertador General Bernardo O''Higgins'),
 (13, 'Universidad de Talca',                                       'UTALCA',  'Maule'),
 (14, 'Universidad del Bío-Bío',                                    'UBB',     'Biobío'),
 (15, 'Universidad de La Frontera',                                 'UFRO',    'La Araucanía'),
 (16, 'Universidad de Los Lagos',                                   'ULAGOS',  'Los Lagos'),
 (17, 'Universidad de Aysén',                                       'UAYSEN',  'Aysén del General Carlos Ibáñez del Campo'),
 (18, 'Universidad de Magallanes',                                  'UMAG',    'Magallanes y de la Antártica Chilena');

-- Clasificador D.S. 180/1987 (8 grupos de Ingresos y 8 grupos de Gastos)
INSERT OR IGNORE INTO clasificador_ds180 (tipo, codigo_grupo, seccion, denominacion, grupo_kpi) VALUES
 ('INGRESO', '1', 'INGRESOS',          'Ingresos de Operación',               'INGRESOS_OPERACION'),
 ('INGRESO', '2', 'INGRESOS',          'Venta de Activos',                    'VENTA_ACTIVOS'),
 ('INGRESO', '3', 'INGRESOS',          'Transferencias',                      'TRANSFERENCIAS'),
 ('INGRESO', '4', 'INGRESOS',          'Endeudamiento',                       'ENDEUDAMIENTO'),
 ('INGRESO', '5', 'INGRESOS',          'Financiamiento Fiscal',               'FINANCIAMIENTO_FISCAL'),
 ('INGRESO', '6', 'INGRESOS',          'Recuperación de Otros Préstamos',     'OTROS_INGRESOS'),
 ('INGRESO', '7', 'INGRESOS',          'Otros Ingresos - Leyes Especiales',   'LEYES_ESPECIALES'),
 ('INGRESO', '8', 'INGRESOS',          'Saldo Inicial de Caja',               'SALDO_CAJA'),
 ('GASTO',   '1', 'A. DE OPERACIÓN',   'Gastos en Personal',                  'PERSONAL'),
 ('GASTO',   '2', 'A. DE OPERACIÓN',   'Compra de Bienes y Servicios',        'BIENES_SERVICIOS'),
 ('GASTO',   '3', 'A. DE OPERACIÓN',   'Transferencias',                      'TRANSFERENCIAS'),
 ('GASTO',   '4', 'B. DE INVERSIÓN',   'Inversión Real',                      'INVERSION_REAL'),
 ('GASTO',   '5', 'B. DE INVERSIÓN',   'Inversión Financiera',                'INVERSION_FINANCIERA'),
 ('GASTO',   '6', 'C. DE AMORTIZACIÓN','Servicio de la Deuda',                'AMORTIZACION'),
 ('GASTO',   '7', 'C. DE AMORTIZACIÓN','Compromisos Pendientes',              'AMORTIZACION'),
 ('GASTO',   '8', 'D. OTROS',          'Saldo Final de Caja',                 'SALDO_CAJA');

-- =====================================================================
--  VISTAS ANALÍTICAS
-- =====================================================================

-- 1. Totales anuales por universidad y tipo (solo nivel = 1 -> sin doble conteo)
DROP VIEW IF EXISTS v_totales_anuales;
CREATE VIEW v_totales_anuales AS
SELECT  u.id   AS id_uni,
        u.sigla,
        u.nombre,
        u.region,
        p.anio,
        p.tipo,
        p.version_presupuesto,
        p.unidad_original,
        p.fuente,
        ROUND(SUM(p.monto_miles_pesos), 3) AS total_miles_pesos
FROM presupuesto p
JOIN universidades u ON u.id = p.id_uni
WHERE p.nivel = 1
GROUP BY u.id, u.sigla, u.nombre, u.region, p.anio, p.tipo,
         p.version_presupuesto, p.unidad_original, p.fuente;

-- 2. Composición del gasto por grupo D.S. 180 (nivel = 1)
DROP VIEW IF EXISTS v_gasto_subtitulo;
CREATE VIEW v_gasto_subtitulo AS
SELECT  u.id   AS id_uni,
        u.sigla,
        u.nombre,
        u.region,
        p.anio,
        p.codigo_item AS codigo_grupo,
        COALESCE(c.seccion, 'OTROS')      AS seccion,
        COALESCE(c.denominacion, p.concepto) AS denominacion,
        COALESCE(c.grupo_kpi, 'OTROS')    AS grupo_kpi,
        ROUND(SUM(p.monto_miles_pesos), 3) AS monto_miles_pesos
FROM presupuesto p
JOIN universidades u ON u.id = p.id_uni
LEFT JOIN clasificador_ds180 c
       ON c.tipo = 'GASTO' AND c.codigo_grupo = p.codigo_item
WHERE p.tipo = 'GASTO' AND p.nivel = 1
GROUP BY u.id, u.sigla, u.nombre, u.region, p.anio, p.codigo_item,
         c.seccion, c.denominacion, p.concepto, c.grupo_kpi;

-- 3. Composición de ingresos por grupo D.S. 180 (nivel = 1)
DROP VIEW IF EXISTS v_ingreso_subtitulo;
CREATE VIEW v_ingreso_subtitulo AS
SELECT  u.id   AS id_uni,
        u.sigla,
        u.nombre,
        u.region,
        p.anio,
        p.codigo_item AS codigo_grupo,
        COALESCE(c.denominacion, p.concepto) AS denominacion,
        COALESCE(c.grupo_kpi, 'OTROS')    AS grupo_kpi,
        ROUND(SUM(p.monto_miles_pesos), 3) AS monto_miles_pesos
FROM presupuesto p
JOIN universidades u ON u.id = p.id_uni
LEFT JOIN clasificador_ds180 c
       ON c.tipo = 'INGRESO' AND c.codigo_grupo = p.codigo_item
WHERE p.tipo = 'INGRESO' AND p.nivel = 1
GROUP BY u.id, u.sigla, u.nombre, u.region, p.anio, p.codigo_item,
         c.denominacion, p.concepto, c.grupo_kpi;

-- 4. Comparativo 2025 vs 2026 por universidad (KPIs clave)
DROP VIEW IF EXISTS v_comparativo_2025_2026;
CREATE VIEW v_comparativo_2025_2026 AS
WITH base AS (
    SELECT  u.id AS id_uni,
            u.sigla,
            u.nombre,
            u.region,
            SUM(CASE WHEN p.anio = 2025 AND p.tipo = 'INGRESO' THEN p.monto_miles_pesos ELSE 0 END) AS ingresos_2025,
            SUM(CASE WHEN p.anio = 2026 AND p.tipo = 'INGRESO' THEN p.monto_miles_pesos ELSE 0 END) AS ingresos_2026,
            SUM(CASE WHEN p.anio = 2025 AND p.tipo = 'GASTO'   THEN p.monto_miles_pesos ELSE 0 END) AS gastos_2025,
            SUM(CASE WHEN p.anio = 2026 AND p.tipo = 'GASTO'   THEN p.monto_miles_pesos ELSE 0 END) AS gastos_2026,
            SUM(CASE WHEN p.anio = 2025 AND p.tipo = 'GASTO' AND p.codigo_item = '1' THEN p.monto_miles_pesos ELSE 0 END) AS personal_2025,
            SUM(CASE WHEN p.anio = 2026 AND p.tipo = 'GASTO' AND p.codigo_item = '1' THEN p.monto_miles_pesos ELSE 0 END) AS personal_2026,
            SUM(CASE WHEN p.anio = 2025 AND p.tipo = 'GASTO' AND p.codigo_item = '2' THEN p.monto_miles_pesos ELSE 0 END) AS bienes_serv_2025,
            SUM(CASE WHEN p.anio = 2026 AND p.tipo = 'GASTO' AND p.codigo_item = '2' THEN p.monto_miles_pesos ELSE 0 END) AS bienes_serv_2026,
            SUM(CASE WHEN p.anio = 2025 AND p.tipo = 'GASTO' AND p.codigo_item = '4' THEN p.monto_miles_pesos ELSE 0 END) AS inv_real_2025,
            SUM(CASE WHEN p.anio = 2026 AND p.tipo = 'GASTO' AND p.codigo_item = '4' THEN p.monto_miles_pesos ELSE 0 END) AS inv_real_2026,
            MAX(CASE WHEN p.anio = 2025 THEN p.version_presupuesto END) AS version_2025,
            MAX(CASE WHEN p.anio = 2026 THEN p.version_presupuesto END) AS version_2026
    FROM universidades u
    LEFT JOIN presupuesto p ON p.id_uni = u.id AND p.nivel = 1
    GROUP BY u.id, u.sigla, u.nombre, u.region
)
SELECT  *,
        ROUND(gastos_2026 - gastos_2025, 3) AS var_abs_gastos,
        CASE WHEN gastos_2025 > 0 THEN ROUND(((gastos_2026 - gastos_2025) / gastos_2025) * 100.0, 2) END AS var_pct_gastos,
        CASE WHEN personal_2025 > 0 THEN ROUND(((personal_2026 - personal_2025) / personal_2025) * 100.0, 2) END AS var_pct_personal,
        CASE WHEN inv_real_2025 > 0 THEN ROUND(((inv_real_2026 - inv_real_2025) / inv_real_2025) * 100.0, 2) END AS var_pct_inv_real
FROM base;

-- 5. Resumen remuneraciones (módulo opcional)
DROP VIEW IF EXISTS v_remuneraciones_resumen;
CREATE VIEW v_remuneraciones_resumen AS
SELECT  u.sigla,
        r.id_uni,
        r.anio,
        r.mes,
        r.estamento,
        r.tipo_contrato,
        COUNT(*)                  AS n_registros,
        SUM(r.remuneracion_bruta) AS total_bruto,
        AVG(r.remuneracion_bruta) AS promedio_bruto
FROM remuneraciones r
JOIN universidades u ON u.id = r.id_uni
GROUP BY u.sigla, r.id_uni, r.anio, r.mes, r.estamento, r.tipo_contrato;
