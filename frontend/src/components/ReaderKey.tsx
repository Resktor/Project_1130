import {useEffect, useRef, useState} from "react";

// Ignore presses from before (re)connection, another step or a hidden tab.
export function ReaderKey({ask, disabled}: {ask: (chest?: boolean) => void; disabled: boolean}) {
  const [enabled, enable] = useState(false);
  const [hint, describe] = useState("");
  const latest = useRef(ask);
  latest.current = ask;
  useEffect(() => {
    if (!enabled || disabled) return;
    let last: {session: string; press: number} | undefined;
    const abort = new AbortController();
    let timer = 0;
    const reset = () => { last = undefined; };
    const eligible = () => !document.hidden && document.hasFocus() &&
      !document.querySelector('dialog[open], .posePopup, .offerTitle');
    async function poll() {
      try {
        if (!eligible()) return reset();
        const res = await fetch("/api/social/reader-key", {
          method:"POST", headers:{"X-Classroom":"social"}, signal:abort.signal,
        });
        if (!res.ok) throw Error();
        const next = await res.json();
        if (abort.signal.aborted || !eligible()) return reset();
        const previous = last;
        last = next;
        describe("轻按悟空胸键，听一个读者问题");
        if (previous && previous.session === next.session && next.press > previous.press &&
            next.ageMs >= 0 && next.ageMs < 2000) latest.current(true);
      } catch {
        if (abort.signal.aborted) return;
        enable(false);
        describe("胸键未连接，请检查机身桥接版本。仍可点「问问读者」。");
        return;
      } finally {
        if (!abort.signal.aborted) timer = window.setTimeout(poll, 1000);
      }
    }
    window.addEventListener("blur", reset);
    void poll();
    return () => {
      window.removeEventListener("blur", reset);
      abort.abort();
      clearTimeout(timer);
    };
  }, [enabled, disabled]);
  return <>
    <button disabled={disabled} onClick={() => ask()}>问问读者</button>
    <button disabled={disabled} aria-pressed={enabled} onClick={() => {
      describe(enabled ? "" : "正在连接胸键…");
      enable(!enabled);
    }}>{enabled ? "关闭胸键" : "启用胸键"}</button>
    {hint && <small>{hint}</small>}
  </>;
}
