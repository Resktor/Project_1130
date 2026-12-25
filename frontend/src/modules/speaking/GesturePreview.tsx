import {useState} from 'react';

// A visual vocabulary exercise only. No event or command goes to the robot.
export function GesturePreview({task}:{task:string}) {
  const [take,replay]=useState(0);
  const walk=['start','echo','brief'].includes(task);
  if(!walk && !['options','choice','switch'].includes(task)) return null;
  const label=walk?'迈步':'双手示意';
  return <button type="button" className="gesture-demo" title="点按重播，仅平板演示"
    aria-label={'重播'+label+'模拟'} onClick={()=>replay(take+1)}>
    <svg key={take} viewBox="0 0 100 68" width="75" height="51" aria-hidden="true">
      <ellipse cx="50" cy="63" rx="35" ry="3" fill="#b6b4dc"/>
      <g className={walk?'demo-walk':'demo-open'} strokeLinecap="round">
        <g className="demo-body">
          {[0,1].map(i=><g key={i} transform={i?'translate(100 0) scale(-1 1)':''}>
            <g className="demo-leg" style={{animationDelay:i?'-.42s':'0s'}}>
              <path d="M44 45V58" stroke="#326b74" strokeWidth="8"/>
              <path d="M40 60H46" stroke="#123d49" strokeWidth="6"/>
            </g>
            <g className="demo-arm" style={{animationDelay:walk&&i?'-.42s':'0s'}}>
              <path d="M39 31L32 36L29 43" fill="none" stroke="#282091" strokeWidth="6"/>
              <circle cx="29" cy="44" r="4.6" fill="#e89c38"/>
            </g>
          </g>)}
          <rect x="38" y="25" width="24" height="22" rx="9" fill="white" stroke="#504b93" strokeWidth="2"/>
          <circle cx="50" cy="36" r="4" fill="#291fb4"/>
          <rect x="29" y="3" width="42" height="24" rx="11" fill="white" stroke="#504b93" strokeWidth="2"/>
          <rect x="33" y="7" width="34" height="16" rx="8" fill="#173e47"/>
          <path d="M40 16q3 -6 6 0 M54 16q3 -6 6 0" stroke="#8e87eb" strokeWidth="2.6" fill="none"/>
        </g>
      </g>
    </svg>
    <span>{label}<small>平板模拟</small></span>
  </button>
}
