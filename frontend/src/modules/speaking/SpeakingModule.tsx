import {GesturePreview} from './GesturePreview';
import { useState } from 'react';
import type { CourseModuleProps } from '../registry';
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Clock3,
  Footprints,
  Headphones,
  MapPin,
  MessageSquare,
  Mic,
  MicOff,
  Presentation,
  RotateCcw,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { Campus, ink } from './Campus';
import { Mirror, Reaction, Teacher } from './Tools';
import { evidenceLabel, say, point, routes, useWelcome, type Materials, type Session } from './session';
import { useObservation, type ObservationMode } from './observation';
import {answerEvent, useVoiceAnswer, useVoiceMode, voiceAvailable, voiceNotice, type VoiceMode} from './voice';
import './speaking.css';

const PROGRESS_STAGES = [
  { code: '01', label: '听懂需求' },
  { code: '02', label: '介绍路线' },
  { code: '03', label: '交流确认' },
  { code: '04', label: '学习反馈' },
] as const;

const workshopStages = ['接待新生','指图带路','比较与纠错','交换角色','临时改道'].map((label, i) => ({label,code:'0'+(i+1)}));

function currentStageIndex(s?: Session): number {
  if (!s) return 0;
  if (s.phase === 'done') return 3;
  if (s.phase === 'clarify' || s.phase === 'decide_retell') return 2;
  if (s.phase === 'explain' || (s.phase === 'role_open' && s.needsShown >= 2)) return 1;
  return 0;
}

const feedbackLabels: Record<string,string> = {
  success:'说对了', fixed:'改对了', guided:'借助提示完成', map:'再看看地图', number:'核对数字',
  partial:'还差一步', retry:'再试一次', hint:'给你提示', slow:'放慢语速', repeat:'再听一次',
  resume:'继续主课', extend:'情境加练', meaning:'答疑', listen:'我在听',
};

function TutorStatus({s}: {s: Session}) {
  if (s.preview) return <small className="tutor-status">本地试练 · 规则判断</small>;
  const agent = s.currentDirective.agent;
  const name = 'DeepSeek';
  const labels: Record<string,string> = {advance:'推进', probe:'追问', coach:'提示', answer:'答疑',
    extend:'加练', number:'数字复核', map:'地图复核'};
  return <small className="tutor-status" data-testid="tutor-status">
    {s.workshop?.offer ? '悟空 · 主动询问' : agent ? name+' · '+labels[agent.action] : s.engine === 'pending' ? name+' · 等待回答' : '课堂控制'}
  </small>;
}

function Reflection({review}: {review: NonNullable<Session['reflection']>}) {
  return <section className="speaking-reflection" aria-label="本轮复盘">
    {review.verificationZh && <p className="reflection-check" role="status">{review.verificationZh}</p>}
    {review.optimizations.length > 0 && <h3>这句话可以这样说</h3>}
    {review.optimizations.map((item, i) => <div className="reflection-pair" key={i}>
      <div><small>你的原话</small><span lang="en">{item.originalEn}</span></div>
      <div><small>参考表达</small><strong lang="en">{item.improvedEn}</strong></div>
      <p>{item.reasonZh}</p>
    </div>)}
    {review.highlights.length > 0 && <h3>你独立说清楚的地方</h3>}
    {review.highlights.map((item, i) => <div key={i} className="reflection-quote">
      <span lang="en">{item.quoteEn}</span>
      <p>{item.reasonZh}</p>
    </div>)}
    {!review.highlights.length && !review.optimizations.length &&
      <p>本轮有提示或修正记录。展开回应可以查看每一步的反馈。</p>}
  </section>;
}

function TurnFeedback({s}: {s:Session}) {
  const fb = s.currentDirective.feedback;
  if (!fb) return null;
  const retry = ['map','number','partial','retry'].includes(fb.kind);
  return <div key={s.currentDirective.directiveId} className={'turn-note' + (retry ? ' turn-check' : '')}
    data-testid="turn-feedback" data-kind={fb.kind} role="status">
    <b>{feedbackLabels[fb.kind]}</b><span>{fb.note}</span>
  </div>;
}

function DeepSeekConnection({w}: {w:ReturnType<typeof useWelcome>}) {
  const [key,setKey] = useState('');
  return <div className="tutor-connect">
    <button type="button" disabled={w.checking || w.busy} onClick={()=>w.connect()}>
      {w.checking?'验证中…':'验证已配置的密钥'}</button>
    <span role="status">{w.connection}</span>
    <details><summary>使用临时 API Key</summary>
      <input type="password" autoComplete="off" aria-label="DeepSeek API Key" placeholder="仅当前页面使用"
        value={key} onChange={e=>setKey(e.target.value)} />
      <button type="button" disabled={!key.trim() || w.checking || w.busy}
        onClick={()=>{void w.connect(key);setKey('')}}>验证并使用</button>
    </details>
  </div>
}

function MicrophoneChoice({mode}:{mode:VoiceMode}) {
  return <select className="mic-source" aria-label="收音设备" value={mode.source}
      disabled={mode.enabled} onChange={e=>mode.changeSource(e.target.value)}>
    <option value="robot">悟空麦克风</option>
    <option value="local">本机麦克风</option>
  </select>;
}

function VolunteerAnswer({w, mode, teaching=false}: {
  w:ReturnType<typeof useWelcome>; mode?:VoiceMode; teaching?:boolean;
}) {
  const [answer, setAnswer] = useState('');
  const lesson=w.s?.workshop;
  const example=lesson?.offer ? 'Yes, please.' : lesson?.assistance || (lesson?.demo ? lesson.example : undefined);
  const voice=useVoiceAnswer(w,mode,answer,setAnswer,teaching);
  const disabled = w.busy || w.playing || w.s?.floorOwner !== 'student';
  return (
    <div>
      {mode && <div className="voice-input" data-listening={voice.listening}>
        <MicrophoneChoice mode={mode}/>
        <button type="button" aria-pressed={mode.enabled} disabled={!voiceAvailable}
          onClick={()=>mode.toggle(!mode.enabled)}>
          {mode.enabled?<MicOff size={16}/>:<Mic size={16}/>}
          {mode.enabled?'关闭语音':'开启语音'}
        </button>
        <span role="status">{voice.hint}</span>
      </div>}
      {example && !disabled && !lesson?.offer && <div className="lesson-script" data-listening={voice.listening}>
        <span lang="en">{example}</span>
        <button type="button" disabled={!!answer.trim()} onClick={()=>{
          setAnswer(example);
          mode?.report('');
        }}>填入例句</button>
      </div>}
      <form className="volunteer-answer" onSubmit={(event) => {
        event.preventDefault();
        if (disabled || !answer.trim()) return;
        const submitted=answer;
        void w.send(answerEvent(submitted.trim(),!!w.s?.workshop?.offer))?.then(ok=>{
          if (ok) setAnswer(current=>current===submitted?'':current);
        });
      }}>
        <input aria-label="志愿者英文回答" lang="en" maxLength={2000}
          value={answer || voice.preview} onChange={(event) => {
            if (!event.target.value && voice.preview) mode?.toggle(false);
            mode?.report('');
            setAnswer(event.target.value);
          }}
          placeholder={voice.listening ? '语音转写会显示在这里，也可打字回答' : disabled ? '正在回应，可以先输入下一句…' : '输入你的英文回答，按回车发送'} />
        <button disabled={disabled || !answer.trim()}>{w.busy ? '发送中…' : '发送回答'}</button>
      </form>
    </div>
  );
}

function RouteBoard({
  map,
  s,
  audioMode,
  audioPlaying,
  audioError,
  onReplay,
  respond,
}: {
  map: Materials;
  s: Session;
  audioMode: 'local' | 'robot';
  audioPlaying: boolean;
  audioError: string;
  onReplay: () => void;
  respond: (text: string) => void;
}) {
  const focus = s.activePointing || s.candidate || s.currentDirective.mapFocus;
  const d = s.currentDirective;
  const failed = d.status === 'failed' || d.status === 'cancelled';

  return (
    <aside className="welcome-sidebar">
      <section className="welcome-companion">
        <div className="welcome-companion-head">
          <b>迎新服务台 · 路线信息</b>
          <small>
            {audioMode === 'robot'
              ? '悟空外放 · 文字回答'
              : audioPlaying
                ? '新生正在用英语发言…'
                : s.floorOwner === 'student'
                  ? '已轮到你用英语回应'
                  : '等待播报完成'}
          </small>
        </div>

        <Reaction s={s} />
        {audioMode === 'robot' && s.floorOwner === 'student' && d.status === 'completed' && (
          <div className="welcome-turn">
            <b>{d.intent === 'request_turn' ? '悟空想问一句' : s.retellIndex === 4 ? '刚才的路线复述对了吗？' : '轮到你了'}</b>
            <div>
              {d.intent === 'request_turn' && <>
                <button type="button" onClick={() => respond('Go ahead.')}>请讲</button>
                <button type="button" onClick={() => respond('')}>我还没说完</button>
              </>}
              <button type="button" onClick={() => respond('Could you say that again?')}>重听</button>
              <button type="button" onClick={() => respond('Could you speak more slowly?')}>慢一点</button>
              <button type="button" onClick={() => respond('Can you help me?')}>给点提示</button>
            </div>
          </div>
        )}

        <div className="welcome-destination">
          <span>{map.nodes.G}</span>
          <ArrowRight size={15} />
          <span>{map.nodes.D}</span>
        </div>

        <div className="welcome-tags">
          <span className="tag-warn">避开台阶</span>
          <span className="tag-pref">{s.scenario.label}</span>
        </div>

        {audioError && (
          <div className="welcome-audio-alert" role="alert">
            <p>{audioError}</p>
            <button type="button" onClick={onReplay}>
              重试播报
            </button>
          </div>
        )}

        {!audioError && failed && (
          <div className="welcome-audio-alert" role="alert">
            <p>上一句播报未完成（{d.status === 'failed' ? '播放失败' : '已中断'}）。</p>
            <button type="button" onClick={onReplay}>
              重新播报
            </button>
          </div>
        )}

        {audioMode === 'local' && !audioError && !failed && (
          <button
            type="button"
            className="welcome-replay-btn"
            disabled={audioPlaying}
            onClick={onReplay}
          >
            <Volume2 size={15} />
            {audioPlaying ? '正在播报…' : '重听新生上一句'}
          </button>
        )}
      </section>

      <section className="welcome-board">
        <h3>路线比较</h3>
        <div className="welcome-options">
          {routes.map((k) => {
            const r = map.routes[k];
            return (
              <div key={k} className={focus === k || s.chosenRoute === k ? 'in-focus' : ''}>
                <h4>
                  <i style={{ background: ink[k] }}>{k}</i>
                  {map.nodes[k]}
                </h4>
                <p>
                  {r.label} · {r.feature}
                  {r.stairs ? ' · 有台阶' : ' · 无台阶'}
                </p>
                <div className="welcome-metrics">
                  <span>
                    <Footprints size={14} />
                    {r.meters} m
                  </span>
                  <span>
                    <Clock3 size={14} />
                    {Math.floor(r.seconds / 60)}:{String(r.seconds % 60).padStart(2, '0')}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {s.hint && (
          <div className="welcome-hint" role="status">
            <b>比较用语</b>
            {s.hint}
          </div>
        )}

        {!s.hint && (s.candidate || s.chosenRoute) && (
          <div className="welcome-status" role="status">
            {s.confirmedRoute ? '已确认' : s.chosenRoute ? '新生选择，待确认' : '正在核实'} ·{' '}
            {map.nodes[(s.chosenRoute || s.candidate)!]}
          </div>
        )}
      </section>
    </aside>
  );
}

export default function SpeakingModule(_props: CourseModuleProps) {
  const w = useWelcome();
  const { map, s, busy, playing, start, reset, audioMode, setAudioMode, audioPlaying, audioError, replayAudio } = w;
  const [teaching, explain] = useState(false);
  const voice=useVoiceMode(w);
  const [restartVoice, setRestartVoice] = useState(false);
  const [restartGestures, setRestartGestures] = useState(false);
  const [restarting, setRestarting] = useState(false);
  const observation=useObservation(w, restarting || teaching || voice.talking);
  const canSpeak=w.longLesson && audioMode==='robot' && voiceAvailable;

  function startStanding(withVoice:boolean) {
    const input=withVoice?'将同时开启'+(voice.source==='robot'?'悟空':'本机')+'麦克风。':'';
    if (!window.confirm(input+'仅本轮开启头部和手臂动作，双臂庆祝已停用。请确认悟空已拔掉充电线、在平地站稳、周围无遮挡、无异响且有人看护。确认开启？')) return;
    voice.toggle(withVoice);
    void start(undefined, undefined, true, true);
  }

  if (w.restoring) return <main className="welcome workshop">
    <div className="welcome-desk"><section className="welcome-card" role="status">
      <h2>正在恢复课堂进度</h2>
      <p>正在核对悟空的播报记录，请稍候。恢复后关节动作保持关闭。</p>
      <button className="welcome-retry-inline" onClick={()=>{voice.toggle(false);reset()}}>退出情境</button>
    </section></div>
  </main>;

  const lesson = s?.workshop;
  const nextPlan = s?.reflection?.nextSessionPlan;
  const guided = s ? !!lesson : w.longLesson;
  const stageIdx = guided ? (lesson?.scene ?? 0) : currentStageIndex(s);
  const finished = Boolean(s?.phase === 'done' && s.confirmedRoute);
  const inEntry = !s || s.phase === 'align';
  const inListening = Boolean(s && !inEntry && s.needsShown < 2 && !finished);
  const inMap = Boolean(s && s.needsShown >= 2 && !finished && map);

  const restartMotion = restartGestures && !w.motionIssue && audioMode === 'robot';
  function restartLesson() {
    if (!s || busy || w.checking) return;
    setRestarting(false);
    explain(false);
    voice.toggle(restartVoice && guided && audioMode==="robot");
    w.select(s.scenarioId);
    w.setLongLesson(guided);
    w.setShowScript(!!lesson?.demo);
    if (s.practicePlan) {
      void w.practice(s.previousSessionId, restartMotion);
      return;
    }
    void start(s.scenarioId, undefined, true, restartMotion, guided, !!lesson?.demo);
  }

  return (
    <main className={'welcome' + (guided ? ' workshop' : '')}>
      {s && restarting && (
        <dialog className="lesson-restart" aria-labelledby="restart-title"
          ref={dialog=>{if (dialog && !dialog.open) dialog.showModal()}}
          onCancel={()=>setRestarting(false)}>
          <h2 id="restart-title">从第 1 轮重新开始？</h2>
          <p>保留「{s.scenario.label}」和播报模式。当前轮次和未发送的回答会清空。</p>
          {guided && audioMode==='robot' && voiceAvailable && <label>
            <input type="checkbox" checked={restartVoice} onChange={e=>setRestartVoice(e.target.checked)}/>
            开启{voice.source==='robot'?'悟空':'本机'}麦克风
          </label>}
          {audioMode==='robot' && !w.motionIssue && <label>
            <input type="checkbox" checked={restartGestures} onChange={e=>setRestartGestures(e.target.checked)}/>
            开启站姿互动
          </label>}
          {restartMotion && <p>将继续单臂和头部动作。请确认悟空已拔线、在平地站稳、两侧净空、无异响且有人看护。</p>}
          {busy && <p role="status">正在完成当前交互，完成后即可重开。</p>}
          <div>
            <button type="button" className="welcome-secondary" onClick={()=>setRestarting(false)}>取消</button>
            <button type="button" className="welcome-primary" disabled={busy || w.checking} onClick={restartLesson}>
              {busy || w.checking ? '准备中…' : restartMotion ? '确认站稳并重开' : '确认重开'}
            </button>
          </div>
        </dialog>
      )}
      <header className="welcome-topbar">
        <div className="welcome-brand">
          <MessageSquare size={20} />
          <strong>悟空伴学 · 情境口语</strong>
        </div>

        {playing && (
          <button type="button" className="welcome-stop" onClick={w.stop}>
            自动演示中 · 停止 <X size={15} />
          </button>
        )}

        <div className="welcome-header-actions">
          <div className="welcome-mode-switch" role="group" aria-label="播报模式切换">
            <button
              type="button"
              aria-pressed={audioMode === 'local'}
              disabled={audioMode === 'robot' && busy}
              onClick={() => setAudioMode('local')}
            >
              <Volume2 size={15} />
              本地试课 · 电脑播音
            </button>
            <button
              type="button"
              aria-pressed={audioMode === 'robot'}
              disabled={s?.preview || busy}
              onClick={() => setAudioMode('robot')}
            >
              <VolumeX size={15} />
              真机模式 · 悟空播音
            </button>
          </div>

          {s && !inEntry && <button type="button" className="restart-button" onClick={()=>{setRestartVoice(voice.enabled);setRestartGestures(w.motion);setRestarting(true)}}>
            <RotateCcw size={15}/>重新开始
          </button>}
          {s && w.motion && !w.motionIssue && !finished && (
            <button type="button" onClick={w.pauseMotion}>暂停后续动作</button>
          )}
          {s && (
            <button type="button" disabled={audioMode === 'robot' && busy} onClick={()=>{voice.toggle(false);reset()}}>
              退出情境
            </button>
          )}
          <button type="button" aria-expanded={teaching} onClick={() => explain(!teaching)}>
            <Presentation size={16} />
            教师讲解
          </button>
        </div>
      </header>

      <div className="welcome-desk">
        <div className="welcome-heading">
          <div>
            <small className="welcome-kicker">LISTENING &amp; SPEAKING　/　CAMPUS ORIENTATION</small>
            <h1>Giving Directions on Campus</h1>
            <p className="welcome-subtitle">{s?.practicePlan
              ? (s.preview ? '本地试练' : '专项练习') + ' · ' + s.scenario.label
              : guided ? '你与悟空 · 一对一口语课' : '校园问路与指引'}</p>
          </div>

          <ol className="welcome-stages" aria-label="当前教学进度">
            {s?.practicePlan ? <li className="active" aria-current="step">
              {finished ? '本轮复盘' : s.practicePlan.title} · {lesson?.answers.length} / 4
            </li> : (guided ? workshopStages : PROGRESS_STAGES).map((st, idx) => (
              <li
                key={st.code}
                className={idx === stageIdx ? 'active' : idx < stageIdx ? 'passed' : ''}
                aria-current={idx === stageIdx ? 'step' : undefined}
              >
                <span>{st.code}</span>
                {st.label}
              </li>
            ))}
          </ol>
        </div>

        {w.motionIssue && <div className="welcome-error" role="alert">{w.motionIssue} · 保留播音和表情</div>}
        {w.error && (
          <div className="welcome-error" role="alert">
            <span>{w.error}</span>
            {s?.workshop?.agent && w.error.includes('DeepSeek') && <DeepSeekConnection w={w}/>}
            <button type="button" onClick={w.refresh}>
              刷新状态
            </button>
          </div>
        )}

        {/* Stage 1A: Merged University Textbook Entry Workbench (no double startup screens) */}
        {inEntry && (
          <div className="welcome-columns">
            <article className="welcome-card" data-testid="speaking-entry-card">
              <div className="lesson-choice" role="group" aria-label="课程长度">
                <button aria-pressed={guided} onClick={() => w.setLongLesson(true)}>完整课 · 约 10 分钟</button>
                <button aria-pressed={!guided} onClick={() => w.setLongLesson(false)}>快速练习</button>
              </div>
              {guided ? <>
                <h2>Can you help me find my way?</h2>
                <p className="welcome-lead">校门口，一位拖着行李的新生向你问路。先听听她的需求，再看地图帮她选条合适的路。</p>
                <div className="lesson-plan">
                  <b>与悟空一对一 · 每段约 2 分钟</b>
                  <p>接待问需 → 指图带路 → 比较与纠错 → 交换角色 → 临时改道</p>
                  <p>{audioMode==='robot' ? (voiceAvailable ? '听完直接说英语，停顿后自动发送。选「语音＋动作」可同步体验真机手势。' : '请用 Chrome 开启语音，或在地图下打字回答。') : '在地图下输入英文回答。可随时重听、放慢或看例句。'}</p>
                  {canSpeak && <p><MicrophoneChoice mode={voice}/> {voiceNotice}</p>}
                  <p>停顿时悟空会询问是否需要提示。默认不取景，可关闭提醒。</p>
                  <label className="lesson-script-choice">
                    <input type="checkbox" checked={w.showScript} onChange={e=>w.setShowScript(e.target.checked)}/>
                    演示提词 · 显示学生参考句，按辅助练习记录
                  </label>
                  <DeepSeekConnection w={w}/>
                </div>
              </> : <>
              <small className="welcome-card-step">TASK 1　/　LISTEN AND RESPOND</small>
              <h2>Listen to the new student and identify their needs.</h2>
              <p className="welcome-lead">
                一名新生刚来到校园正门，需要你用英语了解她的需求，并结合校园平面图给出合适的步行建议。
              </p>

              <div className="welcome-guide-box">
                <b>请在听的过程中关注以下信息：</b>
                <ol>
                  <li>
                    <span lang="en">Where is the student going?</span>
                    <small>对方想去哪栋建筑？</small>
                  </li>
                  <li>
                    <span lang="en">What should they avoid?</span>
                    <small>需要避开什么通行条件？</small>
                  </li>
                  <li>
                    <span lang="en">What is their preference?</span>
                    <small>更看重少走路还是省时间？</small>
                  </li>
                </ol>
              </div>

              </>}
              <div className="welcome-card-actions">
                {canSpeak && <button type="button" className="welcome-primary" disabled={busy || w.checking}
                  onClick={()=>{voice.toggle(true);void start()}}><Mic size={18}/>语音开课</button>}
                {canSpeak && <button type="button" className="welcome-stand" disabled={busy || w.checking}
                  onClick={()=>startStanding(true)}>语音＋动作</button>}
                <button
                  type="button"
                  className={canSpeak?'welcome-secondary':'welcome-primary'}
                  disabled={busy || w.checking}
                  onClick={() => {voice.toggle(false);void start()}}
                >
                  {busy || w.checking ? '正在准备…' : '开始练习'}
                  <ArrowRight size={18} />
                </button>
                {audioMode === 'robot' && (
                  <button type="button" className="welcome-stand" disabled={busy || w.checking}
                    onClick={()=>startStanding(false)}>站姿互动</button>
                )}
                {audioMode === 'local' && <button type="button" className="welcome-secondary"
                  disabled={busy || w.checking} onClick={() => {voice.toggle(false);void w.practice()}}>
                  体验复盘 · 4 次回应免密钥
                </button>}
                <span className="welcome-mode-note">
                  {audioMode === 'local'
                    ? '本地试课模式：点击后将由电脑直接播报新生英文发言；右侧抽屉可模拟学生转写。'
                    : '悟空外放 · Ava 在线合成。微软仅接收悟空的英文台词，可能包含对话内容。默认关节静止。'}
                </span>
              </div>
            </article>

            <aside className="welcome-sidebar">
              <section className="welcome-companion">
                <small className="welcome-side-kicker">YOUR ROLE</small>
                <b>迎新志愿者 · Welcome Desk Volunteer</b>
                <p className="welcome-location">
                  <MapPin size={16} />
                  当前位置：Main Gate
                </p>
                <p className="welcome-side-desc">
                  听清需求后，邀请新生一起看图，比较可行路线，回应提问，并核实对方最终准备怎么走。
                </p>
              </section>

              <section className="welcome-goals">
                <small className="welcome-side-kicker">LEARNING GOALS</small>
                <h3>本节学习目标</h3>
                <ul>
                  <li>提取问路需求中的关键信息</li>
                  <li>结合校园地图清晰描述路线</li>
                  <li>用英语比较步行时间与距离</li>
                  <li>核对听者回述并在必要时纠正</li>
                </ul>
              </section>
            </aside>
          </div>
        )}

        {/* Stage 1B: Active Listening Stage (before destination/needs are fully heard — no spoilers) */}
        {inListening && s && (
          <div className="welcome-columns">
            <article className="welcome-card" data-testid="speaking-listening-card">
              <small className="welcome-card-step">TASK 1　/　ACTIVE LISTENING</small>
              <h2>Listen carefully to the new student.</h2>
              <p className="welcome-lead">
                正在迎新服务台（Main Gate）接待新生。请专注听英文发言，听完需求后校园平面导览图将自动展开。
              </p>

              <Reaction s={s} />
              <div className="welcome-listening-status" role="status">
                <Headphones size={20} />
                <div>
                  <b>
                    {audioError
                      ? '英语播报遇到问题'
                      : audioMode === 'robot'
                        ? '真机模式：等待悟空播报并回报完成'
                        : audioPlaying
                          ? '正在播放新生英文发言…'
                          : s.currentDirective.status === 'failed' ||
                              s.currentDirective.status === 'cancelled'
                            ? '播报中断，请重试'
                            : '正在准备下一句英文发言…'}
                  </b>
                  <p>
                    {audioError ||
                      (s.needsShown === 0
                        ? '第 1 句 / 共 2 句：听取对方打招呼与目的地'
                        : '第 2 句 / 共 2 句：听取通行限制与个人偏好')}
                  </p>
                </div>
                {(audioError ||
                  s.currentDirective.status === 'failed' ||
                  s.currentDirective.status === 'cancelled' ||
                  (audioMode === 'local' &&
                    !audioPlaying &&
                    ['sent', 'running'].includes(s.currentDirective.status))) && (
                  <button type="button" className="welcome-retry-inline" onClick={replayAudio}>
                    重新播报
                  </button>
                )}
              </div>

              <div className="welcome-guide-box">
                <b>听前聚焦清单：</b>
                <ol>
                  <li className={s.needsShown >= 1 ? 'heard' : ''}>
                    <span lang="en">Where is the student going?</span>
                    <small>{s.needsShown >= 1 ? '已听取第 1 句' : '待听取'}</small>
                  </li>
                  <li>
                    <span lang="en">What should they avoid?</span>
                    <small>听取第 2 句</small>
                  </li>
                  <li>
                    <span lang="en">What is their preference?</span>
                    <small>听取第 2 句</small>
                  </li>
                </ol>
              </div>
            </article>

            <aside className="welcome-sidebar">
              <section className="welcome-companion">
                <small className="welcome-side-kicker">YOUR ROLE</small>
                <b>迎新志愿者 · Main Gate</b>
                <p className="welcome-side-desc">
                  听清需求后再看图说明。若没听清，后续可直接用英语提出重听、放慢语速或词义解释请求。
                </p>
              </section>
              <section className="welcome-goals">
                <small className="welcome-side-kicker">USEFUL EXPRESSIONS</small>
                <h3>听力求助表达</h3>
                <ul className="welcome-phrases">
                  <li>Could you say that again?</li>
                  <li>Could you speak more slowly?</li>
                  <li>Where did you say you wanted to go?</li>
                  <li>What do you mean by step-free?</li>
                </ul>
              </section>
            </aside>
          </div>
        )}

        {/* Stage 2 & 3: Architectural Campus Map + Route Comparison & Dialogue Interaction */}
        {inMap && s && map && lesson && (
          <section className="welcome-columns welcome-columns-map" data-testid="workshop-stage">
            <article className="welcome-card welcome-map-card">
              <div className="lesson-step">
                <b>{lesson.title} · {lesson.bonus ? '情境加练' : (lesson.index % 4 + 1)+' / 4'}</b>
                <span>{lesson.scene === 3 ? '你是新生' : '你是志愿者'} · 已完成 {lesson.answers.length} / {lesson.total}</span>
              </div>
              <progress value={lesson.answers.length} max={lesson.total}/>
              {s.practicePlan && s.practicePlan.focusKey === lesson.key && <div className="practice-check">
                <b>{s.previousSessionId ? '本轮复练' : '本轮重点'}</b> {s.practicePlan.reasonZh}
              </div>}
              <TurnFeedback s={s}/>
              <div className="lesson-instruction">
                <p className="lesson-goal">{lesson.goal}</p>
                {!lesson.bonus && !lesson.offer && <GesturePreview key={lesson.key} task={lesson.key}/>}
              </div>
              <Campus map={map} s={s} onPoint={k => {
                if (!busy && s.floorOwner === 'student') w.send(point(k));
              }}/>
              {lesson.pointRequired && <small className="lesson-point">{s.activePointing ? map.nodes[s.activePointing] + ' · ' + (lesson.mapNote?.note ?? '已选中') : '请先在地图上点选一条路线'}</small>}
              <VolunteerAnswer key={s.sessionId + (lesson.bonus || lesson.key)} w={w} teaching={teaching || restarting} mode={audioMode==='robot' && lesson.agent ? voice : undefined}/>
            </article>
            <aside className="welcome-sidebar">
              <section className="welcome-companion">
                <small className="welcome-side-kicker">悟空 · {lesson.scene === 3 ? '校园向导' : '新生'}</small>
                <TutorStatus s={s}/>
                <Reaction s={s}/>
                <p className="lesson-speech" lang="en">{s.currentDirective.utteranceEn || lesson.line}</p>
                {w.unplayed ? <button className="welcome-retry-inline" disabled={busy}
                  onClick={w.continueSpeech}>继续播报本句</button> :
                (audioError || s.currentDirective.status === 'failed') ?
                  <div role="alert">
                    <p>{audioError || '尚未确认播报完成。'}</p>
                    <button className="welcome-retry-inline" disabled={busy} onClick={replayAudio}>重新播报</button>
                  </div> :
                  lesson.offer ? <div className="welcome-turn" role="status" data-testid="help-offer">
                    <p className="offer-english" lang="en">{s.currentDirective.utteranceEn}</p>
                    <b>{lesson.offer.note}</b>
                    <div>
                      <button disabled={busy || s.floorOwner!=='student'} onClick={()=>w.send({type:'accept_help'})}>给我提示</button>
                      <button disabled={busy || s.floorOwner!=='student'} onClick={()=>w.send({type:'dismiss_help'})}>让我再想想</button>
                    </div>
                  </div> :
                  <div className="welcome-turn">
                    <b aria-live="polite">{busy && s.floorOwner === 'student' ? '悟空正在看你的回答…' :
                      busy || s.floorOwner === 'robot' ? '悟空回应中…' : '轮到你了'}</b>
                    <div>{[['重听','Could you say that again?'],['慢一点','Could you speak more slowly?'],['给点提示','Can you help me?']].map(([label,line])=>
                      <button key={label} disabled={busy || s.floorOwner !== 'student'} onClick={()=>w.send(say(line))}>{label}</button>)}</div>
                  </div>}
                {(lesson.agent || s.preview) && <div className="lesson-observe">
                  <label>主动观察
                    <select disabled={busy} value={observation.mode} onChange={e=>{
                      const value=e.target.value as ObservationMode;
                      if (value==='camera' && !window.confirm('停顿时，悟空摄像头会短暂取景，最长 8 秒。仅在本机识别举手，不保存画面，不发送给模型。继续输入或切换页面就会停止。本次课堂开启举手观察？')) return;
                      observation.changeMode(value);
                    }}>
                      <option value="activity">{s.preview ? '接收举手事件 · 不取景' : '操作提醒 · 不取景'}</option>
                      {lesson.agent && <option value="camera">停顿时观察举手</option>}
                      <option value="off">本课静默</option>
                    </select>
                  </label>
                  {observation.notice && <span role="status">{observation.notice}</span>}
                </div>}
                {lesson.bonus && <button className="tutor-resume" disabled={busy || s.floorOwner !== 'student'}
                  onClick={()=>w.send(say('Back to the main lesson.'))}>跳过加练，回到主课</button>}
              </section>
              {!teaching && !busy && !lesson.quiet && !lesson.offer && !s.speaking &&
                s.floorOwner === 'student' && s.currentDirective.status === 'completed' &&
                (lesson.focus?.card || lesson.focus?.feedback || !!lesson.focus?.pendingVerification?.length) && (
                <section className="lesson-focus" data-testid="focus-practice" aria-live="polite">
                  {lesson.focus.feedback && <small>{lesson.focus.feedback}</small>}
                  {!lesson.focus.feedback && !!lesson.focus.pendingVerification?.length &&
                    <small>试着在主课中独立运用 · {lesson.focus.pendingVerification.join("、")}</small>}
                  {lesson.focus.card && <>
                    <b>重点复练 · {lesson.focus.card.label}</b>
                    <p lang="en">{lesson.focus.card.prompt}</p>
                    <div>{lesson.focus.card.choices.map(text =>
                      <button key={text} lang="en" onClick={()=>w.send({type:'focus_answer',text})}>{text}</button>
                    )}</div>
                    <footer>连续答对 {lesson.focus.card.streak} / 2
                      <button onClick={()=>w.send({type:'focus_answer',text:'skip'})}>这节课先跳过</button>
                    </footer>
                  </>}
                </section>
              )}
              {lesson.assistance ?
               <section className="welcome-goals" role="status"><strong>试着换成自己的说法</strong>
                 {lesson.assistance && <p lang="en">{lesson.assistance}</p>}</section> :
               <section className="welcome-goals lesson-routes">
                 <b>路线速查</b>
                 {routes.map(k => <p key={k}><span>{map.nodes[k]}</span>
                   {k === lesson.closed ? '封路' : map.routes[k].stairs ? '有台阶' : '无台阶'} · {map.routes[k].meters} m · {Math.floor(map.routes[k].seconds/60)}:{String(map.routes[k].seconds%60).padStart(2,'0')}</p>)}
               </section>}
            </aside>
          </section>
        )}
        {inMap && !lesson && s && map && (
          <section className="welcome-activity" data-testid="speaking-map-stage">
            <div className="welcome-columns welcome-columns-map">
              <article className="welcome-card welcome-map-card">
                <div className="welcome-card-bar">
                  <div>
                    <small className="welcome-card-step">
                      {stageIdx === 2
                        ? 'TASK 3　/　CLARIFY AND CONFIRM'
                        : 'TASK 2　/　EXPLAIN AND COMPARE ROUTES'}
                    </small>
                    <h2>Campus Walking Guide · 校园平面导览图</h2>
                  </div>
                  <span className="welcome-floor-pill">
                    {s.floorOwner === 'robot' ? '新生发言中' : '请你用英语说明 / 回应'}
                  </span>
                </div>

                <Campus
                  map={map}
                  s={s}
                  onPoint={(k) => {
                    if (!busy && !playing && s.floorOwner === 'student') w.send(point(k));
                  }}
                />
                {audioMode === 'robot' && <VolunteerAnswer w={w} />}
              </article>

              <RouteBoard
                map={map}
                s={s}
                audioMode={audioMode}
                audioPlaying={audioPlaying}
                audioError={audioError}
                onReplay={replayAudio}
                respond={(text) => {
                  if (!busy && !playing) w.send(text ? say(text) : { type: 'speech_start' });
                }}
              />
            </div>
          </section>
        )}

        {/* Stage 4: Learning Feedback & Route Confirmed */}
        {finished && s && map && s.confirmedRoute && (
          <div className="welcome-columns welcome-columns-map" data-testid="speaking-feedback-stage">
            <article className="welcome-card">
              <div className="welcome-done-head">
                <span className="welcome-done-icon">
                  <Check size={22} />
                </span>
                <div>
                  <small className="welcome-card-step">{s.reflection ? 'SESSION REVIEW' : 'TASK 4　/　LEARNING FEEDBACK'}</small>
                  <h2>{s.reflection ? '本轮复盘' : 'Route Confirmed · 路线已确认'}</h2>
                </div>
              </div>

              {s.reflection ? <Reflection review={s.reflection}/> : <Reaction s={s} />}
              {lesson && !s.practicePlan && <TurnFeedback s={s}/>}
              {lesson && (
                <details className="lesson-review">
                  <summary>查看我的 {lesson.answers.length} 次回应 · {lesson.repairs} 次再尝试</summary>
                  {lesson.answers.length > 0 ? (
                    lesson.answers.map((a, i) => (
                      <p key={i}>
                        <small>{i + 1}. {a.goal} {a.revised && ' · 改对'} {a.assisted && '· 借助提示'}</small>
                        <br />
                        {a.text}
                        <small className="review-note">{a.note}</small>
                      </p>
                    ))
                  ) : (
                    <p>暂无回应记录，完成一次练习后会显示在这里。</p>
                  )}
                </details>
              )}
              {lesson && Array.isArray(lesson.practice) && (lesson.practice.length > 0 || Boolean(s.practicePlan)) && (
                <details className="lesson-review">
                  <summary>加练记录</summary>
                  {lesson.practice.length > 0 ? (
                    lesson.practice.map((a) => (
                      <p key={a.task}>
                        {a.text} <small>{a.note}</small>
                      </p>
                    ))
                  ) : (
                    <p>暂无加练记录，完成一次练习后会显示在这里。</p>
                  )}
                </details>
              )}
              <p className="welcome-result">
                {map.routes[s.confirmedRoute].path.map((k) => (
                  <span key={k}>{map.nodes[k]}</span>
                ))}
              </p>

              <Campus s={s} map={map} onPoint={() => {}} />
            </article>

            <aside className="welcome-sidebar">
              <section className="welcome-companion">
                <small className="welcome-side-kicker">{nextPlan ? 'NEXT PRACTICE' : 'ROUND SUMMARY'}</small>
                {nextPlan ? <>
                  <b>下一轮 · {nextPlan.title}</b>
                  <p className="welcome-side-desc">{nextPlan.reasonZh}</p>
                  <div className="practice-target">
                    <small>情境 {nextPlan.scenarioId} · {map.scenarios[nextPlan.scenarioId].label}</small>
                    <strong>{nextPlan.checkZh}</strong>
                    <small>{nextPlan.supportZh}</small>
                  </div>
                </> : <>
                <b>本轮完成 · {lesson ? lesson.answers.length : s.rounds} 次回应</b>
                <p className="welcome-side-desc">
                  情境 {s.scenarioId}（{s.scenario.label}）· 最终确认路线：{map.nodes[s.confirmedRoute]}。
                </p>
                </>}
                <div className="welcome-done-actions">
                  {nextPlan && <button type="button" className="welcome-primary" disabled={busy || w.checking}
                    onClick={() => {voice.toggle(false);void w.practice(s.sessionId)}}>
                    {busy || w.checking ? '正在准备…' : '开始专项练习 · 4 次回应'} <ArrowRight size={16}/>
                  </button>}
                  {!s.preview && <button
                    type="button"
                    className={nextPlan ? 'welcome-secondary' : 'welcome-primary'}
                    disabled={busy || w.checking}
                    onClick={() => {
                      w.select('');
                      void start('', undefined, true, false, guided);
                    }}
                  >
                    <RotateCcw size={16} />
                    {busy || w.checking ? '正在准备…' : '再来一轮'}
                  </button>}
                  <button type="button" className="welcome-secondary" onClick={()=>{voice.toggle(false);reset()}}>
                    返回入口
                  </button>
                </div>
              </section>

              <section className="welcome-goals">
                <small className="welcome-side-kicker">LEARNING EVIDENCE</small>
                <h3>学习表现反馈</h3>
                <ul className="welcome-evidence-list">
                  {Object.entries(s.learningEvidence).map(([key, ev]) => (
                    <li key={key}>
                      <CheckCircle2 size={15} />
                      <span>{map.evidence[key]}</span>
                      <em data-perf={ev.performance}>
                        {evidenceLabel(ev)}
                      </em>
                    </li>
                  ))}
                </ul>
                {!nextPlan && <p className="welcome-next-tip">
                  <strong>下次练习建议：</strong>
                  {s.nextPractice}
                </p>}
              </section>
            </aside>
          </div>
        )}
      </div>

      <Mirror w={w} />
      {teaching && <Teacher w={w} close={() => explain(false)} />}
    </main>
  );
}
