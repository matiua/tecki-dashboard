const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInContext, createContext } = require("node:vm");

function dashboard() {
  let clock = 0;
  let nextTimer = 0;
  let minute = 600;
  const timers = new Map();
  const loads = [];
  const nodes = new Map();
  class Element {
    constructor(id = "") {
      this.id = id;
      this.src = "/app/mascot/idle-still.webp";
      this.dataset = {};
      this.style = {};
      this.complete = true;
      this.naturalWidth = 256;
      this.childElementCount = 0;
      const classes = new Set();
      this.classList = { add: (x) => classes.add(x), remove: (x) => classes.delete(x), contains: (x) => classes.has(x) };
    }
    addEventListener() {}
    before(stage) { this.stage = stage; }
    append(image, ghost) { this.ghost = ghost; }
    cloneNode() { return new Element(); }
    removeAttribute(name) { delete this[name]; }
  }
  const get = (id) => {
    if (!nodes.has(id)) nodes.set(id, new Element(id));
    return nodes.get(id);
  };
  const motion = { matches: false, addEventListener(_, callback) { this.change = callback; } };
  const document = { hidden: false, addEventListener(_, callback) { this.visibility = callback; } };
  const context = createContext({
    $: get, el: () => new Element(), document,
    Image: class { constructor() { loads.push(this); } },
    matchMedia: () => motion, nowMinute: () => minute,
    minutes: (text) => /^\d{1,2}:\d{2}$/.test(text || "") ? Number(text.split(":")[0]) * 60 + Number(text.split(":")[1]) : null,
    plural: (n, one, few, many) => n % 100 >= 11 && n % 100 <= 14 ? many : n % 10 === 1 ? one : n % 10 >= 2 && n % 10 <= 4 ? few : many,
    setTimeout(callback, delay) { const id = ++nextTimer; timers.set(id, { at: clock + delay, callback }); return id; },
    clearTimeout: (id) => timers.delete(id), haptic() {}, showView() {},
  });
  runInContext(readFileSync(join(__dirname, "../public/app/companion.js"), "utf8"), context);
  const pet = runInContext("companion", context);
  pet.setup();
  function advance(ms) {
    const end = clock + ms;
    for (;;) {
      const next = [...timers.entries()].filter(([, timer]) => timer.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!next) break;
      clock = next[1].at;
      timers.delete(next[0]);
      next[1].callback();
    }
    clock = end;
  }
  return { pet, motion, document, loads, timers, advance, setMinute: (n) => { minute = n; }, caption: get("companion-caption"), summary: get("companion-context"), tasks: get("companion-tasks"), lessons: get("companion-lessons"), home: get("companion-today"), chat: get("companion-chat") };
}

test("keeps the current frame until the next pose loads, then dissolves", () => {
  const d = dashboard();
  const original = d.home.src;
  assert.ok(original.endsWith("-still.webp"));
  d.loads.at(-1).onload();
  assert.ok(d.home.src.includes("idle.webp?"));
  assert.equal(d.home.stage.ghost.src, original);
  assert.equal(d.home.stage.ghost.hidden, false);
  d.advance(240);
  assert.equal(d.home.stage.ghost.hidden, true);
});

test("rests between scenes and only makes a tiny nod during the pause", () => {
  const d = dashboard();
  d.loads.at(-1).onload();
  d.advance(2240);
  d.loads.at(-1).onload();
  assert.ok(d.home.src.endsWith("-still.webp"));
  const loaded = d.loads.length;
  d.advance(17000);
  assert.equal(d.loads.length, loaded);
  assert.equal(d.home.stage.classList.contains("is-nodding"), false);
  d.advance(16000);
  assert.equal(d.loads.length, loaded + 1);
});

test("ordinary data updates do not restart the animation or its timers", () => {
  const d = dashboard();
  d.loads.at(-1).onload();
  const loaded = d.loads.length;
  const timers = d.timers.size;
  d.pet.update({ days: [] });
  d.pet.update({ days: [] });
  assert.equal(d.loads.length, loaded);
  assert.equal(d.timers.size, timers);
});

test("a stale load cannot replace a newer state", () => {
  const d = dashboard();
  const stale = d.loads.at(-1).onload;
  d.pet.setBusy("chat", true);
  d.loads.at(-1).onload();
  const source = d.home.src;
  stale();
  assert.equal(d.home.src, source);
  assert.equal(d.home.dataset.pose, "thinking");
});

test("hidden tabs and reduced motion stop all animation timers", () => {
  for (const mode of ["hidden", "reduced"]) {
    const d = dashboard();
    d.loads.at(-1).onload();
    if (mode === "hidden") { d.document.hidden = true; d.document.visibility(); }
    else { d.motion.matches = true; d.motion.change(); }
    assert.equal(d.timers.size, 0);
    assert.ok(d.home.src.endsWith("-still.webp"));
    const loaded = d.loads.length;
    d.advance(60000);
    assert.equal(d.loads.length, loaded);
    assert.equal(d.home.stage.ghost.hidden, true);
  }
});

test("leaving a view cancels its outstanding load and recurring scenes", () => {
  const d = dashboard();
  const pending = d.loads.at(-1);
  d.pet.setView("chat");
  assert.equal(pending.onload, null);
  assert.ok(d.home.src.endsWith("-still.webp"));
  d.loads.at(-1).onload();
  assert.equal(d.chat.dataset.pose, "welcome");
  d.pet.setView("mail");
  assert.equal(d.timers.size, 0);
  assert.ok(d.chat.src.endsWith("-still.webp"));
});

test("failed assets preserve the last good frame instead of a broken image", () => {
  const d = dashboard();
  const source = d.home.src;
  d.loads.at(-1).onerror();
  assert.ok(d.loads.at(-1).src.endsWith("-still.webp"));
  d.loads.at(-1).onerror();
  assert.equal(d.home.src, source);
  assert.equal(d.timers.size, 0);
});

test("weather changes Tecki's pose without mistaking snow for rain", () => {
  const d = dashboard();
  for (const [weather, expected] of [
    [{ code: 61, now: 8 }, "rain"],
    [{ code: 3, now: 2 }, "cold"],
    [{ code: 0, now: 16 }, "sunny"],
    [{ code: 85, now: 0 }, "cold"],
    [{ code: 95, now: 14 }, "rain"],
  ]) {
    d.pet.update({ days: [], weather });
    assert.equal(d.home.dataset.pose, expected);
  }
  d.pet.update({ days: [], weather: { code: 61, word: "дождь", now: 10, hours: [{ code: 3, deg: 10 }] } });
  assert.equal(d.home.dataset.pose, "idle");
});

test("counts actual lessons, excludes free periods and updates as lessons finish", () => {
  const d = dashboard();
  const data = { days: [{ lessons: [
    { subject: "Physics", time: "08:00", end: "09:00" },
    { subject: null, time: "09:00", end: "10:00" },
    { subject: "Maths", time: "10:00", end: "11:00" },
    { subject: "Biology", time: "12:00", end: "13:00" },
  ] }] };
  d.pet.update(data);
  assert.match(d.lessons.textContent, /осталось 2 из 3/);
  d.setMinute(660);
  d.pet.update(data);
  assert.match(d.lessons.textContent, /осталось 1 из 3/);
});

test("a heavy checklist gets a calmer working pose and responds to completion", () => {
  const d = dashboard();
  d.pet.update({ days: [{ lessons: [] }], weather: { code: 0, now: 18 } });
  d.pet.setWorkload({ total: 4, open: 4 });
  assert.equal(d.home.dataset.pose, "notes");
  assert.match(d.caption.textContent, /без спешки/);
  assert.match(d.tasks.textContent, /4 дела/);
  d.pet.setWorkload({ total: 4, open: 0 });
  assert.equal(d.home.dataset.pose, "tea");
  assert.match(d.tasks.textContent, /Дела в списке закрыты/);
  assert.match(d.caption.textContent, /уроки закончились/);
});

test("missing data does not become a claim that all work and lessons are finished", () => {
  const d = dashboard();
  d.pet.update({ days: [], weather: null, failed: ["Gmail"] });
  d.pet.setWorkload({ total: 0, open: 0 });
  assert.doesNotMatch(d.summary.textContent, /без уроков|осталось 0|закрыты/);
  assert.match(d.summary.textContent, /Данные неполные/);
  assert.equal(d.home.dataset.pose, "idle");
});

test("nearby lessons and journeys take priority over weather and workload", () => {
  const d = dashboard();
  const data = { days: [{ lessons: [{ subject: "Maths", time: "10:10", end: "11:00" }] }], weather: { code: 61, now: 3 } };
  d.pet.setWorkload({ total: 5, open: 5 });
  d.pet.update(data);
  assert.equal(d.home.dataset.pose, "lesson-soon");
  d.pet.update({ ...data, trip: { day: "Сегодня", time: "10:30" } });
  assert.equal(d.home.dataset.pose, "travel");
  d.pet.setBusy("chat", true);
  assert.equal(d.home.dataset.pose, "thinking");
});
