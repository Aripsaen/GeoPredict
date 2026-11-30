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

/**
 * Busca el punto de la grilla más cercano a (lat, lon).
 * Devuelve null si está fuera del área de estudio.
 * El array devuelto es: [clase, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob]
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
 * Calcula hectáreas en riesgo: pixeles fuera de AP, con distancia a manglar o AP
 * menor al umbral y probabilidad mínima. Si se pasa zonaObj, solo cuenta celdas
 * dentro del bbox de la zona.
 * @param {object} grilla - resultado de getGrilla()
 * @param {{distanciaMax: number, umbralProb: number}} filtros
 * @param {object|null} zonaObj - objeto zona con propiedad bbox, o null para toda el área
 */
export function calcularHaRiesgo(grilla, { distanciaMax, umbralProb }, zonaObj = null) {
  const { meta, data } = grilla;
  const GRID_HA = 10 * 10 * PIX_HA;

  let r0 = 0, r1 = meta.nFila, c0 = 0, c1 = meta.nCol;
  if (zonaObj?.bbox) {
    const [[latS, lonW], [latN, lonE]] = zonaObj.bbox;
    r0 = Math.max(0,          Math.floor((latN - meta.latTop)  / meta.pasoLat));
    r1 = Math.min(meta.nFila, Math.ceil( (latS - meta.latTop)  / meta.pasoLat) + 1);
    c0 = Math.max(0,          Math.floor((lonW - meta.lonLeft) / meta.pasoLon));
    c1 = Math.min(meta.nCol,  Math.ceil( (lonE - meta.lonLeft) / meta.pasoLon) + 1);
  }

  let count = 0;
  for (let r = r0; r < r1; r++) {
    for (let c = c0; c < c1; c++) {
      const punto = data[r * meta.nCol + c];
      if (!punto) continue;
      const [cls, prot, , , distManglar, distProt, prob] = punto;
      if (cls === 3) continue;
      if (prot === 1) continue;
      if (Math.min(distManglar, distProt) > distanciaMax) continue;
      if (prob < umbralProb) continue;
      count++;
    }
  }
  return Math.round(count * GRID_HA);
}
