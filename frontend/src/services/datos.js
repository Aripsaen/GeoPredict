/**
 * Servicio de datos estáticos del prototipo GeoPredict.
 * Ningún componente debe importar los JSON directamente.
 * grilla_consulta.json se carga bajo demanda y se cachea en memoria.
 */

const BASE    = import.meta.env.BASE_URL ?? "/";
const PIX_HA  = 0.089345; // hectáreas por pixel (igual que el notebook)

async function fetchJson(path) {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`Error cargando ${path}: ${res.status}`);
  return res.json();
}

export async function getZonas() {
  return fetchJson("data/zonas.json");
}

export async function getSuperficie() {
  return fetchJson("data/superficie.json");
}

export async function getConversiones() {
  return fetchJson("data/conversiones.json");
}

export async function getModelo() {
  return fetchJson("data/modelo.json");
}

export async function getCapasMeta() {
  return fetchJson("data/capas_meta.json");
}

let _grillaCached = null;

export async function getGrilla() {
  if (!_grillaCached) {
    _grillaCached = await fetchJson("grilla_consulta.json");
  }
  return _grillaCached;
}

// Mapeo de id de zona al código entero en la grilla (debe coincidir con ZONE_CODES del script)
const ZONE_CODE = { puna: 1, naranjal: 2, yaguachi: 3, duran: 4 };

/**
 * Busca el punto de la grilla más cercano a (lat, lon).
 * Devuelve null si está fuera del área de estudio.
 * El array devuelto es: [cls, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob, zoneId]
 */
export function consultarPunto(grilla, lat, lon) {
  const { meta, data } = grilla;
  const row = Math.round((lat - meta.latTop)   / meta.pasoLat);
  const col = Math.round((lon - meta.lonLeft)  / meta.pasoLon);

  if (row < 0 || row >= meta.nFila || col < 0 || col >= meta.nCol) return null;

  const idx = row * meta.nCol + col;
  return data[idx] ?? null;
}

/** Calcula la distancia en metros entre dos coordenadas (aproximación plana). */
export function distanciaMetros(lat1, lon1, lat2, lon2) {
  const dLat = (lat2 - lat1) * 111000;
  const dLon = (lon2 - lon1) * 111000 * Math.cos((lat1 * Math.PI) / 180);
  return Math.round(Math.sqrt(dLat * dLat + dLon * dLon));
}

/** Nombre legible de una clase a partir de su código. */
export function nombreClase(codigo) {
  return (
    {
      1: "Bosque",
      2: "Formación natural",
      3: "Acuicultura",
      4: "Agua",
      5: "Manglar",
      6: "Agricultura",
      7: "Área sin vegetación",
    }[codigo] ?? "Desconocida"
  );
}

/**
 * Calcula hectáreas en riesgo: píxeles fuera de AP, con distancia a manglar o AP
 * menor al umbral y probabilidad mínima. Si se pasa zonaObj, filtra por zoneId
 * almacenado en la grilla (correspondencia exacta con polígono GADM).
 * @param {object} grilla - resultado de getGrilla()
 * @param {{distanciaMax: number, umbralProb: number}} filtros
 * @param {object|null} zonaObj - objeto zona con propiedad id, o null para toda el área
 */
export function calcularHaRiesgo(grilla, { distanciaMax, umbralProb }, zonaObj = null) {
  const GRID_HA   = 10 * 10 * PIX_HA;
  const zoneCode  = zonaObj ? (ZONE_CODE[zonaObj.id] ?? 0) : 0;

  let count = 0;
  for (const punto of grilla.data) {
    if (!punto) continue;
    const [cls, prot, , , distManglar, distProt, prob, zoneId] = punto;
    if (cls === 3) continue;
    if (prot === 1) continue;
    if (Math.min(distManglar, distProt) > distanciaMax) continue;
    if (prob < umbralProb) continue;
    if (zoneCode && zoneId !== zoneCode) continue;
    count++;
  }
  return Math.round(count * GRID_HA);
}
