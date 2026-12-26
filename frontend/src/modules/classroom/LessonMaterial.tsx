import { useEffect, useRef, useState } from 'react';
import { BookOpen, Headphones, Pause } from 'lucide-react';
import { Campus } from '../speaking/Campus';
import type { Exercise, Point } from './api';

// Only a continuous played range covers the prompt. A play click, a seek to
// the end or a paused partial recording cannot stand in for listening.
function playedClip(audio: HTMLAudioElement, clip: NonNullable<Exercise['audio']>) {
  const end = clip.end == null ? audio.duration : clip.end / 1000;
  const start = clip.start / 1000;
  if (!Number.isFinite(end) || end <= start || audio.error || audio.muted || !audio.volume) return false;
  const ranges = audio.played;
  for (let i = 0; i < ranges.length; i++) {
    // Codec padding and timestamp rounding can differ by a few milliseconds.
    if (ranges.start(i) <= start + 0.05 && ranges.end(i) >= end - 0.05) return true;
  }
  return false;
}

function Listen({
  clip,
  playing,
  setPlaying,
  disabled,
  markClue,
  markPlayed,
}: {
  clip: NonNullable<Exercise['audio']>;
  playing: boolean;
  setPlaying: (value: boolean) => void;
  disabled: boolean;
  markClue?: () => void;
  markPlayed?: () => void;
}) {
  const player = useRef<HTMLAudioElement>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const audio = player.current!;
    return () => {
      audio.pause();
      setPlaying(false);
    };
  }, [setPlaying]);
  useEffect(() => {
    if (disabled) player.current?.pause();
  }, [disabled]);

  async function play() {
    const audio = player.current!;
    if (!audio.paused && !audio.error) {
      audio.pause();
      return;
    }
    setError(false);
    try {
      // A failed media element keeps its error across play() calls. Retry
      // the same local source, then seek back to this question's clip.
      if (audio.error) audio.load();
      audio.currentTime = clip.start / 1000;
      await audio.play();
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(true);
      setPlaying(false);
    }
  }
  return (
    <>
      <audio
        ref={player}
        src={clip.url}
        preload="metadata"
        onTimeUpdate={(e) => {
          const el = e.currentTarget;
          if (clip.end != null && !el.paused && el.currentTime * 1000 >= clip.end) {
            if (markPlayed && playedClip(el, clip)) markPlayed();
            el.pause();
          }
        }}
        onPlaying={markClue}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={(e) => {
          if (markPlayed && playedClip(e.currentTarget, clip)) markPlayed();
          setPlaying(false);
        }}
        onError={(e) => {
          e.currentTarget.pause();
          setPlaying(false);
          setError(true);
        }}
      />
      <button
        type="button"
        className="class-secondary listen"
        disabled={disabled}
        onClick={() => void play()}
      >
        {playing ? <Pause size={18} /> : <Headphones size={18} />}
        {playing ? '暂停播放' : '播放教材原音'}
        {clip.end != null && <small aria-hidden="true">{Math.ceil((clip.end - clip.start) / 1000)} s</small>}
      </button>
      {error && (
        <p role="alert" className="class-alert">
          原音暂时无法播放，请重试或暂停后再继续。
        </p>
      )}
    </>
  );
}

const sides: Record<string, string> = { left: '左侧', middle: '中间', right: '右侧' };

export function LessonMaterial({
  item,
  playing,
  setPlaying,
  played,
  markPlayed,
  disabled,
  point,
  setPoint,
}: {
  item: Exercise;
  point?: Point;
  setPoint: (p: Point) => void;
  playing: boolean;
  setPlaying: (value: boolean) => void;
  played: boolean;
  markPlayed?: () => void;
  disabled: boolean;
}) {
  return (
    <>
      <div className="material">
        <div className="source-line">
          <BookOpen size={16} />
          {item.source}
        </div>
        {item.prompt && <p className="material-scene">{item.prompt}</p>}
        {item.scene && (
          <p className="material-scene" lang="en">
            {item.scene}
          </p>
        )}
        <p className="source-text" lang="en">
          {item.passage}
        </p>
        {item.draft && item.response !== 'essay' && (
          <div className="student-draft">
            你的上一步草稿<p lang="en">{item.draft}</p>
          </div>
        )}
        {item.original && item.original !== item.passage && (
          <details>
            <summary>查看教材原题</summary>
            <p lang="en">{item.original}</p>
          </details>
        )}
        {item.audio && (
          <div className="material-listening">
            <Listen
              clip={item.audio}
              playing={playing}
              setPlaying={setPlaying}
              disabled={disabled}
              markClue={item.answer_audio ? markPlayed : undefined}
              markPlayed={item.listening_check ? markPlayed : undefined}
            />
            {item.answer_audio && markPlayed && (
              <span role="status" className="playback-note">
                {played ? '已播放答案线索，本题按受助作答记录。' : '这段原音含有答案，播放后将按受助作答记录。'}
              </span>
            )}
            {item.listening_check && markPlayed && (
              <span role="status" className="playback-note">
                {played ? '已完整播放本题原音' : '听完原音再答题，才能记录听辨表现。'}
              </span>
            )}
          </div>
        )}
      </div>
      <div className={item.map ? 'class-route-grid' : ''}>
        {item.map && (
          <div className="chapter-map" inert={disabled}>
            <Campus
              map={item.map}
              s={{
                chosenRoute: null,
                confirmedRoute: null,
                activePointing: point ?? null,
                candidate: null,
                retellIndex: 0,
                currentDirective: { mapFocus: null },
                workshop: { closed: item.closed },
              }}
              onPoint={setPoint}
            />
          </div>
        )}
        {item.routes && (
          <div className="class-routes">
            <table aria-label={item.practice_conditions ? '本题练习路线' : '校园地图路线'}>
              {item.practice_conditions && <caption>本题使用下表的新数据，教材地图保持原样。</caption>}
              <thead>
                <tr>
                  <th>路线</th>
                  <th>方向</th>
                  <th>距离</th>
                  <th>用时</th>
                  <th>台阶</th>
                </tr>
              </thead>
              <tbody>
                {item.routes.map((route) => (
                  <tr key={route.name}>
                    <th scope="row" lang="en">
                      {item.pointing ? (
                        <button
                          type="button"
                          className="class-secondary"
                          disabled={disabled}
                          aria-pressed={route.id === point}
                          onClick={() => setPoint(route.id)}
                        >
                          {route.name}
                        </button>
                      ) : (
                        route.name
                      )}
                    </th>
                    <td>{sides[route.side] || route.side}</td>
                    <td>{route.meters} m</td>
                    <td>{route.seconds} s</td>
                    <td>{route.stairs ? '有' : '无'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
