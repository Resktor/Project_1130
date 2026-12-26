import type { RefObject } from 'react';
import { Check } from 'lucide-react';
import type { Exercise } from './api';

export function completeInput(item: Exercise, value: string) {
  if (!value.trim()) return false;
  switch (item.response) {
    case 'fields':
    case 'roles': {
      const values = value.split(item.response === 'roles' ? ',' : '\n');
      return values.length === item.fields.length && values.every((v) => v.trim());
    }
    case 'sequence':
    case 'stress':
      return value.split(',').length === item.select_count;
    default:
      return true;
  }
}

export function AnswerInput({
  item,
  value,
  onChange,
  field,
  busy,
  writing,
}: {
  item: Exercise;
  value: string;
  onChange: (v: string) => void;
  field: RefObject<HTMLTextAreaElement | null>;
  busy: boolean;
  writing: boolean;
}) {
  const kind = item.response;
  if (kind === 'fields' || kind === 'roles') {
    const separator = kind === 'roles' ? ',' : '\n';
    const parts = item.fields.map((_, i) => value.split(separator)[i] ?? '');
    const replace = (i: number, s: string) => {
      parts[i] = s;
      onChange(parts.join(separator));
    };
    return (
      <div className={'answer-fields ' + kind}>
        {item.fields.map((label, i) => (
          <label key={i}>
            <span>{label}</span>
            {kind === 'roles' || (i === 0 && item.choices.length) ? (
              <select disabled={busy} value={parts[i]} onChange={(e) => replace(i, e.target.value)}>
                <option value="">请选择</option>
                {item.choices.map((choice) => (
                  <option key={choice.id} value={choice.id}>
                    {choice.label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                readOnly={busy}
                maxLength={160}
                autoComplete="off"
                value={parts[i]}
                onChange={(e) => replace(i, e.target.value)}
                placeholder={'填写' + label.replace('？', '')}
              />
            )}
          </label>
        ))}
      </div>
    );
  }
  if (kind === 'select' || kind === 'stress' || kind === 'sequence') {
    const selected = value.split(',').filter(Boolean);
    const single = kind === 'select';
    const choose = (id: string) => {
      if (single) return onChange(id);
      onChange((selected.includes(id) ? selected.filter((k) => k !== id) : [...selected, id]).join(','));
    };
    return (
      <div role="group" aria-label="教材选项" className={'answer-choices ' + kind}>
        {item.choices.map((choice, i) => {
          const index = selected.indexOf(choice.id),
            active = index !== -1;
          return (
            <button
              key={choice.id}
              type="button"
              aria-pressed={active}
              disabled={busy || (!single && !active && selected.length === item.select_count)}
              onClick={() => choose(choice.id)}
            >
              {kind !== 'stress' && (
                <span className="option-index" aria-hidden="true">
                  {single ? String.fromCharCode(65 + i) : active ? index + 1 : '–'}
                </span>
              )}
              {choice.badge && (
                <span aria-hidden="true" className="option-badge">
                  {choice.badge}
                </span>
              )}
              <span>
                <span>{choice.label}</span>
                {choice.sublabel && <small>{choice.sublabel}</small>}
              </span>
              {active && single && <Check aria-hidden="true" size={18} />}
            </button>
          );
        })}
      </div>
    );
  }
  const essay = kind === 'essay';
  return (
    <>
      <textarea
        ref={field}
        aria-label={essay ? '我的四段作文' : '我的英文回答'}
        aria-describedby="task-question task-instruction"
        placeholder={
          item.answer_audio
            ? '填写正确的词形…'
            : item.audio
              ? '填入你听到的内容…'
              : essay
                ? '用空行分隔四段…'
                : '在这里输入你的英文回答…'
        }
        rows={essay ? 10 : writing ? 3 : 2}
        spellCheck={false}
        lang="en"
        maxLength={essay ? 3000 : writing ? 1250 : 500}
        value={value}
        readOnly={busy}
        onChange={(event) => onChange(event.target.value)}
      />
      {essay && (
        <p className="essay-count">
          {value.match(/[A-Za-z]+(?:['’-][A-Za-z]+)*/g)?.length ?? 0} 词　·　
          {
            value
              .trim()
              .split(/\n\s*\n/)
              .filter(Boolean).length
          }{' '}
          段
        </p>
      )}
    </>
  );
}
