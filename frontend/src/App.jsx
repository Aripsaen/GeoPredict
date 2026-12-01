import { useState, useEffect, useRef } from "react";
import "./index.css";
import html2canvas from "html2canvas";

import { getZonas, getCapasMeta, getSuperficie, getConversiones, getModelo } from "./services/datos";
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

  const NOMBRES_CLASE = {
    bosque:            "Bosque",
    formacionNatural:  "Formación natural",
    agua:              "Agua",
    manglar:           "Manglar",
    agricultura:       "Agricultura",
    sinVegetacion:     "Área sin vegetación",
  };

  async function handleExportarPng() {
    if (mapRef.current) {
      try {
        const canvas = await html2canvas(mapRef.current, {
          useCORS: true, allowTaint: false,
          backgroundColor: "#eef5f7", scale: 1.5, logging: false,
        });
        const link = document.createElement("a");
        link.download = `geopredict_mapa_${modo}_${new Date().toISOString().slice(0, 10)}.png`;
        link.href = canvas.toDataURL("image/png");
        link.click();
      } catch {
        window.print();
      }
    } else {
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
