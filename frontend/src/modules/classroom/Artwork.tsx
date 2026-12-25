import type { Track } from './api';

// Simple vector covers keep the directory usable on a disconnected classroom LAN.
function Spark({ x, y, r = 1 }: { x: number; y: number; r?: number }) {
  return (
    <path
      d="M0 -12Q1 -1 11 0Q1 1 0 12Q-1 1 -11 0Q-1 -1 0 -12"
      transform={'translate(' + x + ' ' + y + ') scale(' + r + ')'}
      fill="currentColor"
    />
  );
}

function ListeningArt() {
  return (
    <>
      <rect width="400" height="190" fill="#e1e2ff" />
      <circle cx="227" cy="99" r="136" fill="#c9ceff" />
      <circle cx="227" cy="99" r="114" fill="none" stroke="#f5f4ff" strokeWidth="1.5" />
      <circle cx="227" cy="99" r="100" fill="none" stroke="#e2e6ff" strokeWidth="1.5" />
      <g stroke="#7776ef" strokeWidth="4.5" strokeLinecap="round">
        {[8, 21, 12, 40, 66, 36, 51, 23, 9].map((height, i) => (
          <path key={i} d={'M' + (33 + i * 9) + ' ' + (108 - height / 2) + 'v' + height} />
        ))}
      </g>
      <path d="M326 0h74v190H283c-24-26-7-48 35-74 46-30 40-62 8-116" fill="#b3baff" />
      <g fill="#5547be" transform="translate(262 67) rotate(12)">
        <path d="M0 0h63q14 0 14 14v38q0 12-14 12H30l-14 14V64H0q-12 0-12-12V14Q-12 0 0 0" />
        {[10, 31, 52].map((x) => (
          <circle key={x} cx={x} cy="31" r="5" fill="white" />
        ))}
      </g>
      <ellipse cx="209" cy="165" rx="105" ry="10" fill="#34318c" opacity=".16" />
      <g transform="translate(209 94) rotate(-10)">
        <path
          d="M-65 16V-6a65 65 0 0 1 130 0v22"
          fill="none"
          stroke="#272252"
          strokeWidth="23"
          strokeLinecap="round"
        />
        <path
          d="M-65 16V-6a65 65 0 0 1 130 0v22"
          fill="none"
          stroke="#6052cd"
          strokeWidth="16"
          strokeLinecap="round"
        />
        <path d="M-61 -37Q-39 -80 9 -74" fill="none" stroke="#a9a0ff" strokeWidth="6" strokeLinecap="round" />
        {[-1, 1].map((d) => (
          <g key={d} transform={'scale(' + d + ' 1)'}>
            <rect x="59" y="-4" width="14" height="31" rx="6" fill="#f8d690" />
            <g transform="rotate(14 66 40)">
              <rect x="53" y="14" width="32" height="59" rx="16" fill="#d57438" />
              <rect x="59" y="12" width="29" height="54" rx="14" fill="#ffae59" />
              <path d="M78 21q6 3 5 16" fill="none" stroke="#ffe29e" strokeWidth="4" strokeLinecap="round" />
              <rect x="42" y="9" width="27" height="70" rx="12" fill="#272252" />
              <rect x="41" y="9" width="20" height="64" rx="10" fill="#4941a6" />
              <path d="M47 23v30" stroke="#746ada" strokeWidth="3" strokeLinecap="round" />
            </g>
          </g>
        ))}
      </g>
      <g color="white">
        <Spark x={109} y={52} />
        <Spark x={352} y={137} r={0.8} />
      </g>
      <g color="#665adc">
        <Spark x={69} y={150} r={0.65} />
        <Spark x={282} y={32} r={0.65} />
      </g>
    </>
  );
}

function SpeakingArt() {
  return (
    <>
      <rect width="400" height="190" fill="#ffe1c5" />
      <circle cx="275" cy="79" r="58" fill="#ffb360" />
      <path d="M-12 151Q65 57 155 127T417 75V200H-12" fill="#ffc598" />
      <path d="M-8 131c45-32 104-7 156 24s133 7 197-23l60-4v72H-8" fill="#ef9c84" />
      <g fill="#fff6df">
        <path d="M48 78c0-18 22-21 30-14 6-28 44-23 46 1 9-4 22 3 22 13Z" />
        <path d="M243 49c6-19 20-14 27-13 9-25 31-11 34 1 20-3 19 12 19 12Z" />
      </g>
      <g stroke="#583654" strokeWidth="3" fill="none" strokeLinecap="round">
        <path d="M139 29q5-2 10 5 2-7 9-6m-43 11q4-2 8 3 2-6 7-5" />
      </g>
      <path d="M81 148V93h216v55" fill="#a94449" />
      <path d="M75 99l12-21h208l12 21" fill="#453457" />
      {Array.from({ length: 11 }, (_, i) => (
        <rect x={91 + i * 19} y="109" width="10" height="24" fill="#ffe1ab" key={i} />
      ))}
      <path d="M145 74h91v76h-91z" fill="#fff2dc" />
      <path d="M190 38v-25h34l-7 7 7 7h-31v11" fill="#d65441" />
      <path d="M169 66V48h44v18" fill="#fff5dc" />
      <path d="M164 50l27-21 27 21" fill="#40325b" />
      <path d="M135 80l56-31 56 31z" fill="#e66544" stroke="#fff2dc" strokeWidth="5" />
      <circle cx="191" cy="67" r="7" fill="#fff8da" />
      <path d="M191 63v4l3 1" fill="none" stroke="#69415a" strokeWidth="1.8" />
      <rect x="155" y="86" width="71" height="54" fill="#df886d" />
      <path d="M174 141v-27a17 17 0 1 1 34 0v27" fill="#413057" />
      {[150, 165, 213, 228].map((x) => (
        <rect x={x} y="85" width="7" height="55" fill="#fff6dd" key={x} />
      ))}
      <path d="M138 144h105m-113 7h122" stroke="#753a57" strokeWidth="6" />
      {[
        [48, 114],
        [78, 134],
        [289, 128],
        [334, 104],
        [366, 128],
      ].map(([x, y]) => (
        <g key={x} transform={'translate(' + x + ' ' + y + ')'}>
          <ellipse rx="17" ry="26" fill="#784364" />
          <path d="M0 34V-8M0 4l-7-6m7 16 8-10" stroke="#ffbf90" strokeWidth="2.5" fill="none" />
        </g>
      ))}
      <path d="M0 166q80-31 164-10l32 8q88-18 204-7v34H0" fill="#563460" />
      <path d="M173 154h32l76 37H119" fill="#ffbd88" />
      <path
        d="M179 162C255 202 323 163 302 137"
        fill="none"
        stroke="white"
        strokeWidth="3"
        strokeDasharray="5 6"
        strokeLinecap="round"
      />
      <path
        d="M306 136c-4-16-29-31-29-52a29 29 0 1 1 58 0c0 21-25 36-29 52"
        fill="#fff6df"
        stroke="#f0784c"
        strokeWidth="2.5"
      />
      <circle cx="306" cy="84" r="14" fill="#f16f49" />
      <g color="#fff">
        <Spark x={344} y={61} />
        <Spark x={44} y={96} r={0.6} />
      </g>
    </>
  );
}

function WritingArt() {
  return (
    <>
      <rect width="400" height="190" fill="#dceaff" />
      <path d="M0 145c52-58 119-89 195-66s118-55 205-65v176H0" fill="#b8d3ff" />
      <circle cx="215" cy="111" r="100" fill="#9ebeff" />
      <path
        d="M-3 120q63-56 77 3c13 56-65 50-29 15 31-29 111-2 111-2"
        stroke="#fff"
        opacity=".96"
        strokeDasharray="7 6"
        strokeWidth="2.8"
        fill="none"
      />
      <ellipse cx="207" cy="172" rx="104" ry="9" fill="#434996" opacity=".18" />
      <g transform="translate(141 22) rotate(-10 55 65)">
        <rect x="5" y="4" rx="10" width="118" height="142" fill="#364186" />
        <rect rx="10" width="116" height="142" fill="#6565cf" />
        <rect x="10" y="5" rx="6" width="105" height="130" fill="#fffaf0" />
        <path d="M26 33h61" stroke="#625ddb" strokeWidth="8" strokeLinecap="round" />
        {[55, 72, 89, 106].map((y) => (
          <path
            key={y}
            d={'M26 ' + y + 'h' + (y === 106 ? 38 : 68)}
            stroke="#c4ccec"
            strokeWidth="5"
            strokeLinecap="round"
          />
        ))}
        {[20, 43, 66, 89, 112].map((y) => (
          <path key={y} d={'M-3 ' + y + 'h14'} stroke="#29255d" strokeWidth="6" strokeLinecap="round" />
        ))}
      </g>
      <g transform="translate(241 153) rotate(36)">
        <path d="M-13-122h26V-23L0 0l-13-23z" fill="#ff9863" />
        <rect x="-13" y="-122" width="11" height="99" fill="#ffca72" />
        <path d="M-13-23h26L0 0z" fill="#ffe2c2" />
        <path d="M-6-10H6L0 0z" fill="#27224f" />
        <rect x="-13" y="-143" width="26" height="24" rx="7" fill="#fd7f7c" />
        <rect x="-13" y="-129" width="26" height="11" fill="#444380" />
      </g>
      <g transform="translate(68 54) rotate(-10)">
        <path
          d="M0 0h53a12 12 0 0 1 12 12v30a12 12 0 0 1-12 12h-5v15L28 54H0a12 12 0 0 1-12-12V12A12 12 0 0 1 0 0"
          fill="#fb775f"
        />
        <path d="M26 42C-8 21 16 5 26 18 38 4 60 23 26 42" fill="#fff6ea" />
      </g>
      <g color="#fff">
        <Spark x={315} y={122} />
        <Spark x={338} y={98} r={0.6} />
      </g>
      <g color="#525ab4">
        <Spark x={106} y={138} r={0.8} />
        <Spark x={256} y={24} r={0.7} />
      </g>
    </>
  );
}

export function Cover({ track }: { track: Track }) {
  return (
    <svg className="book-art" viewBox="0 0 400 190" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {track === 'listening' ? <ListeningArt /> : track === 'speaking' ? <SpeakingArt /> : <WritingArt />}
    </svg>
  );
}

export function Companion({ face = 'smile' }: { face?: string }) {
  return (
    <svg className="class-companion" viewBox="0 0 100 96" aria-hidden="true">
      <path d="M50 19V8" stroke="#ffc26e" strokeWidth="5" />
      <circle cx="50" cy="8" r="6" fill="#ffad54" />
      <rect x="4" y="36" width="92" height="33" rx="13" fill="#ffa256" />
      <rect x="14" y="15" width="72" height="69" rx="29" fill="#c5c5f9" />
      <rect x="14" y="14" width="72" height="64" rx="29" fill="#fffcf5" />
      <rect x="21" y="27" width="58" height="40" rx="18" fill="#292653" />
      {face === 'grin' ? (
        <path
          d="M30 47q5-10 10 0m20 0q5-10 10 0"
          stroke="#ffd18a"
          strokeWidth="4"
          strokeLinecap="round"
          fill="none"
        />
      ) : face === 'silent' ? (
        <path d="M32 45h8m20 0h8" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
      ) : (
        <g fill="#fff">
          <rect x="32" y={face === 'thinking' ? 34 : 38} width="7" height="12" rx="3.5" />
          <rect x="61" y="38" width="7" height="12" rx="3.5" />
        </g>
      )}
      <path
        d={face === 'thinking' ? 'M48 57h5' : 'M44 54q6 7 12 0'}
        fill="none"
        stroke="#ffbd74"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}
