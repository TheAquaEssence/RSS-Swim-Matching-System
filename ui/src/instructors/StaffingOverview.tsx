import type { CSSProperties } from "react";
import type { DistributionEntry, StaffingStats } from "../api/instructors";

export type StaffingState = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; stats: StaffingStats };

// Personality color swatches; teaching styles have no inherent color.
const SWATCHES: Readonly<Record<string, string>> = {
  blue: "#3b82f6",
  orange: "#fb923c",
  green: "#4ade80",
  gold: "#eab308",
};

const swatchColor = (name: string | null) => SWATCHES[String(name || "").trim().toLowerCase()] ?? "";

function hueAlpha(hex: string, alpha: number): string {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex);
  if (!m?.[1]) return "";
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

export function StaffingOverview({ state }: { state: StaffingState | null }) {
  return (
    <div className={`instructor-staffing-overview${state ? "" : " hidden"}`} id="instructor-staffing-overview">
      {state?.kind === "loading" && "Loading staffing overview…"}
      {state?.kind === "error" && `Could not load staffing overview: ${state.message}`}
      {state?.kind === "ready" && <OverviewBody stats={state.stats} />}
    </div>
  );
}

function OverviewBody({ stats }: { stats: StaffingStats }) {
  const caps = stats.capabilities;
  const pct = stats.total ? Math.round((stats.complete / stats.total) * 100) : 0;
  const tiles = [
    { value: stats.total, label: "instructors" },
    { value: `${pct}%`, label: "profiles complete" },
    { value: caps.can_teach_babies, label: "teach babies" },
    { value: caps.can_teach_adults, label: "teach adults" },
    { value: caps.can_teach_adapted, label: "teach adapted" },
    { value: caps.is_team_captain, label: "team captains" },
  ];
  return (
    <>
      <div className="staffing-overview-tiles">
        {tiles.map(({ value, label }) => (
          <div className="staffing-overview-tile" key={label}>
            <div className="staffing-overview-tile-value">{String(value)}</div>
            <div className="staffing-overview-tile-label">{label}</div>
          </div>
        ))}
      </div>
      <div className="staffing-overview-columns">
        <Distribution title="Personality colors" entries={stats.colors} kind="color" />
        <Distribution title="Teaching styles" entries={stats.styles} kind="style" />
      </div>
    </>
  );
}

function Distribution({ title, entries, kind }: { title: string; entries: DistributionEntry[]; kind: "color" | "style" }) {
  // "(not set)" rows are missing data, not supply: report them as a footnote.
  const named = entries
    .filter((e) => e.name)
    .sort((a, b) => b.primary - a.primary || b.secondary - a.secondary);
  const notSet = entries.find((e) => !e.name);
  const max = Math.max(1, ...named.flatMap((e) => [e.primary, e.secondary]));

  return (
    <div className="staffing-overview-block">
      <div className="staffing-overview-heading">
        <span>{title}</span>
        <span className="staffing-overview-legend">
          <span className="staffing-overview-legend-swatch staffing-overview-legend-primary" />
          primary
          <span className="staffing-overview-legend-swatch staffing-overview-legend-secondary" />
          secondary
        </span>
      </div>
      {named.map((e) => {
        const swatch = kind === "color" ? swatchColor(e.name) : "";
        const bar = (value: number, secondary: boolean) => {
          const style: CSSProperties = { width: `${Math.round((value / max) * 100)}%` };
          if (swatch) {
            if (secondary) {
              style.background = hueAlpha(swatch, 0.3);
              style.boxShadow = `inset 0 0 0 1px ${swatch}`;
            } else {
              style.background = swatch;
            }
          }
          return (
            <span className="staffing-overview-bar">
              <span className={`staffing-overview-bar-fill${secondary ? " staffing-overview-bar-fill-secondary" : ""}`} style={style} />
            </span>
          );
        };
        return (
          <div className="staffing-overview-row" key={`${e.id}`} title={`${e.name}: ${e.primary} primary, ${e.secondary} secondary`}>
            <span className="staffing-overview-name">
              {swatch && <span className="staffing-overview-dot" style={{ background: swatch }} />}
              {e.name}
            </span>
            <span className="staffing-overview-bars">
              {bar(e.primary, false)}
              {bar(e.secondary, true)}
            </span>
            <span className="staffing-overview-count">
              <span className="staffing-overview-count-num">{String(e.primary)}</span>
              <span className="staffing-overview-count-sep">/</span>
              <span className="staffing-overview-count-num staffing-overview-count-secondary">{String(e.secondary)}</span>
            </span>
          </div>
        );
      })}
      {notSet && notSet.primary > 0 && (
        <div className="staffing-overview-note">
          {`${notSet.primary} instructor${notSet.primary === 1 ? "" : "s"} with no primary ${kind} set`}
        </div>
      )}
      {!named.length && !notSet && <div className="staffing-overview-empty">No instructors in database.</div>}
    </div>
  );
}
