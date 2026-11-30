import { useState, useEffect, useRef } from "react";
import "./index.css";
import html2canvas from "html2canvas";

import { getZonas, getCapasMeta, getSuperficie, getConversiones } from "./services/datos";
import TopBar    from "./components/TopBar";
import MapView   from "./components/MapView";
import SidePanel from "./components/SidePanel";

export default function App() {
  const [zonas,     setZonas]     = useState([]);
  const [capasMeta, setCapasMeta] = useState(null);
  const [zona,      setZona]      = useState(null);
  const [modo,      setModo]      = useState("historico");
  const [tabActiva, setTabActiva] = useState("estadisticas");
  const [capasVis,  setCapasVis]  = useState({ manglar: false, areasProtegidas: false });

  const mapRef = useRef(null);  // referencia al div del mapa para exportar

  useEffect(() => {
    getZonas().then(setZonas).catch(console.error);
    getCapasMeta().then(setCapasMeta).catch(console.error);
  }, []);

  async function handleExportar() {
    // Intentar con html2canvas; fallback a window.print()
    if (mapRef.current) {
      try {
        const canvas = await html2canvas(mapRef.current, {
          useCORS: true,
          allowTaint: false,
          backgroundColor: "#eef5f7",
          scale: 1.5,
          logging: false,
        });

        const link = document.createElement("a");
        link.download = `geopredict_${modo}_${new Date().toISOString().slice(0, 10)}.png`;
        link.href = canvas.toDataURL("image/png");
        link.click();
      } catch {
        window.print();
      }
    } else {
      window.print();
    }

    // Exportar CSV de estadísticas
    await exportarCSV();
  }

  async function exportarCSV() {
    try {
      const [superficie, conversiones] = await Promise.all([
        getSuperficie(),
        getConversiones(),
      ]);

      const zonaLabel = zona ?? "total";
      const filas = [
        ["GeoPredict — Exportación de datos"],
        [`Zona: ${zona ? zonas.find((z) => z.id === zona)?.nombre ?? zona : "Toda el área"}`],
        [`Modo: ${modo}  |  Fecha: ${new Date().toLocaleDateString("es-EC")}`],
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
        ["CONVERSIONES A ACUICULTURA POR CLASE"],
        ["Periodo", "Clase de origen", "Hectáreas"],
        ...conversiones.flatMap((conv) => {
          const src = zonaLabel === "total" ? conv.clases : (conv.zonas[zonaLabel] ?? conv.clases);
          return Object.entries(src)
            .filter(([k]) => k !== "total")
            .map(([cls, ha]) => [conv.periodo, cls, ha.toFixed(1)]);
        }),
      ];

      const csv = filas.map((r) => r.join(",")).join("\n");
      const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
      const url  = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.download = `geopredict_datos_${new Date().toISOString().slice(0, 10)}.csv`;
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
        onExportar={handleExportar}
      />

      <div className="main-layout">
        <MapView
          modo={modo}
          capasMeta={capasMeta}
          capasVis={capasVis}
          zona={zona}
          zonas={zonas}
          exportRef={mapRef}
        />

        <SidePanel
          tabActiva={tabActiva}
          setTabActiva={setTabActiva}
          zona={zona}
          zonas={zonas}
          capasVis={capasVis}
          setCapasVis={setCapasVis}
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
