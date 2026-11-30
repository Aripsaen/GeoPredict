# -*- coding: utf-8 -*-
#!/usr/bin/env python3
"""
GeoPredict - Script de generacion de datos estaticos para el prototipo.
Ejecutar desde la raiz del repositorio:
    python frontend/scripts/generar_datos.py

Para regenerar con la Temporal U-Net, reemplazar RASTERS_DIR y el valor
TARGET_GANANCIA_HA por los outputs del modelo nuevo. [TEMPORAL-UNET]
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

# Rutas
ROOT        = Path(__file__).parents[2]
RASTERS_DIR = ROOT / "backend/data/cortados/reclasificado_real"  # [TEMPORAL-UNET]
PROT_GPKG   = ROOT / "backend/data/Areas Protegidas/areas_protegidas_guayas.gpkg"
AREAS_CSV   = RASTERS_DIR / "areas_por_clase.csv"

OUT_PUBLIC  = ROOT / "frontend/public"
OUT_CAPAS   = OUT_PUBLIC / "capas"
OUT_DATA    = OUT_PUBLIC / "data"

for d in [OUT_CAPAS, OUT_DATA]:
    d.mkdir(parents=True, exist_ok=True)

# Parametros
YEARS      = list(range(2015, 2025))
SCALE      = 4          # Factor de reduccion PNG (dividir 4)
GRID_SCALE = 10         # Paso de la grilla de consulta (~300 m a 30 m/px)
PIX_HA     = 0.089345   # Hectareas por pixel (mismo valor que el notebook)

# Prediccion: hectareas de ganancia (solo candidatos de mayor probabilidad)
# [TEMPORAL-UNET] Reemplazar por la salida real del modelo
TARGET_GANANCIA_HA = 1200.0
PERDIDA_EST_HA     = 2500.0  # Perdida estimada por tendencia; no modelada

# Zonas del area de estudio (bboxes en [latS, lonW], [latN, lonE])
ZONAS_DEF = [
    {"id": "puna",     "bbox": [[-2.85, -80.15], [-2.45, -79.65]]},
    {"id": "naranjal", "bbox": [[-2.80, -79.75], [-2.45, -79.42]]},
    {"id": "yaguachi", "bbox": [[-2.35, -79.80], [-2.07, -79.55]]},
    {"id": "duran",    "bbox": [[-2.28, -79.98], [-2.09, -79.78]]},
]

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

CLAVE = {
    1: "bosque", 2: "formacionNatural",
    4: "agua",   5: "manglar",
    6: "agricultura", 7: "sinVegetacion",
}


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


def zone_pixel_bounds(bbox, transform, shape):
    """
    Convierte un bbox [[latS, lonW], [latN, lonE]] a indices de fila/columna
    del raster usando la transformacion afin de rasterio.
    Devuelve (row_min, row_max, col_min, col_max).
    """
    lat_s, lon_w = bbox[0]
    lat_n, lon_e = bbox[1]
    col_w, row_n = ~transform * (lon_w, lat_n)
    col_e, row_s = ~transform * (lon_e, lat_s)
    r_min = max(0, int(row_n))
    r_max = min(shape[0], int(row_s) + 1)
    c_min = max(0, int(col_w))
    c_max = min(shape[1], int(col_e) + 1)
    return r_min, r_max, c_min, c_max


# 0. Leer raster de referencia (2024)
print("Leyendo raster de referencia (2024)...")
with rasterio.open(RASTERS_DIR / "2024_recl.tif") as src:
    data_2024      = src.read(1)
    main_bounds    = src.bounds
    main_transform = src.transform
    main_shape     = src.shape
print(f"  Tamano: {main_shape}, bounds: {[round(x, 4) for x in main_bounds]}")

# Calcular limites de pixel por zona (una sola vez, mismo transform para todos los anos)
zone_px_bounds = {
    z["id"]: zone_pixel_bounds(z["bbox"], main_transform, main_shape)
    for z in ZONAS_DEF
}


# 1. Rasterizar areas protegidas al grid de cobertura
print("\nRasterizando areas protegidas (gpkg -> grid de cobertura)...")
gdf = gpd.read_file(str(PROT_GPKG)).to_crs("EPSG:4326")
prot_shapes  = [(geom, 1) for geom in gdf.geometry if geom is not None]
prot_raster  = rasterize(
    prot_shapes, out_shape=main_shape,
    transform=main_transform, fill=0, dtype="uint8", all_touched=False,
)
print(f"  Pixeles protegidos: {int(np.sum(prot_raster)):,}")


# 2. Leer hectareas de acuicultura totales desde el CSV
areas_por_anio = {}
with open(AREAS_CSV, newline="") as f:
    for row in csv.DictReader(f):
        yr  = int(row["anio"])
        cls = int(row["id"])
        ha  = float(row["area_ha"])
        areas_por_anio.setdefault(yr, {})[cls] = ha


# 3. Distancias desde cada pixel a la clase mas cercana (raster 2024)
print("\nCalculando distancias (scipy.ndimage)...")
aqua_mask    = data_2024 == 3
manglar_mask = data_2024 == 5
nodata_mask  = data_2024 == 255

dist_acuic_m  = ndimage.distance_transform_edt(~aqua_mask)   * 29.98
dist_manglar_m = ndimage.distance_transform_edt(~manglar_mask) * 29.98
dist_prot_m   = ndimage.distance_transform_edt(~prot_raster.astype(bool)) * 29.98
print(f"  Dist. media a acuicultura: {dist_acuic_m[~aqua_mask & ~nodata_mask].mean():.0f} m")
print(f"  Dist. media a manglar:     {dist_manglar_m[~manglar_mask & ~nodata_mask].mean():.0f} m")


# 4. PNGs de cobertura + superficies por zona en un solo recorrido
print("\nGenerando PNGs de cobertura y superficies por zona...")

bounds_meta   = {}
zone_surfaces = {}  # {year: {zone_id: ha, "total": ha}}
prev_data     = None
prev_year     = None
conversiones_data = []

for year in YEARS:
    with rasterio.open(RASTERS_DIR / f"{year}_recl.tif") as src:
        curr   = src.read(1)
        bounds = src.bounds

    # PNG
    small = curr[::SCALE, ::SCALE]
    rgba  = raster_to_rgba(small, PALETTE)
    save_png(rgba, OUT_CAPAS / f"{year}_cobertura.png")

    bounds_meta[str(year)] = {
        "bounds": [[bounds.bottom, bounds.left], [bounds.top, bounds.right]],
        "esPrediccion": False, "esEjemplo": False,
    }

    # Superficie de acuicultura por zona (conteo de pixeles)
    zone_ha = {}
    for z in ZONAS_DEF:
        r0, r1, c0, c1 = zone_px_bounds[z["id"]]
        n = int(np.sum(curr[r0:r1, c0:c1] == 3))
        zone_ha[z["id"]] = round(n * PIX_HA, 1)
    zone_ha["total"] = round(areas_por_anio[year].get(3, 0), 1)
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

        # Conversiones por zona: conteo de pixeles dentro del bbox
        zonas_conv = {}
        for z in ZONAS_DEF:
            r0, r1, c0, c1 = zone_px_bounds[z["id"]]
            new_z = new_aqua[r0:r1, c0:c1]
            prev_z = prev_data[r0:r1, c0:c1]
            cls_z = {}
            for code, clave in CLAVE.items():
                cls_z[clave] = round(int(np.sum(new_z & (prev_z == code))) * PIX_HA, 1)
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


# 5. PNG de manglar
print("\nGenerando PNG de manglar...")
small_mg = data_2024[::SCALE, ::SCALE]
rgba_mg  = raster_to_rgba(small_mg, {5: (15, 110, 86)}, opacity=180)
save_png(rgba_mg, OUT_CAPAS / "manglar.png")

_bb = [[main_bounds.bottom, main_bounds.left], [main_bounds.top, main_bounds.right]]
bounds_meta["manglar"] = {"bounds": _bb}


# 6. PNG de prediccion 2026 (candidatos de mayor probabilidad hasta TARGET_GANANCIA_HA)
print(f"\nGenerando PNG de prediccion 2026 (objetivo: {TARGET_GANANCIA_HA:.0f} ha)...")

# Candidatos: no acuicultura, no nodata, no area protegida, dentro de 250 m
candidates_mask = (
    (~aqua_mask) & (~nodata_mask) &
    (dist_acuic_m < 250) & (prot_raster == 0)
)

# Ordenar por distancia ascendente (mayor probabilidad primero)
cand_idx = np.where(candidates_mask)
cand_dists = dist_acuic_m[cand_idx]
order = np.argsort(cand_dists)
target_px = min(int(round(TARGET_GANANCIA_HA / PIX_HA)), len(order))

rows_sel = cand_idx[0][order[:target_px]]
cols_sel = cand_idx[1][order[:target_px]]

pred_mask = np.zeros_like(data_2024, dtype=bool)
pred_mask[rows_sel, cols_sel] = True

actual_pred_ha = round(target_px * PIX_HA, 1)
print(f"  Pixeles seleccionados: {target_px:,} ({actual_pred_ha:.1f} ha)")

pred_small = pred_mask[::SCALE, ::SCALE]
h, w = pred_small.shape
rgba_pred = np.zeros((h, w, 4), dtype=np.uint8)
rgba_pred[pred_small, 0] = PURPLE[0]
rgba_pred[pred_small, 1] = PURPLE[1]
rgba_pred[pred_small, 2] = PURPLE[2]
rgba_pred[pred_small, 3] = 220
save_png(rgba_pred, OUT_CAPAS / "prediccion_2026.png")

bounds_meta["prediccion_2026"] = {
    "bounds": _bb, "esPrediccion": True, "esEjemplo": True,
    "ganancia_ha": actual_pred_ha, "perdida_est_ha": PERDIDA_EST_HA,
}


# 7. GeoJSON de areas protegidas
print("\nGenerando areas_protegidas.geojson...")
geojson_out = json.loads(gdf[["NAME", "CATEG_NAME", "geometry"]].to_json())
with open(OUT_CAPAS / "areas_protegidas.geojson", "w", encoding="utf-8") as f:
    json.dump(geojson_out, f, ensure_ascii=False)
for _, row in gdf.iterrows():
    b = row.geometry.bounds
    print(f"  {row['NAME']}  ({row['CATEG_NAME']})  bounds: {[round(x,4) for x in b]}")


# 8. capas_meta.json
with open(OUT_DATA / "capas_meta.json", "w") as f:
    json.dump(bounds_meta, f, indent=2)
print(f"\n-> capas_meta.json  ({len(bounds_meta)} entradas)")


# 9. superficie.json
print("\nGenerando superficie.json...")

# Proporciones reales por zona en 2024 (para repartir cambios en 2025 y 2026)
total_2024  = zone_surfaces[2024]["total"]
zone_props_2024 = {
    z["id"]: zone_surfaces[2024][z["id"]] / total_2024
    for z in ZONAS_DEF
}

# Ganancia de prediccion 2026 distribuida por conteo de pixeles en cada zona
pred_zone_ha = {}
for z in ZONAS_DEF:
    r0, r1, c0, c1 = zone_px_bounds[z["id"]]
    n = int(np.sum(pred_mask[r0:r1, c0:c1]))
    pred_zone_ha[z["id"]] = round(n * PIX_HA, 1)

superficie = []

for year in YEARS:
    zs = zone_surfaces[year]
    superficie.append({
        "anio": year, "esPrediccion": False, "esEjemplo": False,
        "acuicultura_ha": zs,
        "todasClases": {str(k): round(v, 1) for k, v in areas_por_anio[year].items()},
    })

# 2025: ejemplo (no hay raster real)
factor_2025 = 1 - (PERDIDA_EST_HA / total_2024)  # declive proporcional
zs_2025 = {z["id"]: round(zone_surfaces[2024][z["id"]] * factor_2025, 1) for z in ZONAS_DEF}
zs_2025["total"] = round(total_2024 * factor_2025, 1)
superficie.append({
    "anio": 2025, "esPrediccion": False, "esEjemplo": True,
    "acuicultura_ha": zs_2025, "todasClases": {},
})

# 2026: prediccion de ejemplo
total_2025 = zs_2025["total"]
zs_2026 = {}
for z in ZONAS_DEF:
    # Base 2025 + ganancia predicha en zona - perdida proporcional a 2024
    perdida_zona = round(PERDIDA_EST_HA * zone_props_2024[z["id"]], 1)
    zs_2026[z["id"]] = round(zs_2025[z["id"]] + pred_zone_ha[z["id"]] - perdida_zona, 1)
zs_2026["total"] = round(total_2025 + actual_pred_ha - PERDIDA_EST_HA, 1)
superficie.append({
    "anio": 2026, "esPrediccion": True, "esEjemplo": True,
    "acuicultura_ha": zs_2026, "todasClases": {},
    "nota": f"Ganancia predicha: {actual_pred_ha:.0f} ha (candidatos de mayor probabilidad). Perdida estimada: {PERDIDA_EST_HA:.0f} ha (tendencia historica, no modelada).",
})

with open(OUT_DATA / "superficie.json", "w", encoding="utf-8") as f:
    json.dump(superficie, f, indent=2, ensure_ascii=False)
print(f"  -> superficie.json  ({len(superficie)} entradas, 2015-2026)")
print(f"     2026 total: {zs_2026['total']:.0f} ha  "
      f"(2024: {total_2024:.0f} + {actual_pred_ha:.0f} - {PERDIDA_EST_HA:.0f})")


# 10. conversiones.json
with open(OUT_DATA / "conversiones.json", "w", encoding="utf-8") as f:
    json.dump(conversiones_data, f, indent=2, ensure_ascii=False)
print(f"\n-> conversiones.json  ({len(conversiones_data)} periodos)")


# 11. modelo.json
print("\nGenerando modelo.json...")
modelo = {
    "modeloReferencia": "LSTM + CA-Markov",
    "periodoValidacion": "2022-2023",
    "nota": (
        "Resultados del modelo anterior (LSTM + CA-Markov). "
        "Los resultados de la Temporal U-Net estaran disponibles al finalizar el entrenamiento."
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
            "El FoM (Figure of Merit) mide que fraccion de los cambios fue detectada "
            "correctamente, descontando tambien los errores. Se calcula dividiendo los "
            "pixeles que el modelo acerto (cambio real Y predicho) entre la suma de: "
            "acertados + falsas alarmas (predicho pero no cambio) + omisiones (cambio pero no predicho). "
            "Este modelo obtuvo 0,0716: de cada 100 pixeles que formaron parte de algun "
            "cambio real o predicho, 7,2 coincidieron exactamente. Es bajo, pero esperable "
            "en prediccion espacial de usos del suelo: supera al mejor modelo de referencia "
            "(CA-Markov con 0,061). Con un margen de 1 pixel (~30 m) el FoM sube a 0,1195."
        ),
        "kappa": (
            "El Kappa de simulacion mide concordancia espacial mas alla del azar. "
            "El modelo 'Sin cambios' tiene el Kappa mas alto porque el 90%+ del territorio "
            "no cambia de un anio al otro: acertar esos pixeles da buenos resultados por "
            "acuerdo por azar, aunque el modelo no detecta ninguna expansion. "
            "Por eso el FoM es mas informativo que el Kappa para evaluar prediccion de cambio."
        ),
        "contexto": (
            "Estos valores son del modelo anterior (LSTM + CA-Markov), validado en 2022-2023. "
            "La Temporal U-Net aun esta en entrenamiento."
        ),
    },
    "factores": [
        {"id": "elevacion",      "nombre": "Elevacion",                   "descripcion": "Altura sobre el nivel del mar (DEM 30 m)"},
        {"id": "pendiente",      "nombre": "Pendiente",                   "descripcion": "Grado de inclinacion del terreno"},
        {"id": "distAgua",       "nombre": "Distancia al agua",           "descripcion": "Distancia al cuerpo de agua mas cercano"},
        {"id": "distVias",       "nombre": "Distancia a vias",            "descripcion": "Distancia a la via de acceso mas cercana"},
        {"id": "distProtegidas", "nombre": "Distancia a areas protegidas","descripcion": "Distancia al borde del area protegida mas cercana"},
        {"id": "precipitacion",  "nombre": "Precipitacion media anual",   "descripcion": "Acumulado de lluvia anual promedio"},
        {"id": "distAcuicultura","nombre": "Distancia a la acuicultura",  "descripcion": "Distancia a la piscina camaronera mas cercana (factor principal)"},
    ],
}
with open(OUT_DATA / "modelo.json", "w", encoding="utf-8") as f:
    json.dump(modelo, f, indent=2, ensure_ascii=False)
print("  -> modelo.json")


# 12. zonas.json
print("\nGenerando zonas.json...")
zonas = [
    {
        "id": "puna",    "nombre": "Puna",     "tipo": "parroquia", "canton": "Guayaquil",
        "enAreaEstudio": True,  "limitesAproximados": True,
        "centroide": [-2.70, -79.95], "bbox": [[-2.85, -80.15], [-2.45, -79.65]],
    },
    {
        "id": "naranjal","nombre": "Naranjal", "tipo": "canton",    "canton": "Naranjal",
        "enAreaEstudio": True,  "limitesAproximados": True,
        "centroide": [-2.62, -79.60], "bbox": [[-2.80, -79.75], [-2.45, -79.42]],
    },
    {
        "id": "yaguachi","nombre": "Yaguachi", "tipo": "canton",    "canton": "Yaguachi",
        "enAreaEstudio": True,  "limitesAproximados": True,
        "centroide": [-2.20, -79.68], "bbox": [[-2.35, -79.80], [-2.07, -79.55]],
    },
    {
        "id": "duran",   "nombre": "Duran",    "tipo": "canton",    "canton": "Duran",
        "enAreaEstudio": True,  "limitesAproximados": True,
        "centroide": [-2.17, -79.87], "bbox": [[-2.28, -79.98], [-2.09, -79.78]],
    },
    {
        "id": "playas",  "nombre": "Playas",   "tipo": "canton",    "canton": "Playas",
        "enAreaEstudio": False, "limitesAproximados": True,
        "centroide": [-2.63, -80.40], "bbox": [[-2.72, -80.52], [-2.52, -80.25]],
        "motivoFueraDeArea": "Esta zona esta fuera del area de estudio del proyecto.",
    },
]
with open(OUT_DATA / "zonas.json", "w", encoding="utf-8") as f:
    json.dump(zonas, f, indent=2, ensure_ascii=False)
print("  -> zonas.json")


# 13. grilla_consulta.json (formato: [cls, prot, mang, distAcuic_m, distManglar_m, distProt_m, prob])
print("\nGenerando grilla de consulta (~300 m)...")

data_grid        = data_2024[::GRID_SCALE,       ::GRID_SCALE]
prot_grid        = prot_raster[::GRID_SCALE,     ::GRID_SCALE]
mang_grid        = (data_2024 == 5)[::GRID_SCALE, ::GRID_SCALE]
dist_acuic_grid  = dist_acuic_m[::GRID_SCALE,    ::GRID_SCALE]
dist_mang_grid   = dist_manglar_m[::GRID_SCALE,  ::GRID_SCALE]
dist_prot_grid   = dist_prot_m[::GRID_SCALE,     ::GRID_SCALE]

nFila, nCol = data_grid.shape

flat_cls  = data_grid.flatten().astype(int)
flat_prot = prot_grid.flatten().astype(int)
flat_mang = mang_grid.flatten().astype(int)
flat_da   = np.round(dist_acuic_grid.flatten()).astype(int)
flat_dm   = np.round(dist_mang_grid.flatten()).astype(int)
flat_dp   = np.round(dist_prot_grid.flatten()).astype(int)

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
        grid_data.append([cls, int(flat_prot[i]), int(flat_mang[i]), da, dm, dp, prob])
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
        "claves": "[cls, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob]",
    },
    "data": grid_data,
}

out_grilla = OUT_PUBLIC / "grilla_consulta.json"
with open(out_grilla, "w", encoding="utf-8") as f:
    json.dump(grilla, f, separators=(",", ":"), ensure_ascii=True)

size_mb = out_grilla.stat().st_size / 1024 / 1024
print(f"  -> grilla_consulta.json  ({nFila}x{nCol}={len(grid_data):,} celdas, {valid_count:,} validas, {size_mb:.1f} MB)")
print("\n Todos los archivos generados correctamente.")
