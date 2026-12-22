import { useState } from 'react';
import { WukongDigitalMirrorSvg } from '../../components/WukongCard';
import { X } from 'lucide-react';
import { VirtualWukongProxy } from '../../agent/robotProxy';
import { WukongMirrorDrawer } from '../../components/WukongMirrorDrawer';
import {
  advance,
  full,
  point,
  receipt,
  refer,
  routes,
  say,
  type RecordSummary,
  type Session,
  type Welcome,
} from './session';

const phases: Record<string, string> = {
  align: '任务对齐',
  role_open: '建立共同参照',
  explain: '连续说明',
  clarify: '澄清与支持',
  decide_retell: '决定与回述',
  done: '完成记录',
};
const intents: Record<string, string> = {
  workshop_offer:'主动询问', workshop_prompt:'课堂对话', workshop_repair:'回应提示', workshop_finish:'完成练习',
  standby_ack: '准备接待',
  greet_and_state_need: '问候并说明需求',
  accept_shared_map: '接受看图邀请',
  listen_and_react: '倾听与回应',
  request_turn: '举手申请话轮',
  ask_clarification: '核实信息',
  yield_with_scaffold: '指示词块，交还话轮',
  decide_and_retell: '选择与逐段回述',
  confirm_and_thank: '确认并道谢',
  repeat_utterance: '重听 / 降速复述',
  explain_meaning: '词义解释 / 换种说法',
};
const waits: Record<string, string> = {
  ready: '学生准备',
  student_continues: '学生继续',
  student_yields_turn: '学生让轮',
  playback_completed: '播放完成',
  confirm_or_correct: '确认或纠正',
  restart: '下一轮',
};
const engines: Record<string, string> = {
  pending: '尚未收到转写',
  rules: '本地规则',
  rules_fallback: '模型不可用，已降级为规则',
  model: '大模型理解',
};
const status = {
  generated: '已生成',
  sent: '已发送',
  running: '执行中',
  completed: '已完成',
  failed: '失败',
  cancelled: '已中断',
};
const labels: Record<string, string> = {
  plaza: '经中央广场',
  meters: '距离（米）',
  seconds: '用时（秒）',
  side: '方向',
  stairs: '有台阶',
  faster: '更快',
  farther: '更远',
  timeGap: '相差秒数',
  distanceGap: '相差米数',
};
const waitFor = (d: Session['currentDirective']) =>
  ['failed', 'cancelled'].includes(d.status) ? '重试' : d.expectedNext.map((k) => waits[k]).join(' / ');

const gestures = {arm_hello:'抬手问候', left_invite:'左臂示意', both_cheer:'双臂庆祝', shake:'摇头', nod:'点头', tilt:'侧头倾听', arm_invite:'抬手邀请', arm_praise:'抬手鼓励', rest:'静候'};
const faces: Record<string, string> = {
  cool:'自信', energized:'振奋', smile:'微笑', expectant:'期待', grin:'开心', heart:'感谢', clever:'鼓励', curious:'好奇',
  listening_blink:'倾听', proofread:'核对', reader_glasses:'专注', determined:'坚定', reflect:'回想',
  thinking:'思考', blink:'眨眼', surprise:'惊讶',
};

export function Reaction({s}: {s: Session}) {
  const robot = preview(s);
  const d = s.currentDirective;
  const mode = d.device?.motion === 'completed' ? (d.device.shoulderDegrees || d.device.shoulders ? '手臂已回位' : '动作已应答') : d.device?.motion === 'paused' ? '动作暂停' : '镜像';
  return (
    <div className="welcome-reaction" data-testid="speaking-reaction" key={d.directiveId}>
      <div className={'wukong-act-' + robot.action + ' lesson-' + d.gesture}>
        <WukongDigitalMirrorSvg face={d.expression} gesture={d.gesture} expression={robot.expression} capabilities={robot.capabilities} />
      </div>
      <div><b>{robot.capabilities.eye.labelZh} · {gestures[d.gesture]}</b>
        <small>{mode}{d.device?.face === 'completed' ? ' · 表情已完成' : d.device?.face === 'unconfirmed' ? ' · 表情未确认' : ''}</small></div>
    </div>
  );
}

function preview(s?: Session) {
  const robot = new VirtualWukongProxy().getState();
  if (!s) return robot;
  const d = s.currentDirective;
  const pad = d.attentionTarget === 'pad',
    hand = d.intent === 'request_turn',
    busy = d.status === 'running';
  const happy = ['smile', 'grin', 'heart', 'clever', 'energized'].includes(d.expression);
  const head = ['nod','tilt','shake'].includes(d.gesture);
  const arm = ['arm_hello','arm_invite','arm_praise','left_invite','both_cheer'].includes(d.gesture);
  robot.actionLabel = intents[d.intent] || d.intent;
  robot.expression = happy ? 'happy' : d.expression === 'curious' ? 'curious' : 'thinking';
  robot.action = d.gesture === 'nod' ? 'nod' : d.gesture === 'tilt' ? 'tilt_head'
    : ['arm_praise','both_cheer'].includes(d.gesture) ? 'cheer' : arm ? 'raise_hand' : 'idle';
  const caps = robot.capabilities;
  caps.head = {
    state: pad ? 'look_at_pad' : 'look_at_student',
    labelZh: head ? gestures[d.gesture] : pad ? '看向地图' : '面向学生',
    active: head,
  };
  caps.arm = {
    state: arm ? 'invite_speak' : 'rest',
    labelZh: hand ? '举手申请' : arm ? gestures[d.gesture] : '自然垂放',
    active: arm,
  };
  const eyes = d.expression === 'listening_blink' ? 'listen'
    : ['reader_glasses','proofread','determined'].includes(d.expression) ? 'focus' : robot.expression;
  caps.eye = {state: eyes, labelZh: faces[d.expression] || '倾听', active: true};
  const rateTag = d.speechRate && d.speechRate < 0.95 ? `（${d.speechRate}x 慢速）` : '';
  caps.speaker = {
    state: s.floorOwner === 'robot' && busy ? 'speaking' : 'idle',
    labelZh: d.utteranceEn ? `${status[d.status]}${rateTag}` : '静默',
    active: busy && !!d.utteranceEn,
  };
  return robot;
}

function Evidence({ w, item }: { w: Welcome; item: RecordSummary }) {
  const { map } = w;
  return (
    <div>
      {Object.entries(item.learningEvidence).map(([key, e]) => (
        <p key={key}>
          {map?.evidence[key]} ·{' '}
          {e.revised && e.performance === 'independent' ? '修正后完成' :
            { independent: '独立', assisted: '受助', unsampled: '未采样' }[e.performance]}
        </p>
      ))}
      <p>
        提示展示 {item.scaffoldExposure} 次，观察到使用 {item.scaffoldUsage} 次
        {item.corrected ? '，有修正' : ''}
      </p>
      <p>下次建议 · {item.nextPractice}</p>
    </div>
  );
}

function OutputTiming({ device }: {device: Session['currentDirective']['device']}) {
  if (!device || device.voiceStartMs == null || device.faceStartMs == null) return null;
  const source = device.voiceSource === 'Ava' ? 'Ava 预制语音'
    : device.voiceSource === 'Ava-online' ? 'Ava 在线合成' : 'Mac 系统语音';
  return <p>
    {source}{device.preparedOnline && ' · 已提前合成'}{device.synthesisMs != null && ` · 合成耗时 ${device.synthesisMs} ms`}
    {device.synthesisWaitMs != null && ` · 本轮等待合成 ${device.synthesisWaitMs} ms`} · 表情与语音指令间隔 {Math.abs(device.voiceStartMs - device.faceStartMs)} ms
    {device.motionStartMs != null && <> · 动作指令于 {device.motionStartMs} ms 发出</>}
    {device.bodyMaxDelta != null && <> · 回位最大偏差 {device.bodyMaxDelta}°</>}
  </p>;
}

export function Teacher({ w, close }: { w: Welcome; close: () => void }) {
  const { s, map } = w,
    d = s?.currentDirective;
  return (
    <aside className="welcome-teacher welcome-tools" aria-label="教师讲解">
      <button onClick={close} aria-label="关闭讲解">
        <X size={16} />
      </button>
      <h2>教师讲解 · 模拟</h2>
      {!s || !d ? (
        <p>开始对话后，可在这里查看任务依据、角色决策与学习证据。</p>
      ) : (
        <>
          {s.workshop && <p>一对一 · {s.workshop.title} · 已完成 {s.workshop.answers.length} 项回应，重试 {s.workshop.repairs} 次</p>}
          <h3>
            情境 {s.scenarioId} · {phases[s.phase]}
          </h3>
          <p>
            新生希望到达 {map?.nodes.D}，避开台阶，{s.scenario.label}。
          </p>
          {s.plan.map((p) => (
            <p key={p}>{p}</p>
          ))}
          <h3>
            {intents[d.intent] || d.intent} · {status[d.status]}
            {d.speechRate && d.speechRate !== 1 ? ` · ${d.speechRate}x` : ''}
          </h3>
          <p>{d.reason}</p>
          {d.agent?.model && <p>{d.agent.model} · 推理 {d.agent.ms} ms</p>}
          <OutputTiming device={d.device}/>
          {!!s.workshop?.memory?.length && <details>
            <summary>最近的学习记录</summary>
            {s.workshop.memory.map((note,i)=><p key={i}>{note}</p>)}
          </details>}
          {d.utteranceEn && <blockquote>{d.utteranceEn}</blockquote>}
          <p>
            {s.phase === 'done' ? 'T10 · S1 / S5' : [d.stepCode, ...d.mechanisms, ...d.services].join(' / ')}
          </p>
          <p>
            等待{waitFor(d)} · {engines[s.engine]}
          </p>
          {s.workshop ? <p>{s.phase === 'done' ? '已完成主课' : '本轮目标 · '+s.workshop.goal}</p> : <>
          <p>仍需补充 · {s.issues.join('，') || '无'}</p>
          <p>
            学生建议 {s.recommendedRoute || '—'}　新生选择 {s.chosenRoute || '—'}
          </p>
          <h3>学生已表达的事实</h3>
          {Object.entries(s.expressedFacts).map(([k, f]) => (
            <details key={k}>
              <summary>
                {k
                  .split('.')
                  .map((i) => labels[i] || i)
                  .join(' ')}{' '}
                · {typeof f.value === 'boolean' ? (f.value ? '是' : '否') : f.value}{' '}
                {f.correct ? '✓' : '待核对'}
                {f.revision ? '（已改）' : ''}
              </summary>
              {f.quote}
            </details>
          ))}
          </>}
          <h3>对话记录 · {s.rounds} 轮往返</h3>
          {s.dialogue.map((m, i) => (
            <p key={i}>
              <b>{m.role === 'robot' ? '悟空' : '学生'}　</b>
              {m.text}
            </p>
          ))}
          <h3>本轮证据</h3>
          <Evidence w={w} item={s} />
          <details>
            <summary>决策回顾</summary>
            {s.trace.map((t) => (
              <p key={t.directiveId}>
                {t.stepCode} · {intents[t.intent] || t.intent} · {status[t.status]}
                {t.speechRate && t.speechRate !== 1 ? ` (${t.speechRate}x)` : ''}　{t.reason}
              </p>
            ))}
          </details>
        </>
      )}
    </aside>
  );
}

export function Mirror({ w }: { w: Welcome }) {
  const {
    s,
    busy,
    playing,
    send,
    start,
    scenario,
    select,
    map,
    audioMode,
    autoReceipt,
    setAutoReceipt,
  } = w;
  const [line, edit] = useState('');
  const [continuing, hold] = useState(false);
  const d = s?.currentDirective;
  const canSpeak = s && s.phase !== 'align' && s.floorOwner === 'student';
  const locked = busy || playing;

  function submit() {
    if (line.trim() && canSpeak && !locked) {
      send(say(line.trim(), continuing));
      edit('');
    }
  }

  return (
    <WukongMirrorDrawer
      preview={preview(s)}
      subtitle={audioMode === 'robot' ? '悟空播音和表情 · 动作以回执为准' : '本地试课 · 动作与语音同步'}
    >
      <div className="welcome-tools">
        {s && d && (
          <>
            <b>
              {phases[s.phase]} · {intents[d.intent] || d.intent} · {status[d.status]}
              {d.speechRate && d.speechRate !== 1 ? ` (${d.speechRate}x)` : ''}
            </b>
            {d.device?.transport && (
              <p>{d.device.transport} · 语音{d.device.voice === 'completed' ? '完成' : d.allowSpeech ? '未确认' : '静默'}
                {' · '}表情{d.device.face === 'completed' ? '完成' : '未确认'} · {d.device.motion === 'completed' ? (d.device.shoulderDegrees
                  ? `肩部 ${d.device.shoulderDegrees.home}° → ${d.device.shoulderDegrees.peak}° → ${d.device.shoulderDegrees.returned}°`
                  : '动作已应答，身体姿态已复核') : '关节未执行或未确认'}</p>
            )}
            {d.utteranceEn && <blockquote>{d.utteranceEn}</blockquote>}
            <p>
              等待{waitFor(d)} · {s.observation || engines[s.engine]}
            </p>
            {s.dialogue.at(-1)?.role === 'student' && <p>学生　{s.dialogue.at(-1)?.text}</p>}
          </>
        )}

        {playing ? (
          <button onClick={w.stop}>停止样例，转手动</button>
        ) : (
          <>
            <fieldset disabled={busy}>
              <select aria-label="任务配置" value={scenario} onChange={(e) => select(e.target.value)}>
                <option value="">按最近学情编排</option>
                {map &&
                  Object.entries(map.scenarios).map(([k, v]) => (
                    <option key={k} value={k}>
                      {k} · {v.label}
                    </option>
                  ))}
              </select>
              <button onClick={() => start(scenario, undefined, true, false, false)}>
                {s ? '按配置重开' : '开始练习'}
              </button>
              <button onClick={() => start(scenario, true, true)}>演示 · 求助完成</button>
              <button onClick={() => start(scenario, false, true)}>演示 · 独立完成</button>
            </fieldset>

            {audioMode === 'local' && (
              <label className="welcome-receipt-toggle">
                <input
                  type="checkbox"
                  checked={!autoReceipt}
                  onChange={(e) => setAutoReceipt(!e.target.checked)}
                />{' '}
                手动回执模式（用于验证失败/中断分支）
              </label>
            )}

            {s && d && s.phase !== 'done' && (
              <>
                {audioMode === 'local' && <fieldset disabled={busy}>
                  <h3>模拟执行回执</h3>
                  {d.status !== 'completed' && (
                    <button
                      onClick={() => {
                        if (d.status !== 'completed') send(receipt(s, advance[d.status]));
                      }}
                    >
                      {
                        {
                          generated: '发送指令',
                          sent: '开始执行',
                          running: '执行完成',
                          failed: '重试指令',
                          cancelled: '重试指令',
                        }[d.status]
                      }
                    </button>
                  )}
                  {['generated', 'sent', 'running'].includes(d.status) && (
                    <>
                      <button onClick={() => send(receipt(s, 'failed'))}>失败</button>
                      <button onClick={() => send(receipt(s, 'cancelled'))}>中断</button>
                    </>
                  )}
                  {s.phase === 'align' && <button onClick={() => send({ type: 'ready' })}>我准备好了</button>}
                  {d.status === 'completed' && <span>已完成</span>}
                </fieldset>}

                <fieldset disabled={busy || !canSpeak}>
                  <h3>模拟学生转写</h3>
                  <textarea
                    value={line}
                    rows={2}
                    maxLength={2000}
                    aria-label="模拟英文转写"
                    placeholder="输入学生英语，Enter 发送"
                    onChange={(e) => edit(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                        e.preventDefault();
                        submit();
                      }
                    }}
                  />
                  <label>
                    <input type="checkbox" checked={continuing} onChange={(e) => hold(e.target.checked)} />{' '}
                    话还没说完
                  </label>
                  <button onClick={submit} disabled={!line.trim()}>
                    发送转写
                  </button>
                  <div>
                    {routes.map((k) => (
                      <button key={k} aria-pressed={s.activePointing === k} onClick={() => send(point(k))}>
                        指{map?.routes[k].label}
                      </button>
                    ))}
                    <button onClick={() => send(point(null))}>不确定</button>
                  </div>
                  <button onClick={() => send({ type: 'speech_start' })}>继续说</button>
                  <button onClick={() => send({ type: 'pause' })}>停顿</button>
                  <button onClick={() => send(say('Go ahead.'))}>让轮</button>
                  <button onClick={() => send(say('Can you help me?'))}>求助</button>
                  <details>
                    <summary>注入测试表达</summary>
                    {Object.entries({
                      请求重听: 'Could you say that again?',
                      请求降速: 'Could you speak more slowly?',
                      核实目的地: 'Where did you say you wanted to go?',
                      '解释 step-free': 'What do you mean by step-free?',
                      邀请看图: 'Let me show you the way.',
                      '指代 this one': refer,
                      推荐中线: "I'd take Market Ramp.",
                      推荐左线: 'I recommend Library Terrace.',
                      完整说明: full,
                      时间说反: full.replace('quicker', 'slower'),
                      差值错误: full.replace('ten seconds', 'twenty seconds'),
                      纠正回述: 'No, you missed Central Plaza.',
                      核对走法: 'Go via Central Plaza.',
                      确认走法: "That's right.",
                    }).map(([name, text]) => (
                      <button key={name} onClick={() => send(say(text, continuing))}>
                        {name}
                      </button>
                    ))}
                    <button onClick={() => send({ ...say(full), confidence: 0.3 })}>低置信转写</button>
                  </details>
                </fieldset>
              </>
            )}
          </>
        )}
        {s && (
          <details>
            <summary>本轮模拟证据 · {s.rounds} 轮</summary>
            <Evidence w={w} item={s} />
            <p>会话 {s.sessionId}</p>
            <p>学生 {s.studentId}</p>
            <button onClick={() => start(s.scenarioId)} disabled={locked}>
              重新开始当前情境
            </button>
          </details>
        )}
        <details>
          <summary>历史模拟记录（{w.history.length}）</summary>
          {w.history.map((item) => (
            <div key={item.sessionId}>
              <h3>
                {item.scenarioId} · {item.confirmedRoute} · {item.rounds} 轮
              </h3>
              {item.completedAt && new Date(item.completedAt).toLocaleString()}
              <Evidence w={w} item={item} />
            </div>
          ))}
        </details>
      </div>
    </WukongMirrorDrawer>
  );
}
