import React, { useState } from "react";
import { Layers, Plus, Trash2 } from "lucide-react";
import type { JobPreset } from "../types/sheetiq";

interface JobPresetsPageProps {
  presets: JobPreset[];
  onCreate: (preset: Omit<JobPreset, "id" | "is_default">) => Promise<void>;
  onDelete: (id: number) => Promise<void>;
}

export const JobPresetsPage: React.FC<JobPresetsPageProps> = ({
  presets,
  onCreate,
  onDelete,
}) => {
  const [name, setName] = useState("");
  const [materialName, setMaterialName] = useState("Custom");
  const [expectedThickness, setExpectedThickness] = useState(3.0);
  const [tolerance, setTolerance] = useState(0.25);
  const [maxSkew, setMaxSkew] = useState(2.0);
  const [width, setWidth] = useState(200);
  const [height, setHeight] = useState(150);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError("Preset name is required.");
      return;
    }
    try {
      await onCreate({
        name: name.trim(),
        material_name: materialName.trim(),
        expected_thickness_mm: expectedThickness,
        thickness_tolerance_mm: tolerance,
        max_skew_deg: maxSkew,
        workpiece_width_mm: width,
        workpiece_height_mm: height,
        notes: notes.trim(),
      });
      setName("");
      setNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save preset.");
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <Layers size={15} color="#f97316" />
            Saved Material Job Presets ({presets.length})
          </span>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Preset Name</th>
                <th>Material</th>
                <th>Thickness</th>
                <th>Max Skew</th>
                <th>Dimensions</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {presets.map((p) => (
                <tr key={p.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>{p.name}</div>
                    {p.notes && (
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{p.notes}</div>
                    )}
                  </td>
                  <td>{p.material_name}</td>
                  <td className="mono">
                    {p.expected_thickness_mm.toFixed(2)} ± {p.thickness_tolerance_mm.toFixed(2)} mm
                  </td>
                  <td className="mono">±{p.max_skew_deg.toFixed(2)}°</td>
                  <td className="mono">
                    {p.workpiece_width_mm ?? "-"} × {p.workpiece_height_mm ?? "-"} mm
                  </td>
                  <td>
                    {p.is_default ? (
                      <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Default</span>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-danger"
                        style={{ padding: "5px 9px", fontSize: 12 }}
                        onClick={() => onDelete(p.id)}
                      >
                        <Trash2 size={13} />
                        Delete
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <form className="card" onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <span className="card-title">
            <Plus size={15} color="#f97316" />
            Create Custom Job Preset
          </span>
        </div>

        <div>
          <label className="field-label">Preset Name</label>
          <input
            className="input"
            placeholder="e.g., Laser Acrylic 5mm"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <div>
            <label className="field-label">Material Type</label>
            <input
              className="input"
              value={materialName}
              onChange={(e) => setMaterialName(e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Expected Thickness (mm)</label>
            <input
              className="input mono"
              type="number"
              step="0.1"
              min="0.5"
              value={expectedThickness}
              onChange={(e) => setExpectedThickness(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="field-label">Thickness Tolerance (±mm)</label>
            <input
              className="input mono"
              type="number"
              step="0.05"
              min="0.02"
              value={tolerance}
              onChange={(e) => setTolerance(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="field-label">Max Permitted Skew (±deg)</label>
            <input
              className="input mono"
              type="number"
              step="0.1"
              min="0.1"
              value={maxSkew}
              onChange={(e) => setMaxSkew(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="field-label">Width (mm, optional)</label>
            <input
              className="input mono"
              type="number"
              step="1"
              value={width}
              onChange={(e) => setWidth(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="field-label">Height (mm, optional)</label>
            <input
              className="input mono"
              type="number"
              step="1"
              value={height}
              onChange={(e) => setHeight(Number(e.target.value))}
            />
          </div>
        </div>

        <div>
          <label className="field-label">Notes</label>
          <input
            className="input"
            placeholder="Optional machining or tolerance notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </div>

        {error && (
          <div style={{ color: "#fca5a5", fontSize: 12 }}>{error}</div>
        )}

        <button type="submit" className="btn btn-primary">
          <Plus size={15} />
          Save Job Preset
        </button>
      </form>
    </div>
  );
};
