import type { WritingCardProps } from "./WritingAtomicCard";

const stages = [
  "审题",
  "整理经历",
  "说出想法",
  "完成开头",
  "读小例子",
  "说想法",
  "举例子",
  "讲原因",
  "自己写一段",
  "贴标签",
  "写结尾",
  "修订全文",
  "回顾方法",
];

export function LessonBridge({
  writing: d,
}: Pick<WritingCardProps, "writing">) {
  const i = d.step;
  if (!i || !d.transition) return null;
  const evidence: Record<number, string> = {
    2: d.effect,
    3: d.sentence,
    4: [d.texts[3], d.sentence].filter(Boolean).join(" "),
    5: d.sentence,
    6: d.texts[5],
    7: d.texts[6],
    8: d.texts[7],
    9: d.texts[8],
    10: d.sentence,
    11: d.texts[10],
  };
  const example = evidence[i]?.trim();
  return (
    <section className="lessonBridge" aria-label="悟空带你进入下一步">
      <b>
        悟空伴写　{stages[i - 1]} → {stages[i]}
      </b>
      {example && (
        <q>{example.length > 210 ? example.slice(0, 207) + "…" : example}</q>
      )}
      <p>{d.transition}</p>
    </section>
  );
}
