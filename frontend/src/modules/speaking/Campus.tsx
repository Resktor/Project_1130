import { routes, type Materials, type NodeId, type Route, type Session } from './session';

// Restrained architectural map palette aligned with WritingModule (#5146cb indigo + neutral slate/earth tones)
export const ink: Record<NodeId, string> = {
  T: '#a35638',
  R: '#9c6a15',
  H: '#2f648a',
  G: '#5146cb',
  P: '#414969',
  D: '#5146cb',
};

const paths: Record<'G' | Route, string> = {
  G: 'M380 462 L380 350',
  T: 'M380 350 L170 350 L170 116 L380 116',
  R: 'M380 350 L380 116',
  H: 'M380 350 L590 350 L590 116 L380 116',
};

const coords: Record<NodeId, [number, number]> = {
  G: [380, 462],
  P: [380, 350],
  T: [170, 232],
  R: [380, 232],
  H: [590, 232],
  D: [380, 116],
};

function ArchitecturalBase() {
  return (
    <>
      {/* Subtle warm-gray architectural floorplan ground */}
      <rect width="760" height="532" fill="#f3f4ef" />

      {/* Quiet architectural lawn quadrants */}
      <rect x="34" y="34" width="692" height="464" rx="14" fill="#eef1ea" stroke="#d9e0d7" strokeWidth="1.5" />
      <rect x="64" y="148" width="76" height="172" rx="8" fill="#e5e4f4" />
      <rect x="234" y="156" width="108" height="156" rx="8" fill="#e5e4f4" />
      <rect x="418" y="156" width="108" height="156" rx="8" fill="#e5e4f4" />
      <rect x="624" y="148" width="76" height="172" rx="8" fill="#e5e4f4" />
      <rect x="64" y="378" width="246" height="90" rx="8" fill="#e5ece4" />
      <rect x="450" y="378" width="246" height="90" rx="8" fill="#e5ece4" />

      {/* Clean architectural building footprints (plan view, no cartoon facades) */}
      {/* Student Center (North) */}
      <g>
        <rect x="278" y="48" width="204" height="52" rx="6" fill="#ffffff" stroke="#d0d3e6" strokeWidth="1.8" />
        <rect x="292" y="58" width="176" height="32" rx="3" fill="#f5f8f5" stroke="#e2e3ef" strokeWidth="1" />
      </g>

      {/* Library Building (West) */}
      <g>
        <rect x="66" y="182" width="72" height="102" rx="6" fill="#ffffff" stroke="#d0d3e6" strokeWidth="1.8" />
        <line x1="66" y1="216" x2="138" y2="216" stroke="#e2e8e2" strokeWidth="1.2" />
        <line x1="66" y1="250" x2="138" y2="250" stroke="#e2e8e2" strokeWidth="1.2" />
      </g>

      {/* Central Market Pavilion footprint (Center-West / Center-East flanking ramp) */}
      <rect x="274" y="196" width="64" height="72" rx="6" fill="#ffffff" stroke="#cfd8d1" strokeWidth="1.5" />
      <rect x="422" y="196" width="64" height="72" rx="6" fill="#ffffff" stroke="#cfd8d1" strokeWidth="1.5" />

      {/* Glass Hall Covered Corridor footprint (East) */}
      <g>
        <rect x="624" y="176" width="66" height="114" rx="6" fill="#eef6f9" stroke="#b3cbd6" strokeWidth="1.8" />
        <line x1="624" y1="204" x2="690" y2="204" stroke="#cfe0e7" strokeWidth="1.2" />
        <line x1="624" y1="233" x2="690" y2="233" stroke="#cfe0e7" strokeWidth="1.2" />
        <line x1="624" y1="262" x2="690" y2="262" stroke="#cfe0e7" strokeWidth="1.2" />
      </g>

      {/* Pedestrian road network (crisp architectural corridors) */}
      <g fill="none" stroke="#d5ddd6" strokeWidth="26" strokeLinecap="round" strokeLinejoin="round">
        <path d="M380 476 L380 116" />
        <path d="M170 350 L590 350" />
        <path d="M170 350 L170 116 L590 116 L590 350" />
      </g>
      <g fill="none" stroke="#ffffff" strokeWidth="22" strokeLinecap="round" strokeLinejoin="round">
        <path d="M380 476 L380 116" />
        <path d="M170 350 L590 350" />
        <path d="M170 350 L170 116 L590 116 L590 350" />
      </g>

      {/* Central Plaza circular architectural node */}
      <circle cx="380" cy="350" r="36" fill="#ffffff" stroke="#cdd7cf" strokeWidth="2" />
      <circle cx="380" cy="350" r="24" fill="#f6f6fc" stroke="#dce3dc" strokeWidth="1.2" />

      {/* Main Gate entrance threshold (South) */}
      <rect x="334" y="454" width="92" height="16" rx="4" fill="#ffffff" stroke="#d0d3e6" strokeWidth="1.5" />

      {/* Stair step hatching indicator on Library Terrace (attribute icon, distinct from dashed route state) */}
      <g transform="translate(154 258)" stroke="#a35638" strokeWidth="1.6" opacity="0.85">
        <line x1="0" y1="0" x2="32" y2="0" />
        <line x1="0" y1="5" x2="32" y2="5" />
        <line x1="0" y1="10" x2="32" y2="10" />
      </g>

      {/* Minimal North Arrow & Scale Indicator */}
      <g transform="translate(64 68)" fill="#4d6760" textAnchor="middle">
        <circle r="16" fill="#ffffff" stroke="#d4ddd6" strokeWidth="1.2" />
        <path d="M0 -10 L5 5 L0 2 L-5 5 Z" fill="#5146cb" />
        <text y="28" fontSize="11" fontWeight="700" letterSpacing="1">
          N
        </text>
      </g>
      <g transform="translate(626 486)" fill="#626981">
        <line x1="0" y1="0" x2="72" y2="0" stroke="#626981" strokeWidth="2" />
        <line x1="0" y1="-4" x2="0" y2="4" stroke="#626981" strokeWidth="1.5" />
        <line x1="72" y1="-4" x2="72" y2="4" stroke="#626981" strokeWidth="1.5" />
        <text x="36" y="-6" fontSize="10" fontWeight="600" textAnchor="middle">
          100 m
        </text>
      </g>
    </>
  );
}

export function Campus({
  s,
  map,
  onPoint,
}: {
  s: Pick<Session,'chosenRoute'|'confirmedRoute'|'activePointing'|'candidate'|'retellIndex'> & {
    currentDirective: Pick<Session["currentDirective"],"mapFocus">;
    workshop?: {closed?:Route};
  };
  map: Pick<Materials,'nodes'|'routes'>;
  onPoint: (key: Route) => void;
}) {
  const chosen = s.chosenRoute;
  const fixed = s.confirmedRoute;
  const focus = s.activePointing || s.candidate || s.currentDirective.mapFocus;
  const route = chosen && paths[chosen];
  const part = s.retellIndex;

  return (
    <div className="welcome-map-frame">
      <svg viewBox="0 0 760 532" className="welcome-map" role="group" aria-label="校园建筑平面导览图">
        <ArchitecturalBase />

        {/* Base route strokes: solid lines for all routes (accessibility attributes shown on badges, never dashed) */}
        <g strokeLinecap="round" strokeLinejoin="round" fill="none">
          {(['G', ...routes] as const).map((key) => {
            const dimmed = Boolean(chosen && key !== 'G' && key !== chosen);
            const focused = focus === key;
            return (
              <g key={key} opacity={dimmed ? 0.3 : 1}>
                <path d={paths[key]} stroke="#ffffff" strokeWidth={focused ? 12 : 9} />
                <path
                  d={paths[key]}
                  stroke={ink[key]}
                  strokeOpacity={focused ? 1 : 0.78}
                  strokeWidth={focused ? 7 : 4.5}
                />
              </g>
            );
          })}

          {/* Selected / Confirmed Route Overlay: dashed = pending confirmation, solid = confirmed */}
          {route && (
            <g stroke="#5146cb" strokeLinecap="round" strokeLinejoin="round">
              <path d={paths.G + ' ' + route} stroke="#ffffff" strokeWidth="13" />
              {[paths.G, route].map((seg, i) => (
                <path
                  key={i}
                  d={seg}
                  strokeWidth="7.5"
                  strokeDasharray={fixed ? undefined : '11 7'}
                  opacity={fixed || part > i ? 1 : 0.65}
                />
              ))}
              {!fixed && part > 0 && part < 4 && (
                <path
                  stroke="#665ace"
                  strokeWidth="15"
                  opacity="0.28"
                  d={part === 1 ? paths.G : route}
                  pathLength={100}
                  strokeDasharray={part === 1 ? undefined : '50 50'}
                  strokeDashoffset={part === 3 ? 50 : 0}
                />
              )}
            </g>
          )}
        </g>

        {s.workshop?.closed && (
          <g transform={`translate(${coords[s.workshop.closed][0]} 306)`} pointerEvents="none">
            <rect x="-54" y="-14" width="108" height="28" rx="6" fill="#993826" />
            <text y="5" textAnchor="middle" fontWeight="700" fontSize="14" fill="white">临时封闭</text>
          </g>
        )}
        {!chosen && routes.map(k => (
          <path key={k} d={paths[k]} strokeWidth="28" stroke="transparent" fill="none"
            style={{cursor:'pointer'}} onClick={() => onPoint(k)} aria-hidden="true"/>
        ))}
        {/* Interactive Landmark Nodes & Labels */}
        {(['G', 'D', 'P', ...routes] as const).map((k) => {
          const [x, y] = coords[k];
          const branch = k === 'T' || k === 'H' || k === 'R';
          const pointing = branch && !chosen ? () => onPoint(k) : undefined;
          const active = focus === k || s.candidate === k;
          const isChosen = chosen === k;
          const routeMeta = branch ? map.routes[k] : null;
          const label = map.nodes[k];
          const labelWidth = Math.max(112, label.length * 8.6 + 24);
          const labelOffsetY = k === 'D' ? -40 : k === 'G' ? 36 : k === 'P' ? 42 : -44;
          const metaText = routeMeta
            ? `${routeMeta.meters}m · ${Math.floor(routeMeta.seconds / 60)}:${String(routeMeta.seconds % 60).padStart(2, '0')} · ${routeMeta.stairs ? '有台阶' : '无台阶'}`
            : null;

          return (
            <g
              key={k}
              transform={`translate(${x} ${y})`}
              textAnchor="middle"
              role={pointing ? 'button' : undefined}
              aria-pressed={pointing ? active : undefined}
              aria-label={pointing ? '指向 ' + label : undefined}
              tabIndex={pointing ? 0 : undefined}
              onClick={pointing}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  pointing?.();
                }
              }}
              style={{ cursor: pointing ? 'pointer' : 'default' }}
            >
              {branch && <rect x="-78" y="-61" width="156" height="94" rx="12" fill="transparent" />}
              {active && (
                <circle
                  r="25"
                  fill="#fdf3d7"
                  stroke={ink[k]}
                  strokeWidth="2.5"
                  strokeDasharray={s.candidate === k ? '5 4' : undefined}
                />
              )}
              <circle
                r="15"
                fill={isChosen ? '#5146cb' : ink[k]}
                stroke="#ffffff"
                strokeWidth="3"
              />
              <text y="5" fontSize="14" fontWeight="700" fill="#ffffff">
                {k}
              </text>

              {/* Landmark Name Pill */}
              <rect
                x={-labelWidth / 2}
                y={labelOffsetY - 14}
                rx="7"
                width={labelWidth}
                height="24"
                fill={active ? '#fff6db' : '#ffffff'}
                stroke={active ? ink[k] : '#d4ddd6'}
                strokeWidth={active ? '1.6' : '1.1'}
              />
              <text
                y={labelOffsetY + 2}
                fontSize="13.5"
                fontWeight="700"
                fill="#212541"
              >
                {label}
              </text>

              {/* Compact Route Attribute Tag (meters / time / stairs) */}
              {metaText && (
                <g transform={`translate(0 ${labelOffsetY + 22})`}>
                  <rect
                    x="-68"
                    y="-10"
                    width="136"
                    height="19"
                    rx="9.5"
                    fill={routeMeta?.stairs ? '#faebe4' : '#eeedff'}
                    stroke={routeMeta?.stairs ? '#e2c1b4' : '#c2ddd0'}
                    strokeWidth="1"
                  />
                  <text
                    y="3"
                    fontSize="10.5"
                    fontWeight="600"
                    fill={routeMeta?.stairs ? '#8f3f24' : '#5146cb'}
                  >
                    {metaText}
                  </text>
                </g>
              )}
            </g>
          );
        })}
      </svg>

      <div className="welcome-map-legend" aria-label="图例说明">
        <span>
          <i className="legend-solid" />
          三条候选路线（点击路线节点可指图）
        </span>
        <span>
          <i className="legend-dashed" />
          虚线：新生初步选择，待确认
        </span>
        <span>
          <i className="legend-confirmed" />
          粗实线：双方已确认路线
        </span>
      </div>
    </div>
  );
}
