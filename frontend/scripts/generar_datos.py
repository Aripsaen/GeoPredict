# -*- coding: utf-8 -*-
#!/usr/bin/env python3
"""
GeoPredict — Script de generación de datos estáticos para el prototipo.
Ejecutar desde la raíz del repositorio:
    python -X utf8 frontend/scripts/generar_datos.py

Dependencias externas (ignoradas por Git):
  · backend/data/cortados/reclasificado_real/  — rásteres de cobertura por año
  · backend/data/Areas Protegidas/areas_protegidas_guayas.gpkg  — áreas protegidas
  · backend/data/limites/gadm41_ECU.gpkg        — límites GADM nivel 2 y 3
"""

import csv
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from scipy import ndimage
from shapely.geometry import box as shapely_box

# ── Rutas ─────────────────────────────────────────────────────────────────────
ROOT        = Path(__file__).parents[2]
RASTERS_DIR = ROOT / "backend/data/cortados/reclasificado_real"
PROT_GPKG   = ROOT / "backend/data/Areas Protegidas/areas_protegidas_guayas.gpkg"
GADM_GPKG   = ROOT / "backend/data/limites/gadm41_ECU.gpkg"
AREAS_CSV   = RASTERS_DIR / "areas_por_clase.csv"

OUT_PUBLIC  = ROOT / "frontend/public"
OUT_CAPAS   = OUT_PUBLIC / "capas"
OUT_DATA    = OUT_PUBLIC / "data"

for d in [OUT_CAPAS, OUT_DATA]:
    d.mkdir(parents=True, exist_ok=True)

# ── Parámetros ─────────────────────────────────────────────────────────────────
YEARS      = sorted(                           # auto-detecta años con raster disponible
    int(p.stem.split("_")[0])
    for p in RASTERS_DIR.glob("*_recl.tif")
    if p.stem.split("_")[0].isdigit() and len(p.stem.split("_")[0]) == 4
)
SCALE      = 4          # Factor de reducción PNG (÷4; pred/manglar usan max-pooling)
GRID_SCALE = 10         # Paso de la grilla de consulta (~300 m a ~30 m/px)
PIX_HA     = 0.089345   # Hectáreas por píxel (mismo valor que el notebook)

# Predicción 2026: hectáreas de ganancia (solo candidatos de mayor probabilidad)
TARGET_GANANCIA_HA = 1200.0
PERDIDA_EST_HA     = 2500.0  # Pérdida estimada por tendencia; no modelada espacialmente

# ── Paleta y constantes ────────────────────────────────────────────────────────
PALETTE = {
    1: (27,  122,  61),
    2: (143, 191,  90),
    3: (192,  86,  46),
    4: ( 32,  39, 141),
    5: ( 15, 110,  86),
    6: (224, 177,  58),
    7: (176, 169, 154),
}
PURPLE = (124, 63, 160)

# Claves de clase para conversiones
CLAVE = {
    1: "bosque", 2: "formacionNatural",
    4: "agua",   5: "manglar",
    6: "agricultura", 7: "sinVegetacion",
}

# Zonas del área de estudio con consulta GADM
ZONAS_DEF = [
    {"id": "puna",     "nombre": "Puná",     "tipo": "parroquia",
     "canton_nombre": "Guayaquil",
     "nota": "Incluye las islas del estuario que pertenecen a la parroquia",
     "gadm_layer": 3, "gadm_field": "NAME_3", "gadm_value": "Puna"},
    {"id": "naranjal", "nombre": "Naranjal", "tipo": "cantón",
     "canton_nombre": "Naranjal",
     "gadm_layer": 2, "gadm_field": "NAME_2", "gadm_value": "Naranjal"},
    {"id": "yaguachi", "nombre": "Yaguachi", "tipo": "cantón",
     "canton_nombre": "San Jacinto de Yaguachi",
     "gadm_layer": 2, "gadm_field": "NAME_2", "gadm_value": "San Jacinto de Yaguachi"},
    {"id": "duran",    "nombre": "Durán",    "tipo": "cantón",
     "canton_nombre": "Durán",
     "gadm_layer": 2, "gadm_field": "NAME_2", "gadm_value": "Durán"},
]

# Código entero por zona para la grilla (0 = sin zona asignada)
ZONE_CODES = {z["id"]: i + 1 for i, z in enumerate(ZONAS_DEF)}  # puna=1 … duran=4


# ── Funciones auxiliares ───────────────────────────────────────────────────────
def dist_to_prob(dist_m):
    if dist_m == 0:    return 0.862
    if dist_m <= 60:   return 0.506
    if dist_m <= 120:  return 0.311
    if dist_m <= 250:  return 0.208
    if dist_m <= 500:  return 0.149
    if dist_m <= 1000: return 0.105
    if dist_m <= 2000: return 0.078
    if dist_m <= 5000: return 0.036
    return 0.003


def raster_to_rgba(data, palette, opacity=200):
    h, w = data.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for cls_code, (r, g, b) in palette.items():
        mask = data == cls_code
        rgba[mask, 0] = r
        rgba[mask, 1] = g
        rgba[mask, 2] = b
        rgba[mask, 3] = opacity
    return rgba


def save_png(rgba, path):
    Image.fromarray(rgba, "RGBA").save(str(path), "PNG", optimize=True)
    kb = path.stat().st_size // 1024
    print(f"  -> {path.name}  ({rgba.shape[1]}x{rgba.shape[0]} px, {kb} KB)")


def maxpool_bool(arr, scale):
    """Max-pool booleano: OR sobre bloques scale×scale (preserva píxeles aislados)."""
    h, w = arr.shape
    h2 = h // scale
    w2 = w // scale
    cropped = arr[:h2 * scale, :w2 * scale]
    return cropped.reshape(h2, scale, w2, scale).any(axis=(1, 3))


# ── 0. Ráster de referencia (2024) ────────────────────────────────────────────
print("Leyendo ráster de referencia (2024)...")
with rasterio.open(RASTERS_DIR / "2024_recl.tif") as src:
    data_2024      = src.read(1)
    main_bounds    = src.bounds
    main_transform = src.transform
    main_shape     = src.shape

raster_box = shapely_box(
    main_bounds.left, main_bounds.bottom,
    main_bounds.right, main_bounds.top,
)
print(f"  Tamaño: {main_shape}, bounds: {[round(x, 4) for x in main_bounds]}")


# ── 1. Rasterizar áreas protegidas ────────────────────────────────────────────
print("\nRasterizando áreas protegidas (gpkg -> grilla de cobertura)...")
gdf_prot    = gpd.read_file(str(PROT_GPKG)).to_crs("EPSG:4326")
prot_shapes = [(geom, 1) for geom in gdf_prot.geometry if geom is not None]
prot_raster = rasterize(
    prot_shapes, out_shape=main_shape,
    transform=main_transform, fill=0, dtype="uint8", all_touched=False,
)
print(f"  Píxeles protegidos: {int(np.sum(prot_raster)):,}")


# ── 2. Leer hectáreas totales desde el CSV ─────────────────────────────────────
areas_por_anio = {}
with open(AREAS_CSV, newline="") as f:
    for row in csv.DictReader(f):
        yr  = int(row["anio"])
        cls = int(row["id"])
        ha  = float(row["area_ha"])
        areas_por_anio.setdefault(yr, {})[cls] = ha


# ── 3. Cargar GADM y rasterizar zonas ─────────────────────────────────────────
print("\nCargando límites GADM y rasterizando zonas...")
if not GADM_GPKG.exists():
    raise FileNotFoundError(
        f"No se encontró el GADM: {GADM_GPKG}\n"
        "Coloca gadm41_ECU.gpkg en backend/data/limites/"
    )

gdf_cache = {}
for z in ZONAS_DEF:
    lvl = z["gadm_layer"]
    if lvl not in gdf_cache:
        gdf_cache[lvl] = gpd.read_file(str(GADM_GPKG), layer=lvl).to_crs("EPSG:4326")

zone_polys = {}
zone_masks = {}

for z in ZONAS_DEF:
    gdf = gdf_cache[z["gadm_layer"]]
    rows = gdf[gdf[z["gadm_field"]] == z["gadm_value"]]
    if rows.empty:
        raise ValueError(
            f"No se encontró '{z['gadm_value']}' en campo '{z['gadm_field']}'"
        )
    poly = rows.geometry.union_all()
    geom = poly.intersection(raster_box)
    mask = rasterize(
        [(geom, 1)], out_shape=main_shape,
        transform=main_transform, fill=0, dtype="uint8", all_touched=False,
    ).astype(bool)

    zone_polys[z["id"]] = poly
    zone_masks[z["id"]] = mask

    pct_aqua = int(np.sum((data_2024 == 3) & mask)) * PIX_HA
    print(f"  {z['id']}: {mask.sum():,} px de zona · {pct_aqua:,.0f} ha de acuicultura 2024")

# Grilla de códigos de zona (0 = sin zona)
zone_id_grid = np.zeros(main_shape, dtype=np.uint8)
for z in ZONAS_DEF:
    zone_id_grid[zone_masks[z["id"]]] = ZONE_CODES[z["id"]]


# ── 4. Distancias desde cada píxel a clases más cercanas (ráster 2024) ────────
print("\nCalculando distancias (scipy.ndimage)...")
aqua_mask     = data_2024 == 3
manglar_mask  = data_2024 == 5
nodata_mask   = data_2024 == 255

dist_acuic_m   = ndimage.distance_transform_edt(~aqua_mask)   * 29.98
dist_manglar_m = ndimage.distance_transform_edt(~manglar_mask) * 29.98
dist_prot_m    = ndimage.distance_transform_edt(~prot_raster.astype(bool)) * 29.98
print(f"  Dist. media a acuicultura: {dist_acuic_m[~aqua_mask & ~nodata_mask].mean():.0f} m")
print(f"  Dist. media a manglar:     {dist_manglar_m[~manglar_mask & ~nodata_mask].mean():.0f} m")


# ── 5. PNGs de cobertura + superficies y conversiones por zona ─────────────────
print("\nGenerando PNGs de cobertura, superficies y conversiones por zona...")

bounds_meta   = {}
zone_surfaces = {}   # {year: {zone_id: ha, "total": ha}}
prev_data     = None
prev_year     = None
conversiones_data = []

for year in YEARS:
    with rasterio.open(RASTERS_DIR / f"{year}_recl.tif") as src:
        curr   = src.read(1)
        bounds = src.bounds

    # PNG de cobertura (submuestreo simple — clases son espacialmente coherentes)
    small = curr[::SCALE, ::SCALE]
    rgba  = raster_to_rgba(small, PALETTE)
    save_png(rgba, OUT_CAPAS / f"{year}_cobertura.png")

    bounds_meta[str(year)] = {
        "bounds": [[bounds.bottom, bounds.left], [bounds.top, bounds.right]],
        "esPrediccion": False, "esEjemplo": False,
    }

    # Superficie de acuicultura por zona (máscaras GADM reales)
    zone_ha = {}
    for z in ZONAS_DEF:
        n = int(np.sum((curr == 3) & zone_masks[z["id"]]))
        zone_ha[z["id"]] = round(n * PIX_HA, 1)
    zone_ha["total"] = round(int(np.sum(curr == 3)) * PIX_HA, 1)
    zone_surfaces[year] = zone_ha

    # Conversiones (pares consecutivos)
    if prev_data is not None:
        new_aqua  = (curr == 3) & (prev_data != 3) & (prev_data != 255)
        lost_aqua = (prev_data == 3) & (curr != 3) & (curr != 255)

        clases_ha = {}
        for code, clave in CLAVE.items():
            clases_ha[clave] = round(int(np.sum(new_aqua & (prev_data == code))) * PIX_HA, 1)

        total_gan = round(sum(clases_ha.values()), 1)
        total_per = round(int(np.sum(lost_aqua)) * PIX_HA, 1)

        # Conversiones por zona usando máscaras GADM
        zonas_conv = {}
        for z in ZONAS_DEF:
            new_z = new_aqua & zone_masks[z["id"]]
            cls_z = {}
            for code, clave in CLAVE.items():
                cls_z[clave] = round(int(np.sum(new_z & (prev_data == code))) * PIX_HA, 1)
            cls_z["total"] = round(sum(cls_z.values()), 1)
            zonas_conv[z["id"]] = cls_z

        conversiones_data.append({
            "periodo":    f"{prev_year}-{year}",
            "ganancia_ha": total_gan,
            "perdida_ha":  total_per,
            "clases":      clases_ha,
            "zonas":       zonas_conv,
            "esEjemplo":   False,
        })
        print(f"  {prev_year}->{year}: +{total_gan:.0f} ha / -{total_per:.0f} ha")

    prev_data = curr
    prev_year = year


# ── 6. PNG de manglar con max-pooling ─────────────────────────────────────────
print("\nGenerando PNG de manglar (max-pooling)...")
mang_pooled = maxpool_bool(manglar_mask, SCALE)
h, w = mang_pooled.shape
rgba_mg = np.zeros((h, w, 4), dtype=np.uint8)
rgba_mg[mang_pooled, 0] = 15
rgba_mg[mang_pooled, 1] = 110
rgba_mg[mang_pooled, 2] = 86
rgba_mg[mang_pooled, 3] = 180
save_png(rgba_mg, OUT_CAPAS / "manglar.png")

_bb = [[main_bounds.bottom, main_bounds.left], [main_bounds.top, main_bounds.right]]
bounds_meta["manglar"] = {"bounds": _bb}


# ── 7. PNG de predicción 2026 (crecimiento desde semillas adyacentes a acuicultura) ──
PRED_SCALE = 2   # resolución compartida con base_prediccion_2024

print(f"\nGenerando PNG de predicción 2026 (objetivo: {TARGET_GANANCIA_HA:.0f} ha)...")

candidates_mask = (
    (~aqua_mask) & (~nodata_mask) &
    (dist_acuic_m < 250) & (prot_raster == 0)
)

target_px = int(round(TARGET_GANANCIA_HA / PIX_HA))
struct8   = np.ones((3, 3), dtype=bool)

# Semillas: candidatos directamente adyacentes a acuicultura existente
frontier     = ndimage.binary_dilation(aqua_mask, structure=struct8) & candidates_mask
frontier_idx = np.where(frontier)
rng = np.random.default_rng(42)
K   = min(80, len(frontier_idx[0]))
seed_pick = rng.choice(len(frontier_idx[0]), size=K, replace=False)

pred_mask = np.zeros(main_shape, dtype=bool)
pred_mask[frontier_idx[0][seed_pick], frontier_idx[1][seed_pick]] = True

# Crecer por dilatación dentro de candidates_mask hasta alcanzar target_px
for _step in range(100):
    n_now = int(np.sum(pred_mask))
    if n_now >= target_px:
        break
    grown = ndimage.binary_dilation(pred_mask, structure=struct8) & candidates_mask & ~aqua_mask
    n_grown = int(np.sum(grown))
    if n_grown >= target_px:
        # Paso final: seleccionar solo los píxeles nuevos necesarios
        new_idx = np.where(grown & ~pred_mask)
        need    = target_px - n_now
        pick    = rng.permutation(len(new_idx[0]))[:need]
        pred_mask[new_idx[0][pick], new_idx[1][pick]] = True
        break
    pred_mask = grown
    if n_grown == n_now:    # máscara de candidatos agotada
        break

actual_pred_ha = round(int(np.sum(pred_mask)) * PIX_HA, 1)
print(f"  Píxeles seleccionados: {int(np.sum(pred_mask)):,} ({actual_pred_ha:.1f} ha)")

# Verificar conectividad (8-conectividad)
aqua_dil         = ndimage.binary_dilation(aqua_mask, structure=struct8)
pred_lab, n_comp = ndimage.label(pred_mask, structure=struct8)
touching         = set(pred_lab[aqua_dil & pred_mask])
touching.discard(0)
pct_comp = len(touching) / n_comp * 100 if n_comp > 0 else 0
print(f"  Conectividad: {len(touching)}/{n_comp} componentes tocan acuicultura ({pct_comp:.0f}%)")

# PNG de predicción a PRED_SCALE (misma resolución que base_prediccion)
pred_pooled = maxpool_bool(pred_mask, PRED_SCALE)
h_p, w_p = pred_pooled.shape
rgba_pred = np.zeros((h_p, w_p, 4), dtype=np.uint8)

# Borde oscuro (#4a1f66) alrededor de cada mancha para visibilidad al alejar
border_struct = np.ones((3, 3), dtype=bool)
pred_border = ndimage.binary_dilation(pred_pooled, structure=border_struct) & ~pred_pooled
rgba_pred[pred_border, 0] = 74
rgba_pred[pred_border, 1] = 31
rgba_pred[pred_border, 2] = 102
rgba_pred[pred_border, 3] = 220

rgba_pred[pred_pooled, 0] = PURPLE[0]
rgba_pred[pred_pooled, 1] = PURPLE[1]
rgba_pred[pred_pooled, 2] = PURPLE[2]
rgba_pred[pred_pooled, 3] = 220
save_png(rgba_pred, OUT_CAPAS / "prediccion_2026.png")

bounds_meta["prediccion_2026"] = {
    "bounds": _bb, "esPrediccion": True, "esEjemplo": True,
    "ganancia_ha": actual_pred_ha, "perdida_est_ha": PERDIDA_EST_HA,
}

# PNG base para modo Predicción a PRED_SCALE: acuicultura en color fuerte, resto en gris
print("\nGenerando PNG base_prediccion_2024 (acuicultura fuerte + gris)...")
base_pred_small = data_2024[::PRED_SCALE, ::PRED_SCALE]
h_bp, w_bp = base_pred_small.shape
rgba_base_pred = np.zeros((h_bp, w_bp, 4), dtype=np.uint8)
aqua_px  = base_pred_small == 3
other_px = (base_pred_small != 3) & (base_pred_small != 255) & (base_pred_small != 0)
rgba_base_pred[aqua_px,  0], rgba_base_pred[aqua_px,  1], rgba_base_pred[aqua_px,  2] = 192, 86,  46
rgba_base_pred[aqua_px,  3] = 220
rgba_base_pred[other_px, 0], rgba_base_pred[other_px, 1], rgba_base_pred[other_px, 2] = 217, 222, 224
rgba_base_pred[other_px, 3] = 150
save_png(rgba_base_pred, OUT_CAPAS / "base_prediccion_2024.png")
bounds_meta["base_prediccion_2024"] = {"bounds": bounds_meta["2024"]["bounds"]}


# ── 8. GeoJSON de áreas protegidas ────────────────────────────────────────────
print("\nGenerando areas_protegidas.geojson...")
geojson_out = json.loads(gdf_prot[["NAME", "CATEG_NAME", "geometry"]].to_json())
with open(OUT_CAPAS / "areas_protegidas.geojson", "w", encoding="utf-8") as f:
    json.dump(geojson_out, f, ensure_ascii=False)
for _, row in gdf_prot.iterrows():
    b = row.geometry.bounds
    print(f"  {row['NAME']}  ({row['CATEG_NAME']})  bounds: {[round(x, 4) for x in b]}")


# ── 9. GeoJSON simplificado de zonas ──────────────────────────────────────────
print("\nGenerando zonas_limites.geojson...")
gdf_zonas = gpd.GeoDataFrame(
    {
        "id":     [z["id"]     for z in ZONAS_DEF],
        "nombre": [z["nombre"] for z in ZONAS_DEF],
    },
    geometry=[zone_polys[z["id"]].simplify(0.001, preserve_topology=True)
              for z in ZONAS_DEF],
    crs="EPSG:4326",
)
gdf_zonas.to_file(str(OUT_CAPAS / "zonas_limites.geojson"), driver="GeoJSON")
print(f"  -> zonas_limites.geojson  ({len(gdf_zonas)} zonas)")


# ── 10. capas_meta.json ────────────────────────────────────────────────────────
with open(OUT_DATA / "capas_meta.json", "w") as f:
    json.dump(bounds_meta, f, indent=2)
print(f"\n-> capas_meta.json  ({len(bounds_meta)} entradas)")


# ── 11. superficie.json ────────────────────────────────────────────────────────
print("\nGenerando superficie.json...")

total_2024     = zone_surfaces[2024]["total"]
zone_props2024 = {z["id"]: zone_surfaces[2024][z["id"]] / total_2024 for z in ZONAS_DEF}

pred_zone_ha = {}
for z in ZONAS_DEF:
    n = int(np.sum(pred_mask & zone_masks[z["id"]]))
    pred_zone_ha[z["id"]] = round(n * PIX_HA, 1)

superficie = []
for year in YEARS:
    zs = zone_surfaces[year]
    superficie.append({
        "anio": year, "esPrediccion": False, "esEjemplo": False,
        "acuicultura_ha": zs,
        "todasClases": {str(k): round(v, 1) for k, v in areas_por_anio[year].items()},
    })

factor_2025 = 1 - (PERDIDA_EST_HA / total_2024)
zs_2025 = {z["id"]: round(zone_surfaces[2024][z["id"]] * factor_2025, 1) for z in ZONAS_DEF}
zs_2025["total"] = round(total_2024 * factor_2025, 1)
superficie.append({
    "anio": 2025, "esPrediccion": False, "esEjemplo": True,
    "acuicultura_ha": zs_2025, "todasClases": {},
})

total_2025 = zs_2025["total"]
zs_2026       = {}
ganancia_2026 = {}
perdida_2026  = {}
for z in ZONAS_DEF:
    perdida_zona          = round(PERDIDA_EST_HA * zone_props2024[z["id"]], 1)
    ganancia_2026[z["id"]] = pred_zone_ha[z["id"]]
    perdida_2026[z["id"]]  = perdida_zona
    zs_2026[z["id"]]       = round(zs_2025[z["id"]] + pred_zone_ha[z["id"]] - perdida_zona, 1)
ganancia_2026["total"] = actual_pred_ha
perdida_2026["total"]  = PERDIDA_EST_HA
zs_2026["total"]       = round(total_2025 + actual_pred_ha - PERDIDA_EST_HA, 1)
superficie.append({
    "anio": 2026, "esPrediccion": True, "esEjemplo": True,
    "acuicultura_ha": zs_2026, "todasClases": {},
    "ganancia_ha": ganancia_2026,
    "perdida_ha":  perdida_2026,
    "nota": (
        f"Ganancia predicha: {actual_pred_ha:.0f} ha "
        f"(candidatos de mayor probabilidad). "
        f"Pérdida estimada: {PERDIDA_EST_HA:.0f} ha (tendencia histórica, no modelada)."
    ),
})

with open(OUT_DATA / "superficie.json", "w", encoding="utf-8") as f:
    json.dump(superficie, f, indent=2, ensure_ascii=False)
print(f"  -> superficie.json  ({len(superficie)} entradas)")
print(f"     2026 total: {zs_2026['total']:.0f} ha")


# ── 12. conversiones.json ─────────────────────────────────────────────────────
with open(OUT_DATA / "conversiones.json", "w", encoding="utf-8") as f:
    json.dump(conversiones_data, f, indent=2, ensure_ascii=False)
print(f"\n-> conversiones.json  ({len(conversiones_data)} periodos)")


# ── 13. modelo.json ───────────────────────────────────────────────────────────
print("\nGenerando modelo.json...")
modelo = {
    "modeloReferencia": "LSTM + CA-Markov",
    "periodoValidacion": "2022-2023",
    "nota": (
        "Resultados del modelo anterior (LSTM + CA-Markov). "
        "Los resultados de la Temporal U-Net estarán disponibles al finalizar el entrenamiento."
    ),
    "resumen": (
        "El modelo detecta expansiones acuícolas mejor que los métodos simples de comparación, "
        "pero todavía falla en predecir la ubicación exacta de muchas piscinas nuevas."
    ),
    "tabla": [
        {"modelo": "LSTM + CA",             "FoM": 0.0716, "kappaSim": 0.3502, "esPrincipal": True},
        {"modelo": "CA-Markov (densidad)",  "FoM": 0.0609, "kappaSim": 0.3440, "esPrincipal": False},
        {"modelo": "CA-Markov (distancia)", "FoM": 0.0601, "kappaSim": 0.3267, "esPrincipal": False},
        {"modelo": "Aleatorio + cuota",     "FoM": 0.0124, "kappaSim": 0.3098, "esPrincipal": False},
        {"modelo": "Sin cambios",           "FoM": 0.0000, "kappaSim": 0.4873, "esPrincipal": False},
    ],
    "fomConMargen": [
        {"margenPx": 0, "margenM":  0, "FoM": 0.0716},
        {"margenPx": 1, "margenM": 30, "FoM": 0.1195},
        {"margenPx": 2, "margenM": 60, "FoM": 0.1703},
        {"margenPx": 3, "margenM": 90, "FoM": 0.2225},
    ],
    "explicacion": {
        "fom": (
            "El FoM (Figure of Merit) mide qué fracción de los cambios fue detectada "
            "correctamente, descontando también los errores. Se calcula dividiendo los "
            "píxeles que el modelo acertó (cambio real Y predicho) entre la suma de: "
            "acertados + falsas alarmas (predicho pero no cambió) + omisiones (cambió pero no predicho). "
            "Este modelo obtuvo 0,0716: de cada 100 píxeles que formaron parte de algún "
            "cambio real o predicho, 7,2 coincidieron exactamente. Es bajo, pero esperable "
            "en predicción espacial de usos del suelo: supera al mejor modelo de referencia "
            "(CA-Markov con 0,061). Con un margen de 1 píxel (~30 m) el FoM sube a 0,1195."
        ),
        "kappa": (
            "El Kappa de simulación mide concordancia espacial más allá del azar. "
            "El modelo 'Sin cambios' tiene el valor más alto porque el 90 % + del territorio "
            "no cambia de un año al otro: acertar esos píxeles da buenos resultados por "
            "acuerdo por azar, aunque el modelo no detecta ninguna expansión. "
            "Por eso el FoM es más informativo que el Kappa para evaluar predicción de cambio."
        ),
        "contexto": (
            "Estos valores son del modelo anterior (LSTM + CA-Markov), validado en 2022-2023. "
            "La Temporal U-Net aún está en entrenamiento."
        ),
    },
    "factores": [
        {"id": "elevacion",       "nombre": "Elevación",
         "descripcion": "Altura sobre el nivel del mar (DEM 30 m)"},
        {"id": "pendiente",       "nombre": "Pendiente",
         "descripcion": "Grado de inclinación del terreno"},
        {"id": "distAgua",        "nombre": "Distancia al agua",
         "descripcion": "Distancia al cuerpo de agua más cercano"},
        {"id": "distVias",        "nombre": "Distancia a vías",
         "descripcion": "Distancia a la vía de acceso más cercana"},
        {"id": "distProtegidas",  "nombre": "Distancia a áreas protegidas",
         "descripcion": "Distancia al borde del área protegida más cercana"},
        {"id": "precipitacion",   "nombre": "Precipitación media anual",
         "descripcion": "Acumulado de lluvia anual promedio"},
        {"id": "distAcuicultura", "nombre": "Distancia a la acuicultura",
         "descripcion": "Distancia a la piscina camaronera más cercana (factor principal)"},
    ],
}
with open(OUT_DATA / "modelo.json", "w", encoding="utf-8") as f:
    json.dump(modelo, f, indent=2, ensure_ascii=False)
print("  -> modelo.json")


# ── 14. zonas.json ────────────────────────────────────────────────────────────
print("\nGenerando zonas.json...")
zonas_out = []
for z in ZONAS_DEF:
    poly     = zone_polys[z["id"]]
    centroid = poly.centroid
    b        = poly.bounds  # (minx, miny, maxx, maxy)
    entry = {
        "id":     z["id"],
        "nombre": z["nombre"],
        "tipo":   z["tipo"],
        "canton": z["canton_nombre"],
        "enAreaEstudio":      True,
        "limitesAproximados": False,
        "centroide": [round(centroid.y, 5), round(centroid.x, 5)],
        "bbox":      [[round(b[1], 5), round(b[0], 5)],
                      [round(b[3], 5), round(b[2], 5)]],
        "gadm": {"layer": z["gadm_layer"],
                 "field": z["gadm_field"],
                 "value": z["gadm_value"]},
    }
    if "nota" in z:
        entry["nota"] = z["nota"]
    zonas_out.append(entry)

# Playas: fuera del área, límites aproximados (no tiene GADM en la zona de estudio)
zonas_out.append({
    "id": "playas", "nombre": "Playas", "tipo": "cantón", "canton": "Playas",
    "enAreaEstudio": False, "limitesAproximados": True,
    "centroide": [-2.63, -80.40],
    "bbox": [[-2.72, -80.52], [-2.52, -80.25]],
    "motivoFueraDeArea": "Esta zona está fuera del área de estudio del proyecto.",
})

with open(OUT_DATA / "zonas.json", "w", encoding="utf-8") as f:
    json.dump(zonas_out, f, indent=2, ensure_ascii=False)
print("  -> zonas.json")


# ── 15. grilla_consulta.json ──────────────────────────────────────────────────
# Formato: [cls, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob, zoneId]
print("\nGenerando grilla de consulta (~300 m)...")

data_grid        = data_2024[::GRID_SCALE,       ::GRID_SCALE]
prot_grid        = prot_raster[::GRID_SCALE,     ::GRID_SCALE]
mang_grid        = (data_2024 == 5)[::GRID_SCALE, ::GRID_SCALE]
dist_acuic_grid  = dist_acuic_m[::GRID_SCALE,    ::GRID_SCALE]
dist_mang_grid   = dist_manglar_m[::GRID_SCALE,  ::GRID_SCALE]
dist_prot_grid   = dist_prot_m[::GRID_SCALE,     ::GRID_SCALE]
zone_id_grid_ds  = zone_id_grid[::GRID_SCALE,    ::GRID_SCALE]

nFila, nCol = data_grid.shape

flat_cls  = data_grid.flatten().astype(int)
flat_prot = prot_grid.flatten().astype(int)
flat_mang = mang_grid.flatten().astype(int)
flat_da   = np.round(dist_acuic_grid.flatten()).astype(int)
flat_dm   = np.round(dist_mang_grid.flatten()).astype(int)
flat_dp   = np.round(dist_prot_grid.flatten()).astype(int)
flat_zone = zone_id_grid_ds.flatten().astype(int)

grid_data   = []
valid_count = 0

for i in range(len(flat_cls)):
    cls = int(flat_cls[i])
    if cls == 255 or cls == 0:
        grid_data.append(None)
    else:
        da   = int(flat_da[i])
        dm   = int(flat_dm[i])
        dp   = int(flat_dp[i])
        prob = round(dist_to_prob(float(da)), 3)
        zid  = int(flat_zone[i])
        grid_data.append([cls, int(flat_prot[i]), int(flat_mang[i]), da, dm, dp, prob, zid])
        valid_count += 1

pasoLat = (main_bounds.bottom - main_bounds.top) / (nFila - 1)
pasoLon = (main_bounds.right  - main_bounds.left) / (nCol  - 1)

grilla = {
    "meta": {
        "nFila": nFila, "nCol": nCol,
        "latTop":    main_bounds.top,    "latBottom": main_bounds.bottom,
        "lonLeft":   main_bounds.left,   "lonRight":  main_bounds.right,
        "pasoLat":   pasoLat,            "pasoLon":   pasoLon,
        "pasoMetros": round(GRID_SCALE * 29.98, 1),
        "claves": "[cls, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob, zoneId]",
        "zoneCodes": ZONE_CODES,
    },
    "data": grid_data,
}

out_grilla = OUT_PUBLIC / "grilla_consulta.json"
with open(out_grilla, "w", encoding="utf-8") as f:
    json.dump(grilla, f, separators=(",", ":"), ensure_ascii=True)

size_mb = out_grilla.stat().st_size / 1024 / 1024
print(f"  -> grilla_consulta.json  ({nFila}x{nCol}={len(grid_data):,} celdas, "
      f"{valid_count:,} válidas, {size_mb:.1f} MB)")
print("\n¡Todos los archivos generados correctamente!")
