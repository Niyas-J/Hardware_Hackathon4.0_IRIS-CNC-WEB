import React, { useEffect, useState } from "react";
import { Download, FileText, Printer, RefreshCw, Search } from "lucide-react";
import { api } from "../api/client";
import type { HistoryRun } from "../types/sheetiq";

export const HistoryPage: React.FC = () => {
  const [runs, setRuns] = useState<HistoryRun[]>([]);
  const [errors, setErrors] = useState<
    Array<{
      id: number;
      created_at: string;
      mode: string;
      stage: string;
      error_code: string;
      message: string;
    }>
  >([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [modeFilter, setModeFilter] = useState("ALL");
  const [selectedRun, setSelectedRun] = useState<HistoryRun | null>(null);

  const loadData = async () => {
    const [h, e] = await Promise.all([
      api.listHistory({ search, status: statusFilter, mode: modeFilter }),
      api.listErrors(),
    ]);
    setRuns(h);
    setErrors(e);
    if (!selectedRun && h.length > 0) setSelectedRun(h[0]);
  };

  useEffect(() => {
    void loadData();
  }, [statusFilter, modeFilter]);

  const exportUrl = `/api/history/export.csv?search=${encodeURIComponent(
    search
  )}&status=${encodeURIComponent(statusFilter)}&mode=${encodeURIComponent(modeFilter)}`;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card no-print">
        <div className="card-header">
          <span className="card-title">
            <FileText size={15} color="#f97316" />
            Measurement History &amp; Reports
          </span>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn" onClick={() => void loadData()}>
              <RefreshCw size={14} />
              Refresh
            </button>
            <a className="btn" href={exportUrl} style={{ textDecoration: "none" }}>
              <Download size={14} />
              Export CSV
            </a>
            <button type="button" className="btn btn-primary" onClick={() => window.print()}>
              <Printer size={14} />
              Print Report
            </button>
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr auto", gap: 10 }}>
          <input
            className="input"
            placeholder="Search material, preset, or scenario..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void loadData();
            }}
          />
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="ALL">All Statuses</option>
            <option value="PASS">PASS Only</option>
            <option value="FAIL">FAIL Only</option>
          </select>
          <select
            className="select"
            value={modeFilter}
            onChange={(e) => setModeFilter(e.target.value)}
          >
            <option value="ALL">All Modes</option>
            <option value="SIMULATED">SIMULATED</option>
            <option value="HARDWARE">HARDWARE</option>
          </select>
          <button type="button" className="btn" onClick={() => void loadData()}>
            <Search size={14} />
            Filter
          </button>
        </div>

        <div className="table-wrap" style={{ marginTop: 14, maxHeight: 320, overflowY: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>Date / Time (UTC)</th>
                <th>Material / Preset</th>
                <th>Thickness</th>
                <th>Skew</th>
                <th>Origin (X, Y)</th>
                <th>Status</th>
                <th>Mode</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ color: "var(--text-muted)", textAlign: "center" }}>
                    No measurement runs recorded yet.
                  </td>
                </tr>
              ) : (
                runs.map((r) => (
                  <tr
                    key={r.id}
                    onClick={() => setSelectedRun(r)}
                    style={{
                      cursor: "pointer",
                      background:
                        selectedRun?.id === r.id ? "rgba(249, 115, 22, 0.1)" : undefined,
                    }}
                  >
                    <td className="mono" style={{ fontSize: 12 }}>
                      {new Date(r.created_at).toLocaleString()}
                    </td>
                    <td>
                      <div style={{ fontWeight: 700 }}>{r.material_name}</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                        {r.preset_name}
                      </div>
                    </td>
                    <td className="mono">{r.thickness_mm.toFixed(3)} mm</td>
                    <td className="mono">{r.skew_deg.toFixed(3)}°</td>
                    <td className="mono">
                      ({r.origin_x_mm.toFixed(2)}, {r.origin_y_mm.toFixed(2)})
                    </td>
                    <td>
                      <span className={`badge ${r.status === "PASS" ? "badge-pass" : "badge-fail"}`}>
                        {r.status}
                      </span>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          r.mode === "SIMULATED" ? "badge-simulated" : "badge-hw-on"
                        }`}
                      >
                        {r.mode}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Printable Measurement Report Card */}
      {selectedRun && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">
              Printable Inspection Report — Run #{selectedRun.id} ({selectedRun.mode})
            </span>
            <span className={`badge ${selectedRun.status === "PASS" ? "badge-pass" : "badge-fail"}`}>
              {selectedRun.status}
            </span>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div>
              <div className="kpi-label">Timestamp</div>
              <div className="mono" style={{ fontSize: 13 }}>{selectedRun.created_at}</div>
            </div>
            <div>
              <div className="kpi-label">Preset / Material</div>
              <div style={{ fontWeight: 700 }}>
                {selectedRun.preset_name} ({selectedRun.material_name})
              </div>
            </div>
            <div>
              <div className="kpi-label">Origin (X, Y)</div>
              <div className="mono">
                ({selectedRun.origin_x_mm.toFixed(3)}, {selectedRun.origin_y_mm.toFixed(3)}) mm
              </div>
            </div>
            <div>
              <div className="kpi-label">Skew / Thickness</div>
              <div className="mono">
                {selectedRun.skew_deg.toFixed(3)}° | {selectedRun.thickness_mm.toFixed(3)} mm
              </div>
            </div>
          </div>

          {selectedRun.failure_reasons.length > 0 && (
            <div style={{ marginTop: 12, color: "#fca5a5", fontSize: 13 }}>
              <strong>Failure Reasons:</strong> {selectedRun.failure_reasons.join(" ")}
            </div>
          )}
        </div>
      )}

      {/* System Error Log */}
      <div className="card no-print">
        <div className="card-header">
          <span className="card-title">Safety &amp; Hardware Error Log ({errors.length})</span>
        </div>
        <div className="table-wrap" style={{ maxHeight: 220, overflowY: "auto" }}>
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Mode</th>
                <th>Stage</th>
                <th>Error Code</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {errors.length === 0 ? (
                <tr>
                  <td colSpan={5} style={{ color: "var(--text-muted)", textAlign: "center" }}>
                    No errors logged.
                  </td>
                </tr>
              ) : (
                errors.map((err) => (
                  <tr key={err.id}>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {new Date(err.created_at).toLocaleString()}
                    </td>
                    <td>{err.mode}</td>
                    <td className="mono">{err.stage}</td>
                    <td className="mono" style={{ color: "#fca5a5" }}>
                      {err.error_code}
                    </td>
                    <td>{err.message}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
