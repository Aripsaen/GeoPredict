import os
import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
MODELO = Path(__file__).resolve().parent / "01_analisis_lstm_ca_markov.py"


def ejecutar_modelo(data_dir: Path, output_dir: Path):
    data_dir = data_dir.resolve()
    output_dir = output_dir.resolve()

    if not data_dir.exists():
        raise FileNotFoundError(
            f"No existe la carpeta de datos: {data_dir}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    entorno = os.environ.copy()
    entorno["GEOPREDICT_DATA_DIR"] = str(data_dir)
    entorno["GEOPREDICT_OUTPUT_DIR"] = str(output_dir)

    resultado = subprocess.run(
        [
            sys.executable,
            str(MODELO),
        ],
        cwd=str(BASE_DIR),
        env=entorno,
        capture_output=True,
        text=True,
    )

    if resultado.returncode != 0:
        raise RuntimeError(
            "El modelo terminó con error.\n\n"
            f"STDOUT:\n{resultado.stdout[-5000:]}\n\n"
            f"STDERR:\n{resultado.stderr[-5000:]}"
        )

    return {
        "stdout": resultado.stdout,
        "stderr": resultado.stderr,
    }