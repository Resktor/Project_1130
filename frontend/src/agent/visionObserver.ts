export type Pose = { yaw: number; tilt: number; pitch?: number };
export type Signal = "look_away" | "posture_tilt";
export const limit = { look_away: 8, posture_tilt: 6 };
export function pose(
  matrix: number[],
  points: { x: number; y: number }[],
): Pose | null {
  if (matrix.length !== 16 || !points[263]) return null;
  const a = points[33],
    b = points[263];
  const dx = b.x - a.x,
    dy = (b.y - a.y) * 0.75;

  const yaw = (Math.atan2(matrix[8], matrix[10]) * 180) / Math.PI;
  const pitch = Math.atan2(-matrix[9], Math.hypot(matrix[8], matrix[10])) * 180 / Math.PI;
  const tilt = (Math.atan2(dy, dx) * 180) / Math.PI;
  if (
    ![yaw, tilt, pitch].every(Number.isFinite) ||
    Math.hypot(dx,dy) < 0.055 ||
    Math.abs(yaw) > 70
  )
    return null;
  return { yaw, tilt, pitch };
}
type Joint = { x:number; y:number; visibility?:number };
export function shoulders(people: Joint[][]) {
  if (people.length !== 1) return false;
  const a = people[0][11], b = people[0][12];
  return [a,b].every(j => j && (j.visibility ?? 0) >= .65 &&
    j.x >= 0 && j.x <= 1 && j.y >= 0 && j.y <= 1) && Math.hypot(a.x-b.x,a.y-b.y) > .09;
}

// MediaPipe Pose uses landmarks 15/16 for wrists and 11/12 for shoulders.
// Track the current run only. Seeing hands alone says nothing about writing.
export class HandObservation {
  frames = 0;
  consecutive = 0;
  private since = 0;
  private last = 0;

  update(people: Joint[][], now: number) {
    const person = people.length === 1 ? people[0] : [];
    const visible = [15,16].every(i => {
      const j = person[i];
      return j && (j.visibility ?? 0) >= .7 && j.x >= 0 && j.x <= 1 && j.y >= 0 && j.y <= 1;
    });
    if (visible) this.frames++;
    const raised = visible && shoulders(people) &&
      [15,16].every(i => person[i].y < person[i-4].y - .04);
    if (!raised || now - this.last > 1200) this.consecutive = 0;
    this.last = now;
    if (!raised) return {visible, raised, sustained:false, seconds:0};
    if (!this.consecutive) this.since = now;
    this.consecutive++;
    const seconds = Math.floor((now - this.since) / 1000);
    return {visible, raised, seconds, sustained:seconds >= 3 && this.consecutive >= 5};
  }
}

export class VisionObserver {
  // Keep only the reference angles. Never carry a timer across bursts.
  reference?: Pose;
  reused = false;
  reading = false;
  constructor(reference?: Pose) { this.reference = reference; }
  samples: Pose[] = [];
  base?: Pose;
  signal?: Signal;
  direction = 0;
  since = 0;
  last = 0;
  epoch = 0;
  judged = false;
  cooldown = 0;
  clear() {
    this.signal = undefined;
    this.judged = false;
    this.epoch++;
  }
  update(p: Pose | null, now: number) {
    if (!p || now - this.last > 1800) {
      this.clear();
      this.samples = [];
    }
    this.last = now;
    if (!p) return null;
    if (!this.base) {
      if (Math.abs(p.yaw) > 55 || Math.abs(p.tilt) > 22) {
        this.samples = [];
        return null;
      }
      this.samples.push(p);
      const stable = (v: Pose, center: Pose) =>
        Math.abs(v.yaw - center.yaw) <= 9 &&
        Math.abs(v.tilt - center.tilt) <= 8 &&
        Math.abs((v.pitch ?? 0) - (center.pitch ?? 0)) <= 12;
      const ref = this.reference;
      if (ref && this.samples.length === 3 && this.samples.every(v => stable(v,ref))) {
        this.base = ref;
        this.reused = true;
      } else if (this.samples.length >= 7) {
        this.samples = this.samples.slice(-7);
        const median = (k: keyof Pose) =>
          this.samples.map(v => v[k] ?? 0).sort((a,b) => a-b)[3];
        const center = {yaw: median("yaw"), tilt: median("tilt"),
          pitch: median("pitch")};
        if (stable(p,center) && this.samples.filter(v => stable(v,center)).length >= 5)
          this.base = center;
      }
      if (this.base) this.samples = [];
      return null;
    }
    this.reading = Math.abs(p.pitch ?? 0) >= 20 ||
      Math.abs((p.pitch ?? 0) - (this.base.pitch ?? 0)) >= 16;
    // Looking down at a book or returning from an oblique angle is ambiguous.
    if (this.reading || (Math.abs(this.base.yaw) > 24 && Math.abs(p.yaw) < 15)) {
      if (this.signal) this.clear();
      return null;
    }
    const yaw = Math.abs(p.yaw - this.base.yaw),
      tilt = Math.abs(p.tilt - this.base.tilt);
    const signal: Signal | undefined =
      yaw > (this.signal === "look_away" ? 24 : 30)
        ? "look_away"
        : tilt > (this.signal === "posture_tilt" ? 14 : 19)
          ? "posture_tilt"
          : undefined;
    const direction = Math.sign(signal === "look_away" ? p.yaw - this.base.yaw : p.tilt - this.base.tilt);
    if (signal !== this.signal || (signal && this.direction !== direction)) {
      this.clear();
      this.signal = signal;
      this.direction = direction;
      this.since = now;
    }
    if (!signal) return null;
    return {
      signal,
      seconds: Math.min(120, Math.floor((now - this.since) / 1000)),
      yaw: Math.round(yaw),
      tilt: Math.round(tilt),
    };
  }
}
