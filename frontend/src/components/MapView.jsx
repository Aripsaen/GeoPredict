import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { getGrilla, consultarPunto, indicesCeldasRiesgo } from "../services/datos";
import MapLegend from "./MapLegend";
import ClickPopup from "./ClickPopup";

function yearsHistoric(capasMeta) {
  if (!capasMeta) return Array.from({ length: 10 }, (_, i) => 2015 + i);
  return Object.keys(capasMeta).filter((k) => /^\d{4}$/.test(k)).map(Number).sort();
}

function addEsriBasemap(map) {
  L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    { attribution: "Tiles &copy; Esri", maxZoom: 18, maxNativeZoom: 16 },
  ).addTo(map);
  map.attributionControl.setPrefix(false);
}

export default function MapView({
  modo,
  capasMeta,
  capasVis,          // { manglar, areasProtegidas }
  zona,
  zonas,
  exportRef,
  anio,
  setAnio,
  distanciaMax,
  umbralProb,
  tabActiva,
  setCapasVis,
  zoomRequest,
  onZoomDone,
}) {
  const mapRef      = useRef(null);
  const mapElRef    = useRef(null);

  // Mapas para modo comparación
  const map2Ref     = useRef(null);
  const map2ElRef   = useRef(null);

  // Capas actuales
  const overlayRef      = useRef(null);
  const overlay2Ref     = useRef(null);
  const predOverRef     = useRef(null);
  const manglRef        = useRef(null);
  const protRef         = useRef(null);
  const zonaLayerRef    = useRef(null);
  const zonasGeoJSONRef = useRef(null); // caché del GeoJSON de límites
  const riesgoLayerRef   = useRef(null);
  const aptitudLayerRef  = useRef(null);

  const [anioComp, setAnioComp]   = useState(2020);
  const [comparar, setComparar]   = useState(false);
  const [clickInfo, setClickInfo] = useState(null);
  const [grilla, setGrilla]       = useState(null);

  // ── Inicializar mapa principal ────────────────────────────────────────────
  useEffect(() => {
    if (!mapElRef.current || mapRef.current) return;

    const map = L.map(mapElRef.current, { zoomControl: true });
    addEsriBasemap(map);

    map.setView([-2.45, -79.95], 9);
    mapRef.current = map;

    map.on("click", async (e) => {
      const { lat, lng } = e.latlng;
      const g = grilla ?? (await getGrilla().then((g) => { setGrilla(g); return g; }));
      const punto = consultarPunto(g, lat, lng);
      setClickInfo({ lat, lon: lng, punto });
    });

    return () => { map.remove(); mapRef.current = null; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Cargar grilla al montar
  useEffect(() => {
    getGrilla().then(setGrilla).catch(console.error);
  }, []);

  // ── Inicializar segundo mapa (comparación) ────────────────────────────────
  useEffect(() => {
    if (!comparar) {
      if (map2Ref.current) { map2Ref.current.remove(); map2Ref.current = null; }
      return;
    }
    if (!map2ElRef.current || map2Ref.current) return;

    const map2 = L.map(map2ElRef.current, { zoomControl: false });
    addEsriBasemap(map2);

    if (mapRef.current) {
      map2.setView(mapRef.current.getCenter(), mapRef.current.getZoom());
      // Sincronizar vistas
      mapRef.current.on("moveend", syncToMap2);
      map2.on("moveend", syncToMap1);
    }

    map2Ref.current = map2;

    // Recalcular dimensiones tras el cambio de layout CSS
    setTimeout(() => {
      mapRef.current?.invalidateSize();
      map2.invalidateSize();
    }, 50);

    function syncToMap2() {
      if (!mapRef.current || !map2Ref.current) return;
      map2Ref.current.setView(mapRef.current.getCenter(), mapRef.current.getZoom(), { animate: false });
    }
    function syncToMap1() {
      if (!mapRef.current || !map2Ref.current) return;
      mapRef.current.setView(map2Ref.current.getCenter(), map2Ref.current.getZoom(), { animate: false });
    }

    return () => {
      if (mapRef.current) {
        mapRef.current.off("moveend", syncToMap2);
        map2.off("moveend", syncToMap1);
      }
    };
  }, [comparar]);

  // Recalcular tamaño de mapa 1 cuando vuelve a "Una vista"
  useEffect(() => {
    if (!comparar) {
      const timer = setTimeout(() => { mapRef.current?.invalidateSize(); }, 50);
      return () => clearTimeout(timer);
    }
  }, [comparar]);

  // Zoom a zona solicitado desde EstadisticasTab → App → MapView
  useEffect(() => {
    if (!zoomRequest || !mapRef.current) return;
    mapRef.current.fitBounds(zoomRequest, { maxZoom: 11, padding: [20, 20] });
    onZoomDone?.();
  }, [zoomRequest]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Actualizar overlay de cobertura (mapa 1) ───────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !capasMeta) return;

    if (overlayRef.current)  { map.removeLayer(overlayRef.current);  overlayRef.current  = null; }
    if (predOverRef.current) { map.removeLayer(predOverRef.current); predOverRef.current = null; }

    if (modo === "prediccion") {
      // PNG especial: acuicultura en color fuerte, otras coberturas en gris uniforme
      const basePredMeta = capasMeta["base_prediccion_2024"];
      if (basePredMeta) {
        overlayRef.current = L.imageOverlay("capas/base_prediccion_2024.png", basePredMeta.bounds, {
          opacity: 1, interactive: false,
        }).addTo(map);
      }
      const predMeta = capasMeta["prediccion_2026"];
      if (predMeta) {
        predOverRef.current = L.imageOverlay("capas/prediccion_2026.png", predMeta.bounds, {
          opacity: 0.9, interactive: false, zIndex: 3,
        }).addTo(map);
      }
    } else {
      const yearKey = String(anio);
      const meta    = capasMeta[yearKey];
      if (meta) {
        overlayRef.current = L.imageOverlay(`capas/${yearKey}_cobertura.png`, meta.bounds, {
          opacity: 0.85, interactive: false,
        }).addTo(map);
      }
    }
  }, [anio, modo, capasMeta]);

  // ── Actualizar overlay de cobertura (mapa 2 — comparación) ────────────────
  useEffect(() => {
    const map2 = map2Ref.current;
    if (!map2 || !capasMeta || !comparar) return;

    if (overlay2Ref.current) { map2.removeLayer(overlay2Ref.current); overlay2Ref.current = null; }

    const meta = capasMeta[String(anioComp)];
    if (!meta) return;

    overlay2Ref.current = L.imageOverlay(`capas/${anioComp}_cobertura.png`, meta.bounds, {
      opacity: 0.85, interactive: false,
    }).addTo(map2);
  }, [anioComp, comparar, capasMeta]);

  // ── Capas de vigilancia (manglar y áreas protegidas) ──────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !capasMeta) return;

    // Manglar
    if (manglRef.current) { map.removeLayer(manglRef.current); manglRef.current = null; }
    if (capasVis.manglar) {
      const meta = capasMeta["manglar"];
      if (meta) {
        manglRef.current = L.imageOverlay("capas/manglar.png", meta.bounds, {
          opacity: 0.7, interactive: false,
        }).addTo(map);
      }
    }

    // Áreas protegidas (GeoJSON)
    if (protRef.current) { map.removeLayer(protRef.current); protRef.current = null; }
    if (capasVis.areasProtegidas) {
      fetch("capas/areas_protegidas.geojson")
        .then((r) => r.json())
        .then((gj) => {
          if (!mapRef.current) return;
          protRef.current = L.geoJSON(gj, {
            style: {
              color: "#1a7a4a",
              fillColor: "#1a7a4a",
              fillOpacity: 0.15,
              weight: 1.5,
            },
            onEachFeature: (feat, layer) => {
              layer.bindTooltip(feat.properties?.NAME ?? "Área protegida", {
                sticky: true, opacity: 0.9,
              });
            },
          }).addTo(mapRef.current);
        })
        .catch(console.error);
    }
  }, [capasVis, capasMeta]);

  // ── Límite de zona (GeoJSON simplificado) ─────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (zonaLayerRef.current) {
      map.removeLayer(zonaLayerRef.current);
      zonaLayerRef.current = null;
    }
    if (!zona) return;

    const draw = (gj) => {
      const feat = gj.features.find((f) => f.properties.id === zona);
      if (!feat || !mapRef.current) return;
      zonaLayerRef.current = L.geoJSON(feat, {
        style: { color: "#123c5a", weight: 2.5, dashArray: "8 5", fillOpacity: 0, opacity: 0.85 },
      }).addTo(mapRef.current);
    };

    if (zonasGeoJSONRef.current) {
      draw(zonasGeoJSONRef.current);
    } else {
      fetch("capas/zonas_limites.geojson")
        .then((r) => r.json())
        .then((gj) => { zonasGeoJSONRef.current = gj; draw(gj); })
        .catch(console.error);
    }
  }, [zona]);

  // ── Fit de zoom al cambiar zona ────────────────────────────────────────────
  useEffect(() => {
    if (!mapRef.current || !zona || !zonas.length) return;
    const zonaObj = zonas.find((z) => z.id === zona);
    if (!zonaObj?.bbox) return;
    mapRef.current.fitBounds(zonaObj.bbox);
  }, [zona, zonas]);

  // ── Overlay de aptitud / probabilidad ────────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current;

    if (aptitudLayerRef.current) {
      map?.removeLayer(aptitudLayerRef.current);
      aptitudLayerRef.current = null;
    }

    if (!map || !grilla || !capasVis.aptitud) return;

    const { meta, data } = grilla;
    const canvas = document.createElement("canvas");
    canvas.width  = meta.nCol;
    canvas.height = meta.nFila;
    const ctx = canvas.getContext("2d");
    const img = ctx.createImageData(meta.nCol, meta.nFila);

    for (let i = 0; i < data.length; i++) {
      const p = data[i];
      if (!p) continue;
      const [cls, prot, , , , , prob] = p;
      if (cls === 3) continue;  // ya es acuicultura
      const alpha = prot === 1
        ? 0  // AP: no apta → transparente (el ClickPopup ya informa)
        : prob < 0.05 ? 0 : Math.round(40 + 190 * Math.min(prob / 0.6, 1));
      if (alpha === 0) continue;
      const row = Math.floor(i / meta.nCol);
      const col = i % meta.nCol;
      const px  = (row * meta.nCol + col) * 4;
      const t = Math.min(prob / 0.6, 1);
      img.data[px]     = Math.round(222 - t * (222 - 8));    // #deebf7 → #08519c
      img.data[px + 1] = Math.round(235 - t * (235 - 81));
      img.data[px + 2] = Math.round(247 - t * (247 - 156));
      img.data[px + 3] = alpha;
    }
    ctx.putImageData(img, 0, 0);

    const halfLat = meta.pasoLat / 2;
    const halfLon = meta.pasoLon / 2;
    const latNor  = meta.latTop  - halfLat;
    const latSur  = meta.latTop  + (meta.nFila - 1) * meta.pasoLat + halfLat;
    const lonOes  = meta.lonLeft - halfLon;
    const lonEste = meta.lonLeft + (meta.nCol  - 1) * meta.pasoLon + halfLon;

    aptitudLayerRef.current = L.imageOverlay(
      canvas.toDataURL("image/png"),
      [[latSur, lonOes], [latNor, lonEste]],
      { opacity: 0.5, interactive: false, zIndex: 2 },
    ).addTo(map);
  }, [grilla, capasVis.aptitud]);

  // ── Overlay de celdas en riesgo (solo visible en pestaña Vigilancia) ────────
  useEffect(() => {
    const map = mapRef.current;

    if (riesgoLayerRef.current) {
      map?.removeLayer(riesgoLayerRef.current);
      riesgoLayerRef.current = null;
    }

    if (!map || !grilla || tabActiva !== "vigilancia") return;

    const { meta } = grilla;
    const indices = indicesCeldasRiesgo(grilla, { distanciaMax, umbralProb }, zona ?? null);
    if (indices.length === 0) return;

    const canvas = document.createElement("canvas");
    canvas.width  = meta.nCol;
    canvas.height = meta.nFila;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgba(210, 40, 40, 0.80)";
    for (const idx of indices) {
      ctx.fillRect(idx % meta.nCol, Math.floor(idx / meta.nCol), 1, 1);
    }

    // Bounds: los puntos son centros de celda → extender medio paso hacia cada lado
    const halfLat = meta.pasoLat / 2;   // pasoLat es negativo (norte a sur)
    const halfLon = meta.pasoLon / 2;
    const latNor  = meta.latTop  - halfLat;
    const latSur  = meta.latTop  + (meta.nFila - 1) * meta.pasoLat + halfLat;
    const lonOes  = meta.lonLeft - halfLon;
    const lonEste = meta.lonLeft + (meta.nCol  - 1) * meta.pasoLon + halfLon;

    riesgoLayerRef.current = L.imageOverlay(
      canvas.toDataURL("image/png"),
      [[latSur, lonOes], [latNor, lonEste]],
      { opacity: 1, interactive: false, className: "riesgo-overlay", zIndex: 5 },
    ).addTo(map);
  }, [grilla, distanciaMax, umbralProb, zona, tabActiva]);

  const mostrarBadgeEjemplo = modo === "prediccion";

  return (
    <div className="map-container" ref={exportRef}>
      {/* Barra de año */}
      <div className="map-year-bar">
        {modo === "historico" ? (
          <>
            <label htmlFor="anio-select">Año</label>
            <select
              id="anio-select"
              value={anio}
              onChange={(e) => setAnio(Number(e.target.value))}
            >
              {yearsHistoric(capasMeta).map((y) => (
                <option key={y} value={y}>{y}</option>
              ))}
            </select>

            <button
              className={`btn-comparar${comparar ? " active" : ""}`}
              onClick={() => setComparar((v) => !v)}
            >
              {comparar ? "Una vista" : "Comparar"}
            </button>

            {comparar && (
              <>
                <label htmlFor="anio-comp">vs.</label>
                <select
                  id="anio-comp"
                  value={anioComp}
                  onChange={(e) => setAnioComp(Number(e.target.value))}
                >
                  {yearsHistoric(capasMeta).filter((y) => y !== anio).map((y) => (
                    <option key={y} value={y}>{y}</option>
                  ))}
                </select>
              </>
            )}
          </>
        ) : (
          <>
            <label htmlFor="anio-pred">Año de predicción</label>
            <select id="anio-pred" value="2026" onChange={() => {}}>
              <option value="2026">2026</option>
              <option value="2027" disabled>2027 — disponible con el modelo nuevo</option>
              <option value="2028" disabled>2028 — disponible con el modelo nuevo</option>
            </select>
          </>
        )}

        <button
          className={`btn-comparar${capasVis.aptitud ? " active" : ""}`}
          onClick={() => setCapasVis((c) => ({ ...c, aptitud: !c.aptitud }))}
          title="Mostrar aptitud (probabilidad de conversión)"
        >
          Aptitud
        </button>
      </div>

      {/* Mapa — ambos contenedores siempre en el DOM; .comparing activa el split */}
      <div className={`dual-map${comparar && modo === "historico" ? " comparing" : ""}`}>
        <div className="dual-map-pane">
          <div ref={mapElRef} style={{ width: "100%", height: "100%" }} />
          {comparar && modo === "historico" && <div className="dual-map-label">{anio}</div>}
        </div>
        <div className="dual-map-pane">
          <div ref={map2ElRef} style={{ width: "100%", height: "100%" }} />
          {comparar && modo === "historico" && <div className="dual-map-label">{anioComp}</div>}
        </div>
      </div>

      {/* Popup de clic */}
      <ClickPopup info={clickInfo} onClose={() => setClickInfo(null)} />

      {/* Leyenda */}
      <MapLegend modo={modo} tabActiva={tabActiva} capasVis={capasVis} />

      {/* Banner de ejemplo en modo predicción */}
      {mostrarBadgeEjemplo && (
        <div className="example-banner">PREDICCIÓN · DATOS DE EJEMPLO</div>
      )}
    </div>
  );
}
