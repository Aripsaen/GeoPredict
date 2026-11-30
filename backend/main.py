from pathlib import Path
import shutil
import uuid

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from model.runner import ejecutar_modelo


BASE_DIR = Path(__file__).resolve().parent
UPLOADS_DIR = BASE_DIR / "uploads"
RESULTADOS_DIR = BASE_DIR / "resultados"

UPLOADS_DIR.mkdir(exist_ok=True)
RESULTADOS_DIR.mkdir(exist_ok=True)


app = FastAPI(
    title="GeoPredict API",
    description="Backend LSTM + CA-Markov",
    version="1.0.0",
)

app.mount(
    "/resultados",
    StaticFiles(directory=str(RESULTADOS_DIR)),
    name="resultados",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def inicio():
    return {
        "mensaje": "GeoPredict API funcionando",
        "estado": "ok",
    }


@app.get("/api/health")
def health():
    return {
        "estado": "ok",
        "servicio": "GeoPredict Backend",
    }

@app.get("/api/analisis/resultados/{analisis_id}")
def obtener_resultados(analisis_id: str):
    carpeta = RESULTADOS_DIR / analisis_id
    archivo = carpeta / "resultados.json"

    if not archivo.exists():
        raise HTTPException(
            status_code=404,
            detail="Los resultados todavía no están disponibles.",
        )

    import json

    with archivo.open("r", encoding="utf-8") as f:
        resultados = json.load(f)

    return {
        "estado": "ok",
        "analisis_id": analisis_id,
        "resultados": resultados,
        "archivos": {
            "cambios_acuicultura": f"/resultados/{analisis_id}/cambios_acuicultura.png",
            "entrenamiento_lstm": f"/resultados/{analisis_id}/entrenamiento_lstm.png",
            "comparacion_modelos": f"/resultados/{analisis_id}/comparacion_modelos.png",
            "asi": f"/resultados/{analisis_id}/asi_2023.tif",
            "simulado": f"/resultados/{analisis_id}/simulado_2023.tif",
            "acuerdo": f"/resultados/{analisis_id}/acuerdo_2023.tif",
        },
    }


@app.post("/api/analisis/upload")
async def subir_archivos(
    archivos: list[UploadFile] = File(...)
):
    if not archivos:
        raise HTTPException(
            status_code=400,
            detail="No se recibieron archivos.",
        )

    analisis_id = str(uuid.uuid4())
    carpeta = UPLOADS_DIR / analisis_id

    raster_dir = carpeta / "cortados" / "reclasificado_real"
    drivers_dir = carpeta / "Driver_Factors"
    areas_dir = carpeta / "Areas Protegidas"

    raster_dir.mkdir(parents=True, exist_ok=True)
    drivers_dir.mkdir(parents=True, exist_ok=True)
    areas_dir.mkdir(parents=True, exist_ok=True)

    guardados = []

    for archivo in archivos:
        nombre = Path(archivo.filename).name
        nombre_lower = nombre.lower()

        if not nombre_lower.endswith((".tif", ".tiff")):
            raise HTTPException(
                status_code=400,
                detail=f"Archivo no válido: {nombre}",
            )

        # LULC
        if nombre_lower.endswith("_recl.tif") or nombre_lower.endswith("_recl.tiff"):
            destino = raster_dir / nombre

        # Drivers
        elif nombre_lower == "driver_factors.tif":
            destino = drivers_dir / nombre

        # Áreas protegidas
        elif nombre_lower == "areas_protegidas_guayas.tif":
            destino = areas_dir / nombre

        else:
            raise HTTPException(
                status_code=400,
                detail=f"No sé dónde colocar el archivo: {nombre}",
            )

        with destino.open("wb") as buffer:
            shutil.copyfileobj(archivo.file, buffer)

        guardados.append(nombre)

    return {
        "estado": "ok",
        "analisis_id": analisis_id,
        "cantidad": len(guardados),
        "archivos": guardados,
        "mensaje": "Archivos organizados correctamente.",
    }


@app.post("/api/analisis/ejecutar/{analisis_id}")
def ejecutar_analisis(analisis_id: str):
    carpeta = UPLOADS_DIR / analisis_id

    if not carpeta.exists():
        raise HTTPException(
            status_code=404,
            detail="No existe ese análisis.",
        )

    raster_dir = carpeta / "cortados" / "reclasificado_real"
    drivers = carpeta / "Driver_Factors" / "driver_factors.tif"
    areas = carpeta / "Areas Protegidas" / "areas_protegidas_guayas.tif"

    anios = list(range(2015, 2025))
    faltantes = []

    for anio in anios:
        archivo = raster_dir / f"{anio}_recl.tif"

        if not archivo.exists():
            faltantes.append(f"{anio}_recl.tif")

    if not drivers.exists():
        faltantes.append("driver_factors.tif")

    if not areas.exists():
        faltantes.append("areas_protegidas_guayas.tif")

    if faltantes:
        raise HTTPException(
            status_code=400,
            detail={
                "mensaje": "Faltan archivos para ejecutar el modelo.",
                "faltantes": faltantes,
            },
        )

    salida = RESULTADOS_DIR / analisis_id
    salida.mkdir(parents=True, exist_ok=True)

    try:
        resultado = ejecutar_modelo(carpeta, salida)

        return {
            "estado": "ok",
            "analisis_id": analisis_id,
            "mensaje": "Modelo ejecutado correctamente.",
            "salida": str(salida),
            "stdout": resultado["stdout"][-3000:],
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=str(e),
        )