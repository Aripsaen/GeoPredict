# GeoPredict — Prototipo estático (Sprint 1)

Visualizador de expansión acuícola en el Golfo de Guayaquil.
Prototipo React estático para pruebas de usuario.

## Requisitos

| Herramienta | Versión mínima |
|---|---|
| Node.js | 18 |
| npm | 9 |
| Python | 3.10 |
| GDAL / rasterio | instalado en el entorno Python |
| geopandas, numpy, PIL, scipy | instalados en el entorno Python |

## Correr el prototipo

```bash
cd frontend
npm install
npm run dev
```

Abrir http://localhost:5173 en el navegador.

Para construir la versión estática lista para despliegue:

```bash
npm run build
# resultado en frontend/dist/
```

## Regenerar los datos

El script `frontend/scripts/generar_datos.py` lee los rásteres de cobertura y
produce todos los archivos estáticos que consume el frontend.

### Dependencias de datos

```
backend/data/cortados/reclasificado_real/<YYYY>_recl.tif   # uno por año
backend/data/Areas Protegidas/areas_protegidas_guayas.gpkg
backend/data/limites/gadm41_ECU.gpkg
```

Los años disponibles se detectan automáticamente: cualquier archivo
`<YYYY>_recl.tif` que exista en ese directorio será incluido.

### Ejecutar el script

```bash
cd frontend/scripts
python generar_datos.py
```

Los archivos generados van a `frontend/public/`:

| Archivo | Descripción |
|---|---|
| `public/capas/<YYYY>_cobertura.png` | PNG de cobertura por año |
| `public/capas/prediccion_2026.png` | Predicción de expansión |
| `public/capas/manglar.png` | Cobertura de manglar |
| `public/capas/zonas_limites.geojson` | Límites GADM de las 4 zonas |
| `public/capas/areas_protegidas.geojson` | Áreas protegidas |
| `public/data/capas_meta.json` | Bounds georreferenciados de cada capa |
| `public/data/superficie.json` | Hectáreas acuícolas por año y zona |
| `public/data/conversiones.json` | Coberturas convertidas a acuicultura |
| `public/data/modelo.json` | Métricas y factores del modelo |
| `public/data/zonas.json` | Metadatos de las zonas seleccionables |
| `public/grilla_consulta.json` | Grilla de consulta de puntos (~300 m) |

### Añadir 2025 (cuando el ráster esté disponible)

Coloca `2025_recl.tif` en `backend/data/cortados/reclasificado_real/` y
vuelve a ejecutar el script. No se requiere ningún otro cambio.

## Estructura del proyecto

```
GeoPredict/
├── backend/data/          # Datos de entrada (rásteres, GADM, AP)
└── frontend/
    ├── public/            # Archivos estáticos servidos directamente
    │   ├── capas/         # PNGs y GeoJSONs de capas de mapa
    │   └── data/          # JSONs de datos tabulares
    ├── scripts/
    │   └── generar_datos.py
    └── src/
        ├── components/    # Componentes React
        └── services/      # Acceso a datos (datos.js)
```
