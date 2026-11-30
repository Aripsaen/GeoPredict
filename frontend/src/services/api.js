const API_BASE =
  import.meta.env.VITE_API_URL?.replace(/\/$/, "") ||
  "http://127.0.0.1:8000/api";

/**
 * Convierte cualquier error que venga del backend
 * en un mensaje legible para el usuario.
 */
function formatBackendError(data, status) {
  if (!data) {
    return `Error HTTP ${status}`;
  }

  // FastAPI normalmente utiliza "detail"
  if (data.detail !== undefined) {
    const detail = data.detail;

    // detail como texto
    if (typeof detail === "string") {
      return detail;
    }

    // detail como arreglo de errores de validación
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (typeof item === "string") {
            return item;
          }

          if (item?.msg) {
            const location = Array.isArray(item.loc)
              ? item.loc.join(" → ")
              : "";

            return location
              ? `${location}: ${item.msg}`
              : item.msg;
          }

          return JSON.stringify(item);
        })
        .join(" | ");
    }

    // detail como objeto
    if (typeof detail === "object") {
      if (detail.message) {
        return detail.message;
      }

      if (detail.error) {
        return detail.error;
      }

      return JSON.stringify(detail);
    }
  }

  if (data.message) {
    return typeof data.message === "string"
      ? data.message
      : JSON.stringify(data.message);
  }

  if (data.error) {
    return typeof data.error === "string"
      ? data.error
      : JSON.stringify(data.error);
  }

  return `Error HTTP ${status}`;
}

async function request(url, options = {}) {
  let response;

  try {
    response = await fetch(`${API_BASE}${url}`, options);
  } catch (error) {
    throw new Error(
      "No se pudo conectar con el backend. Verifica que FastAPI esté ejecutándose en http://127.0.0.1:8000."
    );
  }

  let data = null;

  const contentType =
    response.headers.get("content-type") || "";

  if (contentType.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  } else {
    const text = await response.text();
    data = text ? { message: text } : null;
  }

  if (!response.ok) {
    const message = formatBackendError(
      data,
      response.status
    );

    const error = new Error(message);

    // Guardamos información adicional para depuración
    error.status = response.status;
    error.data = data;

    throw error;
  }

  return data;
}

/**
 * Sube todos los archivos seleccionados.
 *
 * Los mapas LULC, driver factors y áreas protegidas
 * se envían bajo la clave "files", tal como estaba
 * funcionando en las pruebas anteriores.
 */
export async function uploadAnalysisFiles(files) {
  if (!files || files.length === 0) {
    throw new Error("No hay archivos para subir.");
  }

  const formData = new FormData();

  files.forEach((file) => {
    formData.append("archivos", file, file.name);
  });

  return request("/analisis/upload", {
    method: "POST",
    body: formData,
  });
}

export async function executeAnalysis(analysisId) {
  if (!analysisId) {
    throw new Error("No se recibió el ID del análisis.");
  }

  return request(`/analisis/ejecutar/${analysisId}`, {
    method: "POST",
  });
}

export async function getAnalysisResults(analysisId) {
  if (!analysisId) {
    throw new Error("No se recibió el ID del análisis.");
  }

  return request(`/analisis/resultados/${analysisId}`);
}