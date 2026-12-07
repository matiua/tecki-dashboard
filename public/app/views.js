"use strict";
// Shared state and the reading views Неделя and Почта; Сегодня lives in today.js.

const SHOWN_PER_GROUP = 5;
const PRIORITY_ORDER = { urgent: 0, soon: 1, fyi: 2, noise: 3 };
const PRIORITY_LABEL = { urgent: "срочно", soon: "на неделе" };
const MAIL_KIND_3D = { assignment: "s_form", announcement: "x_announce", letter: "x_mail", shared: "s_form", system: "s_event", personal: "x_mail" };
const SOON_SHOWN = 3;

const COUNT_MAX = 180; // the countdown shows when the next thing is at most this many minutes away
const state = { data: null, priority: {}, picked: 0, loadedAt: Date.now(), done: new Set(), snoozed: new Set(), weekDone: 0 };

/* ---------- time ---------- */

/** Minutes since midnight in the dashboard's time zone: the server's minute at load plus the time spent on the page. */
function nowMinute() {
  const r = state.data && state.data.ruler;
  const passed = Math.floor((Date.now() - state.loadedAt) / 60000);
  if (r) return r.now + passed;
  const d = new Date();
  return d.getHours() * 60 + d.getMinutes();
}

/* ---------- Сегодня: the ticket ---------- */

/** Lessons and timed events of a day as one list sorted by start. */
function dayItems(day) {
  const items = day.lessons.map((l) => ({
    start: minutes(l.time), end: minutes(l.end), time: l.time, endTime: l.end,
    title: l.subject || "Окно", place: l.room, free: !l.subject, kind: "lesson",
  }));
  day.events.filter((e) => e.time).forEach((e) => {
    const start = minutes(e.time);
    items.push({ start, end: start, time: e.time, title: e.title, kind: "event" });
  });
  return items.sort((a, b) => a.start - b.start);
}

/** 660 -> "11:00" */
function clockOf(min) {
  return String(Math.floor(min / 60)).padStart(2, "0") + ":" + String(min % 60).padStart(2, "0");
}

/** 12 -> ["12", "мин"], 80 -> ["1:20", "ч"] */
function countParts(n) {
  if (n < 60) return [String(n), "мин"];
  return [Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0"), "ч"];
}

function at(item, approx) {
  const mark = approx && item.kind === "lesson" ? "≈" : "";
  return ["в " + mark + item.time, item.place].filter(Boolean).join(", ");
}

function ticket(data) {
  const day = data.days && data.days[0];
  const approx = data.school_day && data.school_day.approx;
  const now = nowMinute();
  if (!day) return { label: "Сегодня", title: data.weekday || "" };
  const items = dayItems(day);
  const real = items.filter((i) => !i.free);
  const current = items.find((i) => i.kind === "lesson" && i.start <= now && now < i.end);
  const upcoming = real.filter((i) => i.start > now);
  const [next, after] = upcoming;
  const then = (item) => (item ? "Потом " + item.title + " " + at(item, approx) : "");

  if (current && !current.free) {
    return {
      label: "Сейчас",
      title: current.title,
      meta: [current.place, "до " + (approx ? "≈" : "") + current.endTime].filter(Boolean).join(", "),
      done: (now - current.start) / (current.end - current.start),
      count: { n: current.end - now, caption: "до конца" },
      then: then(next),
    };
  }
  const pause = ((data.school_day && data.school_day.breaks) || []).find((b) => b.start <= now && now < b.end);
  if (!current && pause) {
    return {
      label: pause.title + " до " + clockOf(pause.end),
      title: next ? next.title : "Свободно",
      meta: next ? at(next, approx) : "",
      done: (now - pause.start) / (pause.end - pause.start),
      count: next ? { n: next.start - now, caption: "до урока" } : { n: pause.end - now, caption: "осталось" },
      then: then(after),
    };
  }
  if (current && current.free) {
    return {
      label: "Окно до " + current.endTime,
      title: next ? next.title : "Свободно",
      meta: next ? at(next, approx) : "",
      done: (now - current.start) / (current.end - current.start),
      count: next ? { n: next.start - now, caption: "до урока" } : { n: current.end - now, caption: "окно ещё" },
      then: then(after),
    };
  }
  if (next) {
    const wait = next.start - now;
    const first = !items.some((i) => i.start < now) && next.kind === "lesson";
    return {
      label: first ? "Первый урок" : "Дальше",
      title: next.title,
      meta: at(next, approx),
      count: wait <= COUNT_MAX ? { n: wait, caption: "до начала" } : undefined,
      then: then(after),
    };
  }
  if (day.lessons.some((l) => l.subject)) {
    return { label: "Уроки закончились", title: "Вечер свободен", meta: tomorrowLine(data) };
  }
  return { label: "Сегодня", title: day.sub, meta: tomorrowLine(data) };
}

function tomorrowLine(data) {
  const t = data.days && data.days[1];
  if (!t) return "";
  const first = t.lessons.find((l) => l.subject);
  return first ? "Завтра первый " + first.subject + " в " + first.time : "Завтра: " + t.sub.toLowerCase();
}

/* ---------- Сегодня: the friend's line ---------- */

function hello() {
  const h = Math.floor(nowMinute() / 60);
  if (h < 5) return "Поздно уже.";
  if (h < 11) return "Доброе утро.";
  if (h < 17) return "Привет.";
  return "Добрый вечер.";
}

/** A short line made by rules, used until (or instead of) the AI brief. */
function ruleLine(data) {
  const s = data.stats;
  const parts = [];
  if (s.assignments) parts.push(s.assignments + " " + plural(s.assignments, "новое задание", "новых задания", "новых заданий"));
  const urgent = (data.deadlines || []).filter((d) => d.urgency !== "later").length;
  if (urgent) parts.push(urgent + " " + plural(urgent, "дедлайн", "дедлайна", "дедлайнов") + " на носу");
  if (!parts.length) return hello() + " Ничего не горит.";
  return hello() + " У тебя " + parts.join(" и ") + ".";
}

function setSay(text, pending) {
  const node = $("say");
  node.textContent = pending ? "" : text;
  node.hidden = !pending && !text;
  node.classList.toggle("is-pending", Boolean(pending));
  companion.setBusy("brief", pending);
}

/* ---------- Сегодня: trip, checklist, deadlines ---------- */

function doneKey(date) {
  return "pd:done:" + date;
}

function loadDone(date) {
  try {
    return new Set(JSON.parse(localStorage.getItem(doneKey(date)) || "[]"));
  } catch (_) {
    return new Set();
  }
}

function saveDone(date, done) {
  try {
    localStorage.setItem(doneKey(date), JSON.stringify([...done]));
  } catch (_) {
    /* storage can be off in some webviews: ticks then last for this visit only */
  }
}

/** Ticks live in the bot's memory (so it stops reminding), with this phone's copy as a fallback. */
function doneKeyOf(text) {
  return text.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
}

function isDone(text, local) {
  return state.done.has(doneKeyOf(text)) || local.has(text);
}

async function sendTick(text, on) {
  const resp = await post({ mode: "tick", text, done: on });
  if (!resp.ok) throw new Error("tick " + resp.status);
  const body = await resp.json();
  state.done = new Set((body.done || []).map(doneKeyOf));
  if (typeof body.week_done === "number") state.weekDone = body.week_done;
}

function deadlineRow(d) {
  const li = el("li");
  const linked = typeof d.url === "string" && /^https:\/\/classroom\.google\.com\//.test(d.url);
  const title = el(linked ? "a" : "span", "what", d.title);
  if (linked) {
    title.href = d.url;
    title.target = "_blank";
    title.rel = "noopener noreferrer";
  }
  li.append(el("span", "when " + d.urgency, d.when), title);
  return li;
}

/** A deadline marked «сдал»: kept in the bot's memory as a done note, so it stops reminding too. */
function handInText(d) {
  return "Сдал: " + d.title;
}

function handedIn(d) {
  return state.done.has(doneKeyOf(handInText(d)));
}

function handInRow(d, done) {
  const li = withIcon3d(deadlineRow(d), d.title);
  li.classList.toggle("is-handed", done);
  const btn = el("button", "hand-in");
  btn.type = "button";
  btn.setAttribute("aria-pressed", String(done));
  btn.setAttribute("aria-label", (done ? "Вернуть: " : "Сдал: ") + d.title);
  btn.append(icon("check"));
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    haptic(done ? "tap" : "done");
    try {
      await sendTick(handInText(d), !done);
      renderWeek(state.data);
      renderSoon(state.data.deadlines);
      if (!done) toast("Отметил: " + d.title);
    } catch (_) {
      btn.disabled = false;
      toast("Не сохранилось. Попробуй ещё раз.");
    }
  });
  li.append(btn);
  return li;
}

function renderSoon(deadlines) {
  const list = $("soon");
  const near = (deadlines || []).filter((d) => d.urgency !== "later" && !handedIn(d)).slice(0, SOON_SHOWN);
  list.replaceChildren(...near.map(deadlineRow));
}

/* ---------- a day's plan, used by Сегодня and Неделя ---------- */

function planRow(item, now, approx) {
  const li = el("li", item.kind === "event" ? "is-event" : item.free ? "is-free" : "is-lesson");
  if (now !== null) {
    const end = item.kind === "event" ? item.start + 1 : item.end;
    if (end <= now) li.classList.add("is-past");
    else if (item.kind === "lesson" && item.start <= now) li.classList.add("is-now");
  }
  const time = el("span", "plan-time", (approx && item.kind === "lesson" ? "≈" : "") + item.time);
  if (item.kind === "lesson") time.append(el("span", "plan-end", item.endTime));
  const badge = el("span", "plan-icon");
  if (item.free) badge.append(icon("coffee-cup"));
  else {
    badge.classList.add("is-3d");
    badge.append(img3d(icon3dFor(item.title), 34));
  }
  const body = el("span", "plan-body");
  body.append(el("span", "plan-name", item.free ? "Окно" : item.title));
  if (item.place) body.append(el("span", "plan-meta", item.place));
  li.append(time, badge, body);
  return li;
}

function renderPlan(holder, day, now, approx) {
  holder.replaceChildren();
  const allday = day.events.filter((e) => !e.time);
  if (allday.length) {
    const chips = el("div", "allday");
    allday.forEach((e) => chips.append(el("span", "", e.title)));
    holder.append(chips);
  }
  const items = dayItems(day);
  if (!items.length) {
    holder.append(el("p", "empty", allday.length ? "Больше ничего." : "Ни уроков, ни событий."));
    return;
  }
  const list = el("ol", "plan");
  items.forEach((item) => list.append(planRow(item, now, approx)));
  holder.append(list);
  if (approx && day.lessons.length) holder.append(el("p", "plan-note", "≈ время уроков пока примерное"));
}

/* ---------- Неделя ---------- */

function renderStrip(days, deadlines) {
  const strip = $("strip");
  strip.replaceChildren();
  days.forEach((d, i) => {
    const btn = el("button", "day-btn" + (d.lessons.some((l) => l.subject) ? "" : " is-off"));
    btn.type = "button";
    btn.setAttribute("role", "tab");
    btn.setAttribute("aria-selected", String(i === state.picked));
    btn.id = "week-tab-" + i;
    btn.setAttribute("aria-controls", "week-day");
    const due = deadlines.some((entry) => entry.iso === d.iso && !handedIn(entry));
    btn.setAttribute("aria-label", due ? d.label + ", есть сроки сдачи" : d.label);
    btn.tabIndex = i === state.picked ? 0 : -1;
    const dots = el("span", "dots");
    if (d.lessons.some((l) => l.subject)) dots.append(el("i"));
    if (d.events.length && !due) dots.append(el("i", "ev"));
    if (due) dots.append(el("i", "due"));
    btn.append(el("span", "", i === 0 ? "сег" : d.short), el("b", "", String(d.num)), dots);
    btn.addEventListener("click", () => pickDay(i, true));
    btn.addEventListener("keydown", (ev) => {
      const step = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
      if (!step) return;
      ev.preventDefault();
      pickDay((i + step + days.length) % days.length, true);
    });
    strip.append(btn);
  });
}

function pickDay(i, focus) {
  const data = state.data;
  if (!data?.days?.[i]) return;
  state.picked = i;
  const deadlines = data.deadlines || [];
  renderStrip(data.days, deadlines);
  $("week-day").setAttribute("aria-labelledby", "week-tab-" + i);
  if (focus) $("strip").children[i].focus();
  const day = data.days[i];
  $("pick-label").textContent = i === 0 ? "Сегодня" : i === 1 ? "Завтра, " + day.label.toLowerCase() : day.label;
  $("pick-sub").textContent = day.sub + (day.week ? ", неделя " + day.week : "");
  const due = deadlines.filter((entry) => entry.iso === day.iso);
  const dueTitles = new Set(due.map((entry) => entry.title));
  const schedule = { ...day, events: day.events.filter((event) => event.time || !dueTitles.has(event.title)) };
  renderPlan($("pick-plan"), schedule, i === 0 ? nowMinute() : null, data.school_day && data.school_day.approx);
  renderDeadlineList($("day-deadlines"), data.deadlines === null ? null : due, "В этот день сдавать нечего.");
  haptic();
}

const SWIPE_MIN = 50; // px sideways before a swipe on the day card changes the day

/** Swipe the day card left or right to move to the next or previous day. */
function bindDaySwipe() {
  const card = document.querySelector("#view-week .day-card");
  if (!card) return;
  let x0 = null;
  let y0 = 0;
  card.addEventListener("touchstart", (ev) => { x0 = ev.touches[0].clientX; y0 = ev.touches[0].clientY; }, { passive: true });
  card.addEventListener("touchend", (ev) => {
    if (x0 === null) return;
    const dx = ev.changedTouches[0].clientX - x0;
    const dy = ev.changedTouches[0].clientY - y0;
    x0 = null;
    const days = state.data && state.data.days;
    if (!days || Math.abs(dx) < SWIPE_MIN || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    const next = state.picked + (dx < 0 ? 1 : -1);
    if (next < 0 || next >= days.length) return;
    card.classList.remove("swipe-l", "swipe-r");
    void card.offsetWidth;
    card.classList.add(dx < 0 ? "swipe-l" : "swipe-r");
    pickDay(next);
  }, { passive: true });
}
bindDaySwipe();

function renderDeadlineList(list, deadlines, empty) {
  if (deadlines === null) list.replaceChildren(el("li", "empty", "Календарь не открылся."));
  else if (!deadlines.length) list.replaceChildren(el("li", "empty", empty));
  else {
    const rows = deadlines.map((d) => [d, handedIn(d)]);
    rows.sort((a, b) => Number(a[1]) - Number(b[1]));
    list.replaceChildren(...rows.map(([d, done]) => handInRow(d, done)));
  }
}

function renderWeek(data) {
  if (!data.days?.length) return;
  pickDay(Math.min(state.picked, data.days.length - 1));
  renderDeadlineList($("deadlines"), data.deadlines, "Сдавать пока нечего.");
  const last = data.days[data.days.length - 1].iso;
  const later = (data.events || []).filter((e) => e.iso > last).slice(0, 8);
  $("later-block").hidden = !later.length;
  $("later").replaceChildren(...later.map((e) => {
    const li = el("li");
    li.append(el("span", "when", e.day), el("span", "what", e.title + (e.time !== "весь день" ? ", " + e.time : "")));
    return withIcon3d(li, e.title);
  }));
}

/** Week lists: a 3D subject icon in front of the row. */
function withIcon3d(li, title) {
  li.classList.add("has-ico");
  li.prepend(img3d(icon3dFor(title), 30, "row-ico"));
  return li;
}

/** An empty list: Tecki in a matching pose and one line of text. */
function emptyState(tag, text, pose) {
  const node = el(tag, "empty empty-tecki");
  const art = img3d("/app/mascot/" + pose + "-still.webp", 72, "empty-art");
  node.append(art, el("span", "", text));
  return node;
}

/* ---------- Почта ---------- */

const AVATAR_HUES = [211, 145, 28, 280, 340, 190, 48];

/** A round initial for the sender, like iOS Mail; the colour stays the same for the same sender. */
function avatar(who) {
  const name = (who || "").replace(/^(mr|mrs|ms|miss|dr)\.?\s+/i, "").trim();
  const node = el("span", "av", (name[0] || "?").toUpperCase());
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  node.style.setProperty("--av-h", String(AVATAR_HUES[hash % AVATAR_HUES.length]));
  node.setAttribute("aria-hidden", "true");
  return node;
}

const LETTER_DATE = { weekday: "short", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" };

let letterRequest = 0;
let mailScroll = 0;
let letterTrigger;

function showLetter(on) {
  if (!on) letterRequest += 1;
  document.body.classList.toggle("is-report", on);
  $("letter").hidden = !on;
  if (tg && tg.BackButton) on ? tg.BackButton.show() : tg.BackButton.hide();
  if (on) window.scrollTo(0, 0);
}

function closeLetter() {
  if ($("letter").hidden) return;
  showLetter(false);
  window.scrollTo(0, mailScroll);
  if (letterTrigger?.isConnected) letterTrigger.focus({ preventScroll: true });
}

/** The whole letter, read-only: plain masked text from the server, put in with textContent. */
async function openLetter({ acct, id, title, url }, trigger) {
  if ($("letter").hidden) mailScroll = window.scrollY;
  letterTrigger = trigger;
  const request = ++letterRequest;
  $("letter-subject").textContent = title;
  $("letter-from").textContent = "";
  $("letter-date").textContent = "";
  $("letter-body").replaceChildren(el("p", "empty", "Открываю письмо…"));
  const gmail = $("letter-gmail");
  const safe = typeof url === "string" && /^https:\/\/mail\.google\.com\/mail\//.test(url);
  gmail.hidden = !safe;
  if (safe) gmail.href = url;
  showLetter(true);
  haptic("tap");
  try {
    const resp = await post({ mode: "letter", acct, id });
    if (resp.status === 403) throw new Error("closed");
    if (!resp.ok) throw new Error("status " + resp.status);
    const l = (await resp.json()).letter;
    if (request !== letterRequest) return;
    $("letter-subject").textContent = l.subject || title;
    $("letter-from").textContent = l.from || "";
    const date = l.date ? new Date(l.date) : null;
    $("letter-date").textContent = date && !isNaN(date) ? date.toLocaleString("ru-RU", LETTER_DATE) : "";
    const paras = (l.text || "").split(/\n{2,}/).filter((p) => p.trim());
    $("letter-body").replaceChildren(...(paras.length ? paras.map((p) => el("p", "", p.trim())) : [el("p", "empty", "В письме нет текста.")]));
  } catch (err) {
    if (request !== letterRequest) return;
    $("letter-body").replaceChildren(el("p", "empty", err.message === "closed"
      ? "Это письмо закрыто." : "Письмо не открылось. Попробуй ещё раз или открой в Gmail."));
  }
}

function setupLetter() {
  $("letter-back").addEventListener("click", closeLetter);
  if (tg && tg.BackButton) tg.BackButton.onClick(closeLetter);
  $("letter-gmail").addEventListener("click", (event) => {
    if (!tg || !tg.openLink) return;
    event.preventDefault();
    openLink($("letter-gmail").href);
  });
}
setupLetter();

function mailRow({ title, meta, snippet, side, id, url, who, acct }) {
  const level = (id && state.priority[id]) || "fyi";
  const r = el("div", "row has-av p-" + level);
  if (acct && id) {
    r.classList.add("is-openable");
    r.tabIndex = 0;
    r.setAttribute("role", "button");
    r.setAttribute("aria-label", "Открыть письмо: " + title);
    const open = (ev) => {
      if (ev.target.closest("a")) return;
      openLetter({ acct, id, title, url }, r);
    };
    r.addEventListener("click", open);
    r.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(ev); } });
  }
  r.append(avatar(who || meta));
  r.dataset.rank = String(PRIORITY_ORDER[level]);
  const top = el("div", "row-top");
  const head = el("div", "row-title", title);
  if (PRIORITY_LABEL[level]) head.prepend(el("span", "flag", PRIORITY_LABEL[level]));
  top.append(head);
  if (side) top.append(el("div", "row-side", side));
  r.append(top);
  if (meta) r.append(el("div", "row-meta", meta));
  if (snippet) r.append(el("div", "row-snippet", snippet));
  if (!(acct && id) && typeof url === "string" && /^https:\/\/mail\.google\.com\/mail\//.test(url)) {
    const original = el("a", "mail-original", "Открыть письмо в Gmail");
    original.href = url;
    original.target = "_blank";
    original.rel = "noopener noreferrer";
    original.setAttribute("aria-label", "Открыть в Gmail: " + title);
    original.addEventListener("click", (event) => {
      if (!tg || !tg.openLink || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      openLink(url);
    });
    r.append(original);
  }
  return r;
}

function mailGroup(kind, label, unsorted) {
  const rows = unsorted
    .map((r, i) => [r, i])
    .sort((a, b) => Number(a[0].dataset.rank) - Number(b[0].dataset.rank) || a[1] - b[1])
    .map((pair) => pair[0]);
  const g = el("section", "group");
  const head = el("h2", "group-head");
  head.append(img3d(ICON3D_DIR + (MAIL_KIND_3D[kind] || "x_mail") + ".webp", 30, "group-ico"), document.createTextNode(label + " "), el("span", "count", String(rows.length)));
  g.append(head, ...rows.slice(0, SHOWN_PER_GROUP));
  const rest = rows.slice(SHOWN_PER_GROUP);
  if (rest.length) {
    const more = el("button", "chip more", "Ещё " + rest.length);
    more.type = "button";
    more.addEventListener("click", () => {
      more.replaceWith(...rest);
      haptic();
    });
    g.append(more);
  }
  return g;
}

function renderMail(data) {
  const school = $("mail-school");
  school.replaceChildren();
  if (data.school === null) school.append(el("p", "empty", "Школьная почта не открылась. Обнови через минуту."));
  else if (!data.school.length) school.append(emptyState("p", "В школьной почте за сутки тихо.", "tea"));
  else data.school.forEach((g) => school.append(mailGroup(g.kind, g.label, g.items.map((m) =>
    mailRow({ title: m.title, meta: [m.course, m.who].filter(Boolean).join(", "), snippet: m.snippet, side: m.time, id: m.id, url: m.url, who: m.who, acct: m.acct })))));

  const personal = $("mail-personal");
  personal.replaceChildren();
  const p = data.personal;
  if (p === null) {
    personal.append(el("p", "empty", "Личная почта не открылась. Обнови через минуту."));
  } else {
    const rows = p.items.map((m) => mailRow({ title: m.title, meta: m.who, snippet: m.snippet, side: m.time, id: m.id, url: m.url, who: m.who, acct: m.acct }));
    personal.append(rows.length ? mailGroup("personal", "Важное", rows) : emptyState("p", "Ничего важного в личной почте.", "tea"));
    if (p.counts.length) personal.append(el("p", "counts", "Остальное за сутки: " + p.counts.map((c) => c.label + " " + c.n).join(", ") + "."));
  }
  $("n-school").textContent = data.stats.school ? String(data.stats.school) : "";
  $("n-personal").textContent = data.stats.personal ? String(data.stats.personal) : "";
  const urgent = Object.values(state.priority).includes("urgent");
  $("mail-dot").hidden = !urgent;
}

function setupMail() {
  const segs = ["school", "personal"];
  segs.forEach((name, i) => {
    const btn = $("seg-" + name);
    const select = (focus) => {
      segs.forEach((other) => {
        const on = other === name;
        $("seg-" + other).setAttribute("aria-selected", String(on));
        $("seg-" + other).tabIndex = on ? 0 : -1;
        $("mail-" + other).hidden = !on;
      });
      if (focus) btn.focus();
      haptic();
    };
    btn.addEventListener("click", () => select(false));
    btn.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") return;
      ev.preventDefault();
      $("seg-" + segs[(i + 1) % 2]).click();
      $("seg-" + segs[(i + 1) % 2]).focus();
    });
  });
}
