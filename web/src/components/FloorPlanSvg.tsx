import React from "react";
import { familySeatDemand, hasColdSensitive, hasWheelchair } from "../engine";
import type { DiffItem, Family, Instance, Plan } from "../types";

interface Props {
  instance: Instance;
  plan: Plan | null;
  diff: DiffItem[];
  selectedTableId: string | null;
  onSelectTable: (tableId: string) => void;
}

export const FloorPlanSvg: React.FC<Props> = ({
  instance,
  plan,
  diff,
  selectedTableId,
  onSelectTable,
}) => {
  const { venue, tables, families } = instance;
  const scale = 18;
  const pad = 20;
  const svgW = venue.width_m * scale + pad * 2;
  const svgH = venue.height_m * scale + pad * 2;

  const movedTargetTables = new Set(diff.map((d) => d.toTable));
  const famsByTable = new Map<string, Family[]>();
  for (const t of tables) famsByTable.set(t.id, []);
  if (plan) {
    for (const f of families) {
      const tid = plan.assignments[f.id];
      if (tid && famsByTable.has(tid)) {
        famsByTable.get(tid)!.push(f);
      }
    }
  }

  return (
    <div className="svg-wrapper">
      <div className="legend" aria-label="Floor plan legend">
        <span className="legend-item"><span className="swatch draught" /> Draught zone</span>
        <span className="legend-item"><span className="swatch heater" /> Heater zone</span>
        <span className="legend-item"><span className="swatch moved" /> Moved table</span>
        <span className="legend-item"><span className="swatch blocked" /> Blocked</span>
        <span className="legend-item">♿ Wheelchair</span>
        <span className="legend-item">❄ Elder (cold-sensitive)</span>
      </div>

      <svg
        viewBox={`0 0 ${svgW} ${svgH}`}
        className="floor-svg"
        role="img"
        aria-label="Wedding venue floor plan with tables, draught zones, heaters, and accessible paths"
      >
        {/* Venue floor */}
        <rect
          x={pad}
          y={pad}
          width={venue.width_m * scale}
          height={venue.height_m * scale}
          fill="#f8fafc"
          stroke="#334155"
          strokeWidth={2}
          rx={6}
        />

        {/* Draught & Heater zones */}
        {venue.zones.map((z) => {
          const pts = z.polygon.map(([x, y]) => `${pad + x * scale},${pad + y * scale}`).join(" ");
          const isDraught = z.type === "draught";
          return (
            <g key={z.id}>
              <polygon
                points={pts}
                fill={isDraught ? "rgba(59,130,246,0.18)" : "rgba(249,115,22,0.20)"}
                stroke={isDraught ? "#2563eb" : "#ea580c"}
                strokeWidth={1.5}
                strokeDasharray={isDraught ? "5,3" : undefined}
              />
              {z.polygon[0] && (
                <text
                  x={pad + z.polygon[0][0] * scale + 6}
                  y={pad + z.polygon[0][1] * scale + 16}
                  fontSize={11}
                  fontWeight={600}
                  fill={isDraught ? "#1d4ed8" : "#c2410c"}
                >
                  {isDraught ? "❄ DRAUGHT" : "🔥 HEATER"}
                </text>
              )}
            </g>
          );
        })}

        {/* Wheelchair-accessible main aisle overlay from entrances */}
        {venue.entrances.map((ent, idx) => (
          <g key={`ent-${idx}`}>
            <line
              x1={pad + ent.x * scale}
              y1={pad + ent.y * scale}
              x2={pad + (venue.width_m - 4) * scale}
              y2={pad + ent.y * scale}
              stroke="#0d9488"
              strokeWidth={2}
              strokeDasharray="6,4"
              opacity={0.55}
            />
            <rect
              x={pad + ent.x * scale - 12}
              y={pad + ent.y * scale - 10}
              width={24}
              height={20}
              fill="#0f766e"
              rx={3}
            />
            <text
              x={pad + ent.x * scale}
              y={pad + ent.y * scale + 4}
              textAnchor="middle"
              fontSize={9}
              fill="#ffffff"
              fontWeight={700}
            >
              DOOR
            </text>
          </g>
        ))}

        {/* Obstacles */}
        {venue.obstacles.map((obs, idx) => (
          <rect
            key={`obs-${idx}`}
            x={pad + obs.x * scale}
            y={pad + obs.y * scale}
            width={obs.w * scale}
            height={obs.h * scale}
            fill="#64748b"
            rx={3}
          />
        ))}

        {/* Tables */}
        {tables.map((t) => {
          const cx = pad + t.x * scale;
          const cy = pad + t.y * scale;
          const r = (t.radius_m ?? 1.0) * scale;
          const occ = famsByTable.get(t.id) ?? [];
          const used = occ.reduce((s, f) => s + familySeatDemand(f), 0);
          const hasWc = occ.some(hasWheelchair);
          const hasCold = occ.some(hasColdSensitive);
          const isMoved = movedTargetTables.has(t.id);
          const isSelected = selectedTableId === t.id;

          let fill = "#ffffff";
          let stroke = "#475569";
          if (t.blocked) {
            fill = "#e2e8f0";
            stroke = "#94a3b8";
          } else if (used > t.capacity) {
            fill = "#fee2e2";
            stroke = "#dc2626";
          } else if (used > 0) {
            fill = "#ecfdf5";
            stroke = "#059669";
          }
          if (isMoved) stroke = "#7c3aed";

          return (
            <g
              key={t.id}
              tabIndex={0}
              role="button"
              aria-label={`Table ${t.id}, ${used} of ${t.capacity} seats${t.blocked ? ", blocked" : ""}`}
              onClick={() => onSelectTable(t.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectTable(t.id);
                }
              }}
              style={{ cursor: "pointer" }}
            >
              {isMoved && (
                <circle
                  cx={cx}
                  cy={cy}
                  r={r + 5}
                  fill="none"
                  stroke="#7c3aed"
                  strokeWidth={2.5}
                />
              )}
              <circle
                cx={cx}
                cy={cy}
                r={r}
                fill={fill}
                stroke={stroke}
                strokeWidth={isSelected ? 3.5 : 1.8}
              />
              <text x={cx} y={cy - 3} textAnchor="middle" fontSize={10} fontWeight={700} fill="#0f172a">
                {t.id}
              </text>
              <text x={cx} y={cy + 9} textAnchor="middle" fontSize={9} fill="#334155">
                {t.blocked ? "BLK" : `${used}/${t.capacity}`}
              </text>
              {(hasWc || hasCold) && (
                <text x={cx} y={cy - r - 3} textAnchor="middle" fontSize={10} fill="#0f172a">
                  {hasWc ? "♿" : ""}
                  {hasCold ? "❄" : ""}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
};
