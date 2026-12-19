import { useState } from 'react';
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

function preview(s?: Session) {
  const robot = new VirtualWukongProxy().getState();
  if (!s) return robot;
  const d = s.currentDirective;
  const pad = d.attentionTarget === 'pad',
    hand = d.intent === 'request_turn',
    busy = d.status === 'running';
  const concern = d.intent === 'listen_and_react' && d.mapFocus === 'T';
  robot.actionLabel = concern ? '听到有台阶，摇头表示顾虑' : intents[d.intent] || d.intent;
  robot.expression = hand ? 'curious' : s.phase === 'done' ? 'happy' : 'thinking';
  robot.action = hand ? 'raise_hand' : pad ? 'tilt_head' : s.phase === 'done' ? 'wave' : 'idle';
  const caps = robot.capabilities;
  caps.head = {
    state: pad ? 'look_at_pad' : 'look_at_student',
    labelZh: concern ? '看向台阶并摇头' : pad ? '看向地图' : '面向学生',
    active: busy,
  };
  caps.arm = {
    state: hand ? 'raise_hand' : pad ? 'point_to_pad' : 'rest',
    labelZh: hand ? '举手申请' : pad ? '示意地图' : '自然垂放',
    active: hand || busy,
  };
  caps.eye = { state: robot.expression, labelZh: s.phase === 'done' ? '微笑' : '专注', active: busy };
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
          {{ independent: '独立', assisted: '受助', unsampled: '未采样' }[e.performance]}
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
          {d.utteranceEn && <blockquote>{d.utteranceEn}</blockquote>}
          <p>
            {s.phase === 'done' ? 'T10 · S1 / S5' : [d.stepCode, ...d.mechanisms, ...d.services].join(' / ')}
          </p>
          <p>
            等待{waitFor(d)} · {engines[s.engine]}
          </p>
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
          <h3>对话记录 · {s.rounds} 轮往返</h3>
          {s.dialogue.map((m, i) => (
            <p key={i}>
              <b>{m.role === 'robot' ? '新生' : '学生'}　</b>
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
      subtitle={audioMode === 'robot' ? '真机模式 · 等待设备回执' : '本地试课 · 动作与语音同步'}
    >
      <div className="welcome-tools">
        {s && d && (
          <>
            <b>
              {phases[s.phase]} · {intents[d.intent] || d.intent} · {status[d.status]}
              {d.speechRate && d.speechRate !== 1 ? ` (${d.speechRate}x)` : ''}
            </b>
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
              <button onClick={() => start(scenario)}>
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
                <fieldset disabled={busy}>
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
                </fieldset>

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
