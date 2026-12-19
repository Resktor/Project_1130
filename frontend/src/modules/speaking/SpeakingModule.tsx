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
  Presentation,
  RotateCcw,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { Campus, ink } from './Campus';
import { Mirror, Teacher } from './Tools';
import { point, routes, useWelcome, type Materials, type Session } from './session';
import './speaking.css';

const PROGRESS_STAGES = [
  { code: '01', label: '听懂需求' },
  { code: '02', label: '介绍路线' },
  { code: '03', label: '交流确认' },
  { code: '04', label: '学习反馈' },
] as const;

function currentStageIndex(s?: Session): number {
  if (!s) return 0;
  if (s.phase === 'done') return 3;
  if (s.phase === 'clarify' || s.phase === 'decide_retell') return 2;
  if (s.phase === 'explain' || (s.phase === 'role_open' && s.needsShown >= 2)) return 1;
  return 0;
}

function RouteBoard({
  map,
  s,
  audioMode,
  audioPlaying,
  audioError,
  onReplay,
}: {
  map: Materials;
  s: Session;
  audioMode: 'local' | 'robot';
  audioPlaying: boolean;
  audioError: string;
  onReplay: () => void;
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
              ? '真机模式 · 悟空播音'
              : audioPlaying
                ? '新生正在用英语发言…'
                : s.floorOwner === 'student'
                  ? '已轮到你用英语回应'
                  : '等待播报完成'}
          </small>
        </div>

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

  const stageIdx = currentStageIndex(s);
  const finished = Boolean(s?.phase === 'done' && s.confirmedRoute);
  const inEntry = !s || s.phase === 'align';
  const inListening = Boolean(s && !inEntry && s.needsShown < 2 && !finished);
  const inMap = Boolean(s && s.needsShown >= 2 && !finished && map);

  return (
    <main className="welcome">
      <header className="welcome-topbar">
        <div className="welcome-brand">
          <MessageSquare size={20} />
          <strong>悟空伴学 · 情境口语</strong>
        </div>

        <div className="welcome-header-actions">
          <div className="welcome-mode-switch" role="group" aria-label="播报模式切换">
            <button
              type="button"
              aria-pressed={audioMode === 'local'}
              onClick={() => setAudioMode('local')}
            >
              <Volume2 size={15} />
              本地试课 · 电脑播音
            </button>
            <button
              type="button"
              aria-pressed={audioMode === 'robot'}
              onClick={() => setAudioMode('robot')}
            >
              <VolumeX size={15} />
              真机模式 · 悟空播音
            </button>
          </div>

          {s && (
            <button type="button" onClick={reset}>
              <RotateCcw size={15} />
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
            <p className="welcome-subtitle">校园问路与指引</p>
          </div>

          <ol className="welcome-stages" aria-label="当前教学进度">
            {PROGRESS_STAGES.map((st, idx) => (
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

        {w.error && (
          <div className="welcome-error" role="alert">
            <span>{w.error}</span>
            <button type="button" onClick={w.refresh}>
              刷新状态
            </button>
          </div>
        )}

        {/* Stage 1A: Merged University Textbook Entry Workbench (no double startup screens) */}
        {inEntry && (
          <div className="welcome-columns">
            <article className="welcome-card" data-testid="speaking-entry-card">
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

              <div className="welcome-card-actions">
                <button
                  type="button"
                  className="welcome-primary"
                  disabled={busy}
                  onClick={() => start()}
                >
                  开始练习
                  <ArrowRight size={18} />
                </button>
                <span className="welcome-mode-note">
                  {audioMode === 'local'
                    ? '本地试课模式：点击后将由电脑直接播报新生英文发言；右侧抽屉可模拟学生转写。'
                    : '正式真机模式：电脑保持静音，由悟空机器人负责语音播报与收音。'}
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
        {inMap && s && map && (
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
              </article>

              <RouteBoard
                map={map}
                s={s}
                audioMode={audioMode}
                audioPlaying={audioPlaying}
                audioError={audioError}
                onReplay={replayAudio}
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
                  <small className="welcome-card-step">TASK 4　/　LEARNING FEEDBACK</small>
                  <h2>Route Confirmed · 路线已确认</h2>
                </div>
              </div>

              <p className="welcome-result">
                {map.routes[s.confirmedRoute].path.map((k) => (
                  <span key={k}>{map.nodes[k]}</span>
                ))}
              </p>

              <Campus s={s} map={map} onPoint={() => {}} />
            </article>

            <aside className="welcome-sidebar">
              <section className="welcome-companion">
                <small className="welcome-side-kicker">ROUND SUMMARY</small>
                <b>本轮完成 · {s.rounds} 轮对话</b>
                <p className="welcome-side-desc">
                  情境 {s.scenarioId}（{s.scenario.label}）· 最终确认路线：{map.nodes[s.confirmedRoute]}。
                </p>
                <div className="welcome-done-actions">
                  <button
                    type="button"
                    className="welcome-primary"
                    disabled={busy}
                    onClick={() => {
                      w.select('');
                      start('');
                    }}
                  >
                    <RotateCcw size={16} />
                    再来一轮
                  </button>
                  <button type="button" className="welcome-secondary" onClick={reset}>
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
                        {{ independent: '独立完成', assisted: '支架辅助', unsampled: '本轮未触发' }[
                          ev.performance
                        ]}
                      </em>
                    </li>
                  ))}
                </ul>
                <p className="welcome-next-tip">
                  <strong>下次练习建议：</strong>
                  {s.nextPractice}
                </p>
              </section>
            </aside>
          </div>
        )}
      </div>

      {playing && (
        <button type="button" className="welcome-stop" onClick={w.stop}>
          自动演示中 · 停止 <X size={15} />
        </button>
      )}
      <Mirror w={w} />
      {teaching && <Teacher w={w} close={() => explain(false)} />}
    </main>
  );
}
