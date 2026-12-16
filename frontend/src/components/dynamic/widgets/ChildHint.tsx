const ideas: Record<number, [string, string]> = {
  1: ["给故事里的朋友起小名。想一想，收到消息后，他们会说什么？", "小雨在群里发了___。后来，朋友们___。"],
  2: ["只写好处或麻烦，选一句就行。两面都想写，可以用 but（但是）连起来。", "Social media helps college students ___. / It can also ___."],
  3: ["写大家常做的事。use … to … 的意思是“用……来做……”。", "Many college students use ___ to ___."],
  4: ["先找出谁邀请了谁，再往下读。哪一句说了这次邀请帮了什么忙？", "why 就是“为什么”。"],
  5: ["只挑一个变化。可以想一想，聊天变得更容易了，还是更难了？", "Group chats can ___."],
  6: ["把小事想成一张照片。里面有谁？他们在做什么？", "For example, ___ shared ___ in a group chat."],
  7: ["试着接上“所以……”。写出朋友们接下来会怎么做。", "So they ___."],
  8: ["换一个新想法。用手指数一数，想法、小事、原因都写到了吗？", "如果要转个弯说另一面，可以用 However, …（不过，……）。"],
  9: ["读完一句，想想它回答了哪个问题。", "P 我怎么看？　Ev 发生了什么？　Ex 为什么？　L 这又说明什么？"],
  10: ["想象朋友读完了你的文章。你希望他下次怎么做？", "We can ___ when we ___."],
  11: ["读一段，停一下。两件小事说明了不同的想法吗？最后的建议能做到吗？", "再查一遍句首大写、句末标点和词数。"],
  12: ["选出最喜欢的一句话。", "读给自己听，说说你为什么喜欢它。"],
};

export function ChildHint({ step }: { step: number }) {
  const idea = ideas[step];
  if (!idea) return null;
  return <details key={step} className="childHint">
    <summary>{step === 12 ? "和悟空一起回顾" : "给我一点提示"}</summary>
    <span>{idea[0]}</span><span>{idea[1]}</span>
  </details>;
}
