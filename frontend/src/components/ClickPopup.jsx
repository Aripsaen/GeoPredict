import { nombreClase } from "../services/datos";

function fmt(n) {
  return new Intl.NumberFormat("es-EC").format(n);
}

function fmtProb(p) {
  return `${(p * 100).toFixed(1)} %`;
}

export default function ClickPopup({ info, onClose }) {
  if (!info) return null;

  return (
    <div className="click-popup" role="dialog" aria-label="Información del punto">
      <div className="click-popup-header">
        <strong>Consulta de punto</strong>
        <button className="click-popup-close" onClick={onClose} aria-label="Cerrar">
          ×
        </button>
      </div>

      <Body info={info} />

      <div style={{ marginTop: 8, fontSize: 9, color: "var(--text-muted)" }}>
        Lat {info.lat.toFixed(5)}, Lon {info.lon.toFixed(5)}
      </div>
    </div>
  );
}

function Body({ info }) {
  if (!info.punto) {
    return (
      <div className="popup-status fuera">
        📍 Punto fuera del área de estudio
      </div>
    );
  }

  // [cls, enAreaProt, enManglar, distAcuic_m, distManglar_m, distAreaProt_m, prob]
  const [cls, prot, mang, distAcuic, distManglar, distProt, prob] = info.punto;

  if (cls === 3) {
    return (
      <>
        <div className="popup-status acuicultura">🦐 Ya es camaronera</div>
        <div className="popup-row">
          <span>Cobertura</span>
          <strong>{nombreClase(cls)}</strong>
        </div>
      </>
    );
  }

  if (prot === 1) {
    return (
      <>
        <div className="popup-status protegida">🛡 No apto: área protegida</div>
        <div className="popup-row">
          <span>Cobertura</span>
          <strong>{nombreClase(cls)}</strong>
        </div>
        {mang === 1 && (
          <div className="popup-row">
            <span>Manglar</span>
            <strong>Sí</strong>
          </div>
        )}
        <div className="popup-row">
          <span>Dist. a acuicultura</span>
          <strong>{fmt(distAcuic)} m</strong>
        </div>
        <div className="popup-row">
          <span>Dist. a manglar</span>
          <strong>{fmt(distManglar)} m</strong>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="popup-status normal">
        📊 Probabilidad de conversión (ejemplo)
      </div>
      <div className="popup-row" style={{ flexDirection: "column", gap: 4 }}>
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <span>Probabilidad</span>
          <strong>{fmtProb(prob)}</strong>
        </div>
        <div className="popup-prob-bar">
          <div
            className="popup-prob-fill"
            style={{ width: `${(prob * 100).toFixed(1)}%` }}
          />
        </div>
      </div>
      <div className="popup-row">
        <span>Cobertura actual</span>
        <strong>{nombreClase(cls)}</strong>
      </div>
      <div className="popup-row">
        <span>Manglar</span>
        <strong>{mang === 1 ? "Sí" : "No"}</strong>
      </div>
      <div className="popup-row">
        <span>Área protegida</span>
        <strong>No</strong>
      </div>
      <div className="popup-row">
        <span>Dist. a acuicultura</span>
        <strong>{fmt(distAcuic)} m</strong>
      </div>
      <div className="popup-row">
        <span>Dist. a manglar</span>
        <strong>{fmt(distManglar)} m</strong>
      </div>
      <div className="popup-row">
        <span>Dist. a área protegida</span>
        <strong>{fmt(distProt)} m</strong>
      </div>
    </>
  );
}
