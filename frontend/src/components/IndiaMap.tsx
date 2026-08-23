import { useEffect, useMemo, useRef, useState } from "react";
import { geoMercator, geoPath } from "d3-geo";
import { riskColor } from "../lib/fmt";

export interface DistrictRow {
  id: number;
  name: string;
  state_code: string;
  lat: number;
  lng: number;
  risk: number;
  n_facilities: number;
  n_at_risk: number;
  outbreak: boolean;
}

interface Props {
  districts?: DistrictRow[];
  outbreaks?: { district_id: number; label: string; district: string; kind: string }[];
  onSelectDistrict?: (d: DistrictRow) => void;
  onSelectOutbreak?: (o: { district_id: number; label: string; district: string; kind: string }) => void;
  height?: number;
}

const W = 640;
const H = 700;

export default function IndiaMap({ districts, outbreaks = [], onSelectDistrict, onSelectOutbreak, height = H }: Props) {
  const [geo, setGeo] = useState<any>(null);
  const [hover, setHover] = useState<{ x: number; y: number; row: DistrictRow } | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    fetch("/geo/india-states.geojson")
      .then((r) => r.json())
      .then((j) => alive && setGeo(j))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const { paths, project } = useMemo(() => {
    if (!geo)
      return {
        paths: [] as { key: string; d: string }[],
        project: (p: [number, number]): [number, number] => [0, 0],
      };
    const projection = geoMercator().fitExtent(
      [
        [10, 10],
        [W - 10, H - 10],
      ],
      geo,
    );
    const path = geoPath(projection);
    const paths = (geo.features || [])
      .filter((f: any) => f.properties?.district)
      .map((f: any) => ({
        key: `${f.properties.st_nm}|${f.properties.district}`,
        d: path(f) as string,
      }));
    return {
      paths,
      project: (p: [number, number]) => (projection(p) ?? [0, 0]) as [number, number],
    };
  }, [geo]);

  const riskByKey = useMemo(() => {
    const m = new Map<string, DistrictRow>();
    for (const d of districts ?? []) m.set(`${stateName(d.state_code)}|${d.name}`, d);
    return m;
  }, [districts]);

  const obPoints = useMemo(() => {
    return outbreaks
      .map((ob) => {
        const row = districts?.find((d) => d.id === ob.district_id);
        if (!row) return null;
        const [x, y] = project([row.lng, row.lat]);
        return { ...ob, x, y };
      })
      .filter(Boolean) as { x: number; y: number; district_id: number; kind: string; district: string; label: string }[];
  }, [outbreaks, districts, project]);

  return (
    <div ref={wrapRef} className="relative w-full" style={{ maxWidth: W }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height }} className="select-none">
        <g>
          {paths.map((p: { key: string; d: string }) => {
            const row = riskByKey.get(p.key);
            const fill = row ? riskColor(row.risk) : "rgba(30,41,59,0.7)";
            return (
              <path
                key={p.key}
                d={p.d}
                fill={fill}
                stroke="rgba(2,6,23,0.85)"
                strokeWidth={0.4}
                className={row ? "cursor-pointer transition-[fill] duration-500" : ""}
                onMouseMove={(e) => {
                  if (!row) return;
                  const rect = wrapRef.current!.getBoundingClientRect();
                  const scale = rect.width / W;
                  setHover({ x: e.clientX - rect.left + 12 / scale, y: e.clientY - rect.top + 8 / scale, row });
                }}
                onMouseLeave={() => setHover(null)}
                onClick={() => row && onSelectDistrict?.(row)}
              />
            );
          })}
          {obPoints.map((o, i) => (
            <g
              key={i}
              transform={`translate(${o.x},${o.y})`}
              className={onSelectOutbreak ? "cursor-pointer" : ""}
              onClick={() => onSelectOutbreak?.(o)}
            >
              <circle r={5} fill="rgba(244,63,94,0.9)" />
              <circle r={5} fill="none" stroke="rgba(244,63,94,0.8)" strokeWidth={1.4} className="ping-ring" />
              {onSelectOutbreak && <circle r={14} fill="transparent" />}
            </g>
          ))}
        </g>
      </svg>
      {hover && (
        <div
          className="pointer-events-none absolute z-20 rounded-lg border border-slate-700 bg-slate-950/95 px-3 py-2 text-xs shadow-xl"
          style={{ left: hover.x, top: hover.y }}
        >
          <div className="font-semibold text-slate-100">
            {hover.row.name} <span className="text-slate-400">· {hover.row.state_code}</span>
          </div>
          <div className="mt-1 num text-slate-300">
            Risk {(hover.row.risk * 100).toFixed(0)} · {hover.row.n_at_risk}/{hover.row.n_facilities} facilities at risk
          </div>
          {hover.row.outbreak && <div className="mt-0.5 text-rose-400">Active outbreak</div>}
        </div>
      )}
    </div>
  );
}

// minimal ISO-code -> map key mapping; the geojson stores full state names in st_nm,
// but we only need the code->name bridge for keys, so reuse backend codes via a static table.
const CODE_TO_NAME: Record<string, string> = {
  AN: "Andaman and Nicobar Islands", AP: "Andhra Pradesh", AR: "Arunachal Pradesh", AS: "Assam",
  BR: "Bihar", CH: "Chandigarh", CG: "Chhattisgarh", DN: "Dadra and Nagar Haveli and Daman and Diu",
  DL: "Delhi", GA: "Goa", GJ: "Gujarat", HR: "Haryana", HP: "Himachal Pradesh", JK: "Jammu and Kashmir",
  JH: "Jharkhand", KA: "Karnataka", KL: "Kerala", LA: "Ladakh", LD: "Lakshadweep", MP: "Madhya Pradesh",
  MH: "Maharashtra", MN: "Manipur", ML: "Meghalaya", MZ: "Mizoram", NL: "Nagaland", OD: "Odisha",
  PY: "Puducherry", PB: "Punjab", RJ: "Rajasthan", SK: "Sikkim", TN: "Tamil Nadu", TG: "Telangana",
  TR: "Tripura", UP: "Uttar Pradesh", UK: "Uttarakhand", WB: "West Bengal",
};

function stateName(code: string): string {
  return CODE_TO_NAME[code] ?? code;
}
