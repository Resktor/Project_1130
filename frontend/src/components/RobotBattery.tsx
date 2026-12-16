import { useEffect, useState } from "react";
import { Battery, BatteryCharging, BatteryFull, BatteryLow, BatteryMedium } from "lucide-react";

type Reading = { percent: number; charging: boolean };

export default function RobotBattery({ connected }: { connected: boolean }) {
  const [reading, setReading] = useState<Reading | null>(null);

  useEffect(() => {
    let pending: AbortController | undefined;
    async function update() {
      pending?.abort();
      if (document.hidden) return;
      const request = new AbortController();
      pending = request;
      const timeout = window.setTimeout(() => request.abort(), 6000);
      try {
        const response = await fetch("/api/social/battery", {
          cache: "no-store",
          headers: { "X-Classroom": "social" },
          signal: request.signal,
        });
        const value = response.ok ? (await response.json()).battery : null;
        if (pending === request) setReading(value ?? null);
      } catch {
        if (pending === request) setReading(null);
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void update();
    const timer = window.setInterval(update, 15000);
    document.addEventListener("visibilitychange", update);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
      pending?.abort();
      pending = undefined;
    };
  }, [connected]);

  const low = reading && !reading.charging && reading.percent <= 20;
  const Icon = !reading ? Battery : reading.charging ? BatteryCharging :
    low ? BatteryLow : reading.percent >= 80 ? BatteryFull : BatteryMedium;
  const label = !reading ? "悟空电量暂不可用，请检查悟空连接" :
    `悟空电量 ${reading.percent}%${reading.charging ? "，充电中" : low ? "，电量低" : ""}`;
  return (
    <div className="robotBattery" role="status" aria-label={label} title={label}
      data-state={!reading ? "unknown" : low ? "low" : "normal"}>
      <Icon size={21} aria-hidden="true" />
      {reading ? `${reading.percent}%` : "—"}
      {reading?.charging && <small>充电中</small>}
    </div>
  );
}
