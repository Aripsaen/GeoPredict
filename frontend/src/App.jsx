import { useState, useEffect, useRef } from "react";
import "./index.css";
import html2canvas from "html2canvas";

import { getZonas, getCapasMeta, getSuperficie, getConversiones, getModelo } from "./services/datos";
import TopBar    from "./components/TopBar";
import MapView   from "./components/MapView";
import SidePanel from "./components/SidePanel";

function localDateStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function App() {
  const [zonas,     setZonas]     = useState([]);
  const [capasMeta, setCapasMeta] = useState(null);
  const [zona,      setZona]      = useState(null);
  const [modo,      setModo]      = useState("historico");
  const [anio,          setAnio]          = useState(2024);
  const [tabActiva,     setTabActiva]     = useState("estadisticas");
  const [capasVis,      setCapasVis]      = useState({ manglar: false, areasProtegidas: false, aptitud: false });
  const [distanciaMax,  setDistanciaMax]  = useState(500);
  const [umbralProb,    setUmbralProb]    = useState(0.2);
  const [zoomRequest,   setZoomRequest]   = useState(null);

  const mapRef = useRef(null);  // referencia al div del mapa para exportar

  useEffect(() => {
    getZonas().then(setZonas).catch(console.error);
    getCapasMeta().then(setCapasMeta).catch(console.error);
  }, []);

  const NOMBRES_CLASE = {
    bosque:            "Bosque",
    formacionNatural:  "Formación natural",
    agua:              "Agua",
    manglar:           "Manglar",
    agricultura:       "Agricultura",
    sinVegetacion:     "Área sin vegetación",
  };

  async function handleExportarPng() {
    if (!mapRef.current) { window.print(); return; }
    try {
      const [canvas, modeloData] = await Promise.all([
        html2canvas(mapRef.current, {
          useCORS: true, allowTaint: false,
          backgroundColor: "#eef5f7", scale: 1.5, logging: false,
          ignoreElements: (el) => {
            if (!el.classList) return false;
            return el.classList.contains("map-year-bar") ||
                   el.classList.contains("leaflet-control-zoom") ||
                   el.classList.contains("example-banner") ||
                   el.classList.contains("click-popup");
          },
        }),
        getModelo(),
      ]);

      const HEADER_H = 90;
      const final = document.createElement("canvas");
      final.width  = canvas.width;
      final.height = canvas.height + HEADER_H;
      const ctx = final.getContext("2d");

      ctx.fillStyle = "#123c5a";
      ctx.fillRect(0, 0, final.width, HEADER_H);

      // Línea 1: título y zona·año
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 20px system-ui, sans-serif";
      ctx.fillText("GeoPredict", 20, 24);

      const zonaNombre = zona ? (zonas.find((z) => z.id === zona)?.nombre ?? zona) : "Toda el área";
      const anoLabel   = modo === "prediccion" ? "Predicción 2026 · datos de ejemplo" : `Histórico ${anio}`;
      const infoLine   = `${zonaNombre} · ${anoLabel}`;
      ctx.font = "14px system-ui, sans-serif";
      ctx.fillText(infoLine, final.width - ctx.measureText(infoLine).width - 20, 24);

      // Línea 2: subtítulo y fecha
      ctx.fillStyle = "#8bbcc5";
      ctx.font = "12px system-ui, sans-serif";
      ctx.fillText("Expansión acuícola · Golfo de Guayaquil", 20, 42);
      const dateLine = `Exportado el ${new Date().toLocaleDateString("es-EC")}`;
      ctx.fillText(dateLine, final.width - ctx.measureText(dateLine).width - 20, 42);

      // Separador
      ctx.strokeStyle = "rgba(255,255,255,0.15)";
      ctx.beginPath(); ctx.moveTo(20, 55); ctx.lineTo(final.width - 20, 55); ctx.stroke();

      // Línea 3: factores usados
      const factoresStr = modeloData?.factores?.map((f) => f.nombre).join(", ") ?? "7 factores del modelo";
      ctx.fillStyle = "#8bbcc5";
      ctx.font = "10px system-ui, sans-serif";
      ctx.fillText(`Factores: ${factoresStr}`, 20, 70);

      ctx.drawImage(canvas, 0, HEADER_H);

      const link = document.createElement("a");
      link.download = `geopredict_mapa_${modo}_${localDateStr()}.png`;
      link.href = final.toDataURL("image/png");
      link.click();
    } catch {
      window.print();
    }
  }

  async function handleExportarCsv() {
    try {
      const [superficie, conversiones, modeloData] = await Promise.all([
        getSuperficie(),
        getConversiones(),
        getModelo(),
      ]);

      const zonaLabel  = zona ?? "total";
      const zonaNombre = zona ? (zonas.find((z) => z.id === zona)?.nombre ?? zona) : "Toda el área";
      const fecha      = new Date().toLocaleDateString("es-EC");

      const filas = [
        ["GeoPredict — Exportación de datos"],
        [`Zona: ${zonaNombre}`],
        [`Modo: ${modo}  |  Fecha: ${fecha}`],
        [""],
        ["SUPERFICIE ACUÍCOLA POR AÑO"],
        ["Año", "Hectáreas", "Cambio (ha)", "Es ejemplo"],
        ...superficie.map((entry, i) => {
          const ha     = entry.acuicultura_ha[zonaLabel] ?? entry.acuicultura_ha.total;
          const haPrev = i > 0
            ? (superficie[i - 1].acuicultura_ha[zonaLabel] ?? superficie[i - 1].acuicultura_ha.total)
            : null;
          const diff = haPrev !== null ? (ha - haPrev).toFixed(1) : "";
          return [entry.anio, ha.toFixed(1), diff, entry.esEjemplo ? "Sí" : "No"];
        }),
        [""],
        ["CONVERSIONES A ACUICULTURA POR CLASE DE ORIGEN"],
        ["Periodo", "Clase de origen", "Hectáreas"],
        ...conversiones.flatMap((conv) => {
          const src = zonaLabel === "total" ? conv.clases : (conv.zonas[zonaLabel] ?? conv.clases);
          return Object.entries(src)
            .filter(([k]) => k !== "total")
            .map(([cls, ha]) => [conv.periodo, NOMBRES_CLASE[cls] ?? cls, ha.toFixed(1)]);
        }),
        [""],
        ["FACTORES DEL MODELO"],
        ["Factor", "Descripción"],
        ...(modeloData?.factores ?? []).map((f) => [f.nombre, f.descripcion]),
      ];

      const csv  = filas.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
      const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
      const url  = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.download = `geopredict_datos_${localDateStr()}.csv`;
      link.href = url;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Error exportando CSV:", err);
    }
  }

  return (
    <div className="app-shell">
      <TopBar
        zonas={zonas}
        zona={zona}
        setZona={setZona}
        modo={modo}
        setModo={setModo}
        onExportarPng={handleExportarPng}
        onExportarCsv={handleExportarCsv}
      />

      <div className="main-layout">
        <MapView
          modo={modo}
          capasMeta={capasMeta}
          capasVis={capasVis}
          zona={zona}
          zonas={zonas}
          exportRef={mapRef}
          anio={anio}
          setAnio={setAnio}
          distanciaMax={distanciaMax}
          umbralProb={umbralProb}
          tabActiva={tabActiva}
          setCapasVis={setCapasVis}
          zoomRequest={zoomRequest}
          onZoomDone={() => setZoomRequest(null)}
        />

        <SidePanel
          tabActiva={tabActiva}
          setTabActiva={setTabActiva}
          zona={zona}
          zonas={zonas}
          capasVis={capasVis}
          setCapasVis={setCapasVis}
          distanciaMax={distanciaMax}
          setDistanciaMax={setDistanciaMax}
          umbralProb={umbralProb}
          setUmbralProb={setUmbralProb}
          onVerEnMapa={setZoomRequest}
        />
      </div>

      <footer className="footer">
        <span>
          <strong>GeoPredict</strong>
          Prototipo para pruebas de usuario · Sprint 1 · 2026
        </span>
        <span>Proyecto académico — ESPOL</span>
      </footer>
    </div>
  );
}
