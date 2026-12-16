// One observer per focused field. A run of Backspace events is one revision.
// A replacement (including an equal-length replacement) both deletes and inserts.
export class WritingObserver {
  private deletes: number[] = [];
  private previous = "";
  private deleting = false;
  private revisions: number[] = [];

  reset(value: string) {
    this.previous = value;
    this.duplicate = false;
    this.deleting = false;
    this.revisions = [];
    this.deletes = [];
  }

  edit(value: string, now: number) {
    const old = this.previous;
    if (old === value) return;
    this.previous = value;
    let start = 0, end = 0;
    while (start < old.length && old[start] === value[start]) start++;
    while (end < Math.min(old.length,value.length) - start &&
      old[old.length-1-end] === value[value.length-1-end]) end++;
    const removed = old.slice(start, old.length-end).trim();
    const added = value.slice(start, value.length-end).trim();
    const tail = value.length - end;
    const nearby = value.slice(Math.max(0, tail - 160), tail + 40);
    // Consecutive Chinese phrases or a duplicated English phrase of three words.
    const echo = /([\p{Script=Han}]{4,32})\1|\b([a-z]+(?:\s+[a-z]+){2,8})\s+\2\b/iu;
    this.duplicate = echo.test(nearby) && !!added;
    if (removed && !added) this.deletes = [...this.deletes.slice(-2), now];
    else if (added) this.deletes = [];
    if (removed && !this.deleting) this.revisions = [...this.revisions.slice(-1), now];
    if (removed || added) this.deleting = !added;
  }

  // Look only near the edit, not at unrelated repetitions elsewhere in the essay.
  private duplicate = false;
  hasDuplicate() { return this.duplicate; }

  repeated(now: number) {
    return (this.revisions.length === 2 && now - this.revisions[0] <= 45000) ||
      (this.deletes.length === 3 && now - this.deletes[0] <= 5000);
  }
}
