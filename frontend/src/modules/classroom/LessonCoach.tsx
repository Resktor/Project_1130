import { useState, type ReactNode } from 'react';
import {
  Bot,
  Lightbulb,
  MessageCircleQuestion,
  Moon,
  Send,
  Smile,
  Sun,
  Volume2,
  AudioLines,
} from 'lucide-react';
import { tabletOutput, type Action, type Lesson } from './api';
import { SpeakerPanel } from './SpeakerPanel';
import type { VoicePreparation } from './useLessonVoice';
import { Companion } from './Artwork';

export type Act = (action: Action, text?: string, consult?: boolean) => Promise<void>;
export function LessonCoach({
  lesson,
  preparation,
  microphone,
  automatic,
  act,
  busy,
  playing,
  interact,
  receipt,
  blocked,
  editing,
}: {
  lesson: Lesson;
  preparation: VoicePreparation;
  microphone: ReactNode;
  automatic: boolean;
  act: Act;
  busy: boolean;
  playing: boolean;
  editing: boolean;
  interact: (voice: boolean) => void;
  receipt: string;
  blocked: boolean;
}) {
  const [question, setQuestion] = useState('');
  const [consult, setConsult] = useState(false);
  const quiet = lesson.quiet;
  const [voice, setVoice] = useState(false);
  return (
    <aside className="lesson-coach">
      <section className="coach-card">
        <div className="coach-identity">
          <Companion face={lesson.robot.expression} />
          <div>
            <h2>悟空</h2>
            <p>{quiet ? '安静学习中' : automatic ? '自动收音已开启' : tabletOutput ? '课堂互动' : '屏幕陪练'}</p>
          </div>
          <button
            type="button"
            className="class-icon"
            disabled={busy || playing}
            aria-label={quiet ? '关闭安静模式' : '开启安静模式'}
            title={quiet ? '关闭安静模式' : '开启安静模式'}
            onClick={() => void act(quiet ? 'quiet_off' : 'quiet_on')}
          >
            {quiet ? <Sun size={19} /> : <Moon size={19} />}
          </button>
        </div>
        <div className="coach-reason">
          <strong>为什么练这题？</strong>
          <p>{lesson.reason}。</p>
        </div>
        {microphone}
        {lesson.robot.error && (
          <p role="status" className="class-note">
            {lesson.robot.error}
          </p>
        )}
        {lesson.invitation && !busy && !editing && !playing && !quiet && (
          <div className="coach-offer" role="status">
            <strong>{lesson.invitation_text ?? '需要一点提示吗？'}</strong>
            <div className="class-row">
              <button className="class-link" onClick={() => void act('help')}>
                看看提示
              </button>
              <button className="class-link muted" onClick={() => void act('dismiss')}>
                自己试试
              </button>
            </div>
          </div>
        )}
        {!lesson.graded && (
          <>
            <button
              type="button"
              className="class-secondary wide"
              disabled={busy || playing}
              onClick={() => void act('help')}
            >
              <Lightbulb size={18} />
              给我提示
            </button>
            <details className="coach-ask">
              <summary>
                <MessageCircleQuestion size={17} />
                问悟空
              </summary>
              <p className="class-note">
                可以问词义、任务要求、教材出处或练习原因。只有获得本题的解题线索才计为受助。
              </p>
              {lesson.use_model && (
                <label className="class-toggle">
                  <input
                    type="checkbox"
                    checked={consult}
                    disabled={busy}
                    onChange={(e) => setConsult(e.target.checked)}
                  />
                  本地不确定时，允许把这次问题发给已配置的模型。请勿填写个人信息。
                </label>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (question.trim()) {
                    void act('ask', question.trim(), consult);
                    setConsult(false);
                  }
                }}
              >
                <input
                  maxLength={160}
                  aria-label="向悟空提问"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="例如，这题怎么填写？"
                  disabled={busy}
                />
                <button
                  type="submit"
                  className="class-icon"
                  aria-label="发送问题"
                  disabled={busy || !question.trim() || playing}
                >
                  <Send size={17} />
                </button>
              </form>
              {lesson.clarification && (
                <p role="status" className="coach-clarification">
                  {lesson.clarification}
                </p>
              )}
            </details>
          </>
        )}
      </section>
      <section className="coach-card review-card">
        <div className="class-row">
          <strong>本章重点复练</strong>
          <span>{lesson.learning.priorities.length} 项</span>
        </div>
        {lesson.learning.priorities.length ? (
          <ul>
            {lesson.learning.priorities.map((label) => (
              <li key={label}>{label}</li>
            ))}
          </ul>
        ) : (
          <p>暂时没有反复出错的知识点。</p>
        )}
      </section>
      {preparation.available && preparation.enabled && (
        <div className="lesson-narration">
          <p className="class-note" role="status">
            <AudioLines size={17} />
            {preparation.note}
          </p>
          <div className="class-row">
            {preparation.failed && (
              <button type="button" className="class-link" onClick={() => preparation.toggle(true)}>
                重试合成
              </button>
            )}
            <button type="button" className="class-link muted" onClick={() => preparation.toggle(false)}>
              停止提前合成
            </button>
          </div>
        </div>
      )}
      {!quiet && tabletOutput && (
        <SpeakerPanel
          lesson={lesson}
          busy={busy || playing || editing}
          blocked={blocked}
        />
      )}
      {!quiet && !tabletOutput && (
        <details className="robot-controls">
          <summary>
            <Bot size={18} />
            {automatic ? '悟空朗读与表情' : '连接实体悟空'}
          </summary>
          <p className="class-note">每轮仅可发送一次。默认只同步表情，不执行肢体动作。</p>
          {preparation.available && (
            <label className="class-toggle">
              <input
                type="checkbox"
                checked={preparation.enabled}
                onChange={(e) => preparation.toggle(e.target.checked)}
              />
              同意让 Ava 在线提前合成本课必做对话，每次最多准备 4 句，保存在本机
            </label>
          )}
          {lesson.exercise.can_read && (
            <label className="class-toggle">
              <input
                type="checkbox"
                checked={voice}
                disabled={blocked || busy}
                onChange={(e) => setVoice(e.target.checked)}
              />
              使用本题语音，未备好时同意发给 Ava 在线朗读
            </label>
          )}
          <button
            type="button"
            className="class-secondary wide"
            disabled={blocked || busy || playing || editing}
            onClick={() => interact(voice && lesson.exercise.can_read)}
          >
            {voice && lesson.exercise.can_read ? (
              <>
                <Volume2 size={17} />
                用真机朗读并同步表情
              </>
            ) : (
              <>
                <Smile size={17} />
                同步真机表情
              </>
            )}
          </button>
          {receipt && <p role="status">{receipt}</p>}
        </details>
      )}
    </aside>
  );
}
