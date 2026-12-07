"use strict";
// Сегодня: the sky, the moment card (morning / day / evening), hourly weather, mail line, rings and «Не забыть».

const EVENING_FROM = 17 * 60;
const AFTER_SCHOOL = 15 * 60; // with nothing left on the day, the evening card shows from here
const NIGHT_UNTIL = 4 * 60;
const MORNING_NO_LESSONS = 10 * 60;
const WET_SHOWN = 40; // % rain chance printed under an hour
const SWIPE_AT = 70;
const SWIPE_MAX = 130;
const SWIPE_START = 8;
const SETTLE_MS = 650;
const OUT_MS = 320;
const LESSON_C = 213.6; // ring around the lesson icon, r = 34
const LINE_GAP = 20; // an event closer than this to another item stays off the day line, its icon would overlap
const DAY_MIN = 24 * 60;
const FRIDAY_END = 16 * 60; // when no Friday lessons are known
const GENITIVE = {
  понедельник: "понедельника", вторник: "вторника", среда: "среды", четверг: "четверга",
  пятница: "пятницы", суббота: "субботы", воскресенье: "воскресенья",
};
const TAKE_ICON = { umbrella: "f-umb", kit: "f-ball", form: "f-doc" };

/* ---------- small helpers ---------- */

function symbol(cls, id) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", cls);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", "#" + id);
  svg.append(use);
  return svg;
}

/** Filled weather symbol for a WMO code. */
function wxSymbol(code, night) {
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "f-snow";
  if (code >= 51) return "f-rain";
  if (code <= 1) return night ? "f-moon" : "f-sun";
  return "f-cloud";
}

function clockText(min) {
  const m = ((min % DAY_MIN) + DAY_MIN) % DAY_MIN;
  return String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
}

function cap(text) {
  return text ? text[0].toUpperCase() + text.slice(1) : "";
}

function dash(node, length, part) {
  const p = Math.max(0, Math.min(1, part || 0));
  requestAnimationFrame(() => node.style.setProperty("stroke-dasharray", (length * p).toFixed(1) + " 400"));
}

/* ---------- which part of the day ---------- */

function momentOf(data) {
  const now = nowMinute();
  const day = data.days && data.days[0];
  const items = day ? dayItems(day).filter((i) => !i.free) : [];
  const lessons = items.filter((i) => i.kind === "lesson");
  if (now < NIGHT_UNTIL || now >= EVENING_FROM) return "evening";
  if (lessons.length ? now < lessons[0].start : now < MORNING_NO_LESSONS) return "morning";
  const left = items.some((i) => (i.kind === "lesson" ? i.end : i.start) > now);
  return !left && now >= AFTER_SCHOOL ? "evening" : "day";
}

function skyOf(data, moment) {
  const w = data.weather;
  if (moment === "evening" || (moment === "day" && w && w.night)) return "night";
  const code = w ? w.code : 3;
  const kind = code >= 51 ? "rain" : code <= 1 ? "sun" : "cloud";
  return moment === "morning" && kind !== "sun" ? "dawn" : kind;
}

function renderSky(data, moment) {
  const sky = skyOf(data, moment);
  if (document.documentElement.dataset.sky === sky) return;
  document.documentElement.dataset.sky = sky;
  applyTheme(); // the Telegram header takes the new sky's colour
}

/* ---------- header ---------- */

function renderHead(data, moment) {
  const day = data.days && data.days[0];
  const weekday = (data.weekday || "").toLowerCase();
  $("greeting").textContent =
    moment === "morning" ? "Доброе утро, " + weekday
      : moment === "evening" ? "Вечер " + (GENITIVE[weekday] || weekday)
        : cap(weekday) + ", " + (data.day || "");
  $("clock").textContent = clockText(nowMinute()) + (day && day.week ? ", неделя " + day.week : "");
  const w = data.weather;
  $("wx").hidden = !w;
  $("wx-img").hidden = true;
  if (!w) {
    $("temp").textContent = "";
    return;
  }
  const t = w.now === null || w.now === undefined ? w.high : w.now;
  $("temp").textContent = deg(t) + "°";
  const night = moment === "evening" || w.night;
  $("wx-use").setAttribute("href", "#" + wxSymbol(w.code, night));
  const big = weather3d(w.code, night);
  if ($("wx-img").getAttribute("src") !== big) $("wx-img").src = big;
  $("wx-img").hidden = false;
  if ($("wardrobe-wx").getAttribute("src") !== big) $("wardrobe-wx").src = big;
  $("wx-word").textContent = cap(w.word);
  $("wx-range").textContent = deg(w.high) + "° / " + deg(w.low) + "°";
  $("temp").setAttribute("aria-label", "Сейчас " + deg(t) + "°, " + w.word + ", днём до " + deg(w.high) + "°");
}

/* ---------- the moment card ---------- */

let lastCount = "";

function setCount(num, caption, ringPart) {
  const box = $("count");
  box.hidden = num === null;
  if (num === null) return;
  const node = $("count-num");
  if (node.textContent !== num) {
    node.textContent = num;
    if (lastCount) node.className = "flip " + (node.classList.contains("fa") ? "fb" : "fa");
    lastCount = num;
  }
  $("count-cap").textContent = caption;
  const ring = $("lesson-ring");
  ring.toggleAttribute("hidden", ringPart === undefined); // an SVG element has no .hidden property
  if (ringPart !== undefined) dash($("lesson-arc"), LESSON_C, Math.max(0.02, ringPart));
}

function setFoot(text, iconId, src) {
  const foot = $("moment-then");
  foot.hidden = !text;
  foot.replaceChildren();
  if (!text) return;
  if (src) foot.append(img3d(src, 26));
  else if (iconId) foot.append(symbol("s", iconId));
  foot.append(document.createTextNode(text));
}

function setBoard(trip) {
  const ok = trip && /^https:\/\/www\.nationalrail\.co\.uk\//.test(trip.board || "");
  $("trip-board").hidden = !ok;
  $("trip-board").onclick = ok ? () => openLink(trip.board) : null;
}

function setIco(title) {
  const src = icon3dFor(title);
  if ($("moment-img").getAttribute("src") !== src) $("moment-img").src = src;
}

/** The day as a line of subject icons: done ones faded, the current one ringed. */
const LINE_ROOM = 0.085; // share of the line one icon needs; closer neighbours become small dots

/** Which positions (0..1) get an icon: the live lesson first, then left to right with room between. */
function iconRoom(parts, liveIndex) {
  const kept = parts.map(() => false);
  const taken = [];
  const fits = (p) => taken.every((t) => Math.abs(t - p) >= LINE_ROOM);
  if (liveIndex >= 0) { kept[liveIndex] = true; taken.push(parts[liveIndex]); }
  parts.forEach((p, n) => {
    if (!kept[n] && fits(p)) { kept[n] = true; taken.push(p); }
  });
  return kept;
}

function renderLine(data) {
  const box = $("moment-line");
  const day = data.days && data.days[0];
  const items = day ? dayItems(day).filter((i) => !i.free) : [];
  const shown = items.filter((i) => i.kind === "lesson"
    || !items.some((o) => o !== i && Math.abs(o.start - i.start) < LINE_GAP));
  box.hidden = shown.length < 2;
  if (box.hidden) return;
  const from = shown[0].start;
  const to = Math.max(...shown.map((i) => (i.kind === "lesson" ? i.end : i.start)));
  const span = Math.max(1, to - from);
  const now = nowMinute();
  const part = (m) => Math.max(0, Math.min(1, (m - from) / span));
  $("line-fill").style.transform = "scaleX(" + part(now).toFixed(3) + ")";
  const isLive = (i) => i.kind === "lesson" && i.start <= now && now < i.end;
  const roomy = iconRoom(shown.map((i) => part(i.start)), shown.findIndex(isLive));
  $("line-icons").replaceChildren(...shown.map((i, n) => {
    const end = i.kind === "lesson" ? i.end : i.start + 1;
    const live = isLive(i);
    const dot = el("span", "line-dot" + (live ? " is-now" : end <= now ? " is-past" : "") + (roomy[n] ? "" : " is-pip"));
    dot.style.left = (part(i.start) * 100).toFixed(1) + "%";
    if (roomy[n]) dot.append(icon(i.kind === "lesson" ? subjectIcon(i.title) : eventIcon(i.title)));
    dot.title = i.time + " " + i.title;
    return dot;
  }));
  $("line-from").textContent = shown[0].time;
  $("line-to").textContent = clockText(to);
  box.setAttribute("aria-label", "День с " + shown[0].time + " до " + clockText(to));
}

function setHead(label, iconId) {
  $("moment-label").textContent = label;
  $("moment-icon").setAttribute("href", "#" + iconId);
}

function renderTake(take) {
  const box = $("take");
  box.hidden = !take.length;
  box.replaceChildren(...take.map((t) => {
    const chip = el("span", "lg take-item");
    chip.title = t.why || "";
    chip.append(symbol("s", TAKE_ICON[t.kind] || "f-bag"), document.createTextNode(t.text));
    return chip;
  }));
}

function morningCard(data) {
  const day = data.days && data.days[0];
  const approx = data.school_day && data.school_day.approx;
  const take = data.take || [];
  setHead(take.length ? "Что взять с собой" : "Утро", take.length ? "f-bag" : "f-clock");
  renderTake(take);
  const first = day ? dayItems(day).find((i) => !i.free && i.start >= nowMinute()) : null;
  setIco(first ? first.title : "");
  if (!first) {
    $("moment-title").textContent = day ? day.sub : "Сегодня";
    $("moment-meta").textContent = tomorrowLine(data);
    setCount(null);
    return;
  }
  $("moment-title").textContent = first.title;
  $("moment-meta").textContent = [(approx && first.kind === "lesson" ? "≈" : "") + first.time, first.place].filter(Boolean).join(", ");
  const wait = first.start - nowMinute();
  setCount(wait <= COUNT_MAX ? countParts(wait)[0] : first.time, wait <= COUNT_MAX ? (first.kind === "lesson" ? "до урока" : "до начала") : "начало");
}

function dayCard(data) {
  const t = ticket(data);
  setHead(t.label, "f-clock");
  renderTake([]);
  $("moment-title").textContent = t.title || "";
  $("moment-meta").textContent = t.meta || "";
  setIco(t.title);
  renderLine(data);
  if (t.count) {
    const [num, unit] = countParts(Math.max(0, t.count.n));
    setCount(num, (unit === "ч" ? "ч " : "мин ") + t.count.caption, t.done);
  } else setCount(null);
  setFoot(t.then || "", "", t.then ? icon3dFor(t.then.replace(/^Потом /, "")) : "");
}

function eveningCard(data) {
  const tomorrow = data.days && data.days[1];
  const trip = data.trip;
  const tripTomorrow = trip && trip.day === "Завтра";
  renderTake(data.take_tomorrow || []);
  setHead("На завтра", tripTomorrow ? "f-tram" : "f-cal");
  if (tripTomorrow) {
    $("moment-title").textContent = trip.title;
    setIco("");
    $("moment-meta").textContent = "Поезд, " + (tomorrow ? tomorrow.label.split(",")[0].toLowerCase() : "завтра");
    setCount(trip.time, "отправление");
  } else {
    const first = tomorrow && tomorrow.lessons.find((l) => l.subject);
    $("moment-title").textContent = first ? first.subject : tomorrow ? tomorrow.sub : "Завтра";
    setIco(first ? first.subject : "");
    $("moment-meta").textContent = first ? ["первый урок", first.room].filter(Boolean).join(", ") : "";
    setCount(first ? first.time : null, "начало");
  }
  const due = (data.deadlines || []).find((d) => d.when === "завтра");
  setFoot(due ? due.title + " завтра" : "", "f-flag");
}

function renderMoment(data, moment) {
  const card = $("moment");
  card.classList.toggle("is-morning", moment === "morning");
  card.classList.toggle("is-evening", moment === "evening");
  setFoot("", "");
  $("moment-line").hidden = true;
  if (moment === "morning") morningCard(data);
  else if (moment === "evening") eveningCard(data);
  else dayCard(data);
  const trip = data.trip;
  setBoard(trip && (trip.day === "Сегодня" || moment === "evening") ? trip : null);
}

/* ---------- hourly weather ---------- */

function renderHours(data, moment) {
  const w = data.weather;
  const hours = (w && w.hours) || [];
  $("hours-card").hidden = !hours.length;
  if (!hours.length) return;
  if (moment === "evening" && w.tonight) {
    $("tip").textContent = "Ночью до " + deg(w.tonight.low) + "°, " + (w.tonight.rain >= 50 ? "будет дождь" : "без дождя");
    $("tip-use").setAttribute("href", "#f-moon");
  } else {
    $("tip").textContent = w.tip || cap(w.word);
    $("tip-use").setAttribute("href", "#" + (/^Дождь/.test(w.tip || "") ? "f-umb" : /^Ветер/.test(w.tip || "") ? "f-wind" : wxSymbol(w.code, false)));
  }
  $("hours").replaceChildren(...hours.map((h) => {
    const li = el("li");
    const weather = {
      "f-sun": "sun-light", "f-moon": "half-moon", "f-snow": "snow", "f-rain": "rain", "f-cloud": "cloud",
    }[wxSymbol(h.code, h.night)];
    li.append(el("span", "", h.t), icon(weather), el("b", "", deg(h.deg) + "°"));
    li.append(el("span", "wet", h.rain >= WET_SHOWN ? h.rain + "%" : ""));
    li.setAttribute("aria-label", (h.t === "Сейчас" ? "Сейчас" : h.t + ":00") + ", " + deg(h.deg) + "°" + (h.rain >= WET_SHOWN ? ", дождь " + h.rain + "%" : ""));
    return li;
  }));
}

/* ---------- mail line ---------- */

function renderMailLine(data) {
  const n = data.stats && data.stats.school;
  const urgent = Object.values(state.priority).filter((p) => p === "urgent").length;
  const btn = $("mail-line");
  btn.hidden = !n && !urgent;
  if (btn.hidden) return;
  $("mail-num").textContent = String(n || urgent);
  const caption = n
    ? plural(n, "письмо", "письма", "писем") + " от школы" + (urgent ? ", " + (urgent === 1 ? "одно срочное" : urgent + " " + plural(urgent, "срочное", "срочных", "срочных")) : "")
    : plural(urgent, "срочное письмо", "срочных письма", "срочных писем");
  $("mail-text").textContent = caption;
  btn.setAttribute("aria-label", (n || urgent) + " " + caption);
  $("mail-line-dot").hidden = !urgent;
}

/* ---------- rings ---------- */

/** How far through the school week we are: Monday 00:00 to the end of Friday's lessons. */
function weekPart(data) {
  const today = data.days && data.days[0];
  if (!today) return null;
  const dow = new Date(today.iso + "T12:00:00").getDay(); // 0 Sunday
  if (dow === 0 || dow === 6) return 1;
  const friday = data.days.find((d) => new Date(d.iso + "T12:00:00").getDay() === 5);
  const last = friday && friday.lessons.length ? minutes(friday.lessons[friday.lessons.length - 1].end) : null;
  const end = 4 * DAY_MIN + (last || FRIDAY_END);
  return Math.min(1, ((dow - 1) * DAY_MIN + nowMinute()) / end);
}

function renderRings(data) {
  const slots = [...$("today").querySelectorAll(".slot")].filter((slot) => !slot.hidden && !slot.classList.contains("is-out"));
  companion.setWorkload({ total: slots.length, open: slots.filter((slot) => !slot.classList.contains("is-done")).length });
  const part = weekPart(data);
  $("rings").hidden = part === null;
  if (part === null) return;
  const open = $("today").querySelectorAll(".slot:not(.is-done):not(.is-out)").length;
  const done = state.weekDone;
  const total = done + open;
  $("week-num").textContent = total ? done + "/" + total : "0";
  const weekend = part >= 1;
  $("rest-label").textContent = weekend ? "Выходные" : "До выходных";
  $("rest-num").textContent = Math.round(part * 100) + "%";
  $("rings-svg").setAttribute("aria-label", "Сделано за неделю " + done + " из " + total + ", неделя пройдена на " + Math.round(part * 100) + "%");
}

/* ---------- «Не забыть» ---------- */

function slotFor(data, text, local) {
  const li = el("li", "slot");
  li.append(el("div", "act act-done", "Готово"), el("div", "act act-later", "На завтра"));
  const row = el("div", "swipe");
  const box = el("button", "box");
  box.type = "button";
  const ring = el("i");
  ring.append(symbol("", "f-tick"));
  box.append(ring);
  row.append(box, el("span", "check-text", text));
  li.append(row);
  const setDone = (on) => {
    li.classList.toggle("is-done", on);
    box.setAttribute("aria-pressed", String(on));
    box.setAttribute("aria-label", (on ? "Снять отметку: " : "Отметить: ") + text);
  };
  setDone(isDone(text, local));
  box.addEventListener("click", () => toggleSlot(data, li, text, local, setDone));
  swipeable(li, row, {
    right: () => toggleSlot(data, li, text, local, setDone),
    left: () => postpone(data, li, text),
  });
  return li;
}

let settleTimer = 0;

async function toggleSlot(data, li, text, local, setDone) {
  const on = !li.classList.contains("is-done");
  setDone(on);
  if (on) local.add(text); else local.delete(text);
  saveDone(data.date, local);
  haptic(on ? "done" : "");
  if (on) state.weekDone += 1; else state.weekDone = Math.max(0, state.weekDone - 1);
  renderRings(data);
  clearTimeout(settleTimer);
  settleTimer = setTimeout(() => settle(li, on), SETTLE_MS);
  li.classList.add("is-saving");
  try {
    await sendTick(text, on);
    if (on) companion.celebrate();
  } catch (_) {
    setDone(!on); // the bot didn't get it: show the real state
    if (on) local.delete(text); else local.add(text);
    saveDone(data.date, local);
    state.weekDone = Math.max(0, state.weekDone + (on ? -1 : 1));
    haptic("error");
    toast("Не сохранилось. Проверь интернет и отметь ещё раз.");
  } finally {
    li.classList.remove("is-saving");
    renderRings(data);
  }
}

/** A ticked item slides to the bottom, an unticked one back to the top. */
function settle(li, on) {
  const list = li.parentNode;
  if (!list) return;
  if (on) list.append(li); else list.prepend(li);
  li.classList.remove("is-new");
  void li.offsetWidth; // restart the drop-in animation
  li.classList.add("is-new");
}

async function postpone(data, li, text) {
  haptic("tap");
  li.classList.add("is-out");
  const key = doneKeyOf(text);
  state.snoozed.add(key);
  setTimeout(() => {
    li.hidden = true;
    renderRings(data);
    showEmpty();
  }, OUT_MS);
  try {
    const resp = await post({ mode: "snooze", text, snooze: true });
    if (!resp.ok) throw new Error("snooze " + resp.status);
    toast("Перенёс на завтра");
  } catch (_) {
    state.snoozed.delete(key);
    li.classList.remove("is-out");
    li.hidden = false;
    renderRings(data);
    showEmpty();
    haptic("error");
    toast("Не перенеслось. Проверь интернет.");
  }
}

/** Pointer swipe: right past SWIPE_AT ticks, left moves to tomorrow. Vertical moves stay a scroll. */
function swipeable(slot, row, on) {
  let drag = null;
  const reset = () => {
    slot.classList.remove("is-dragging", "is-right", "is-left");
    row.style.removeProperty("transform");
  };
  row.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button")) return;
    drag = { id: e.pointerId, x0: e.clientX, y0: e.clientY, dx: 0, live: false };
  });
  row.addEventListener("pointermove", (e) => {
    if (!drag || drag.id !== e.pointerId) return;
    const dx = e.clientX - drag.x0;
    const dy = e.clientY - drag.y0;
    if (!drag.live) {
      if (Math.abs(dy) > SWIPE_START && Math.abs(dy) > Math.abs(dx)) { drag = null; return; }
      if (Math.abs(dx) < SWIPE_START) return;
      drag.live = true;
      slot.classList.add("is-dragging");
      try { row.setPointerCapture(e.pointerId); } catch (_) { /* old webview */ }
    }
    drag.dx = Math.max(-SWIPE_MAX, Math.min(SWIPE_MAX, dx));
    row.style.setProperty("transform", "translateX(" + drag.dx + "px)");
    slot.classList.toggle("is-right", drag.dx > 0);
    slot.classList.toggle("is-left", drag.dx < 0);
    const past = Math.abs(drag.dx) > SWIPE_AT;
    if (past !== Boolean(drag.past)) { drag.past = past; if (past) haptic(); }
  });
  const end = (e) => {
    if (!drag || drag.id !== e.pointerId) return;
    const { dx, live } = drag;
    drag = null;
    reset();
    if (!live) return;
    if (dx > SWIPE_AT) on.right();
    else if (dx < -SWIPE_AT) on.left();
  };
  row.addEventListener("pointerup", end);
  row.addEventListener("pointercancel", end);
}

function showEmpty() {
  const list = $("today");
  const visible = [...list.querySelectorAll(".slot")].filter((s) => !s.hidden).length;
  let empty = list.querySelector(".empty");
  if (!visible && !empty) {
    empty = el("li", "empty", "На сегодня всё. Отдыхай.");
    list.append(empty);
  } else if (visible && empty) empty.remove();
  $("todo-hint").hidden = !visible;
}

function renderChecklist(data, items) {
  const list = $("today");
  const local = loadDone(data.date);
  const shown = items.filter((t) => !state.snoozed.has(doneKeyOf(t)));
  const ordered = [...shown.filter((t) => !isDone(t, local)), ...shown.filter((t) => isDone(t, local))];
  list.replaceChildren(...ordered.map((t) => slotFor(data, t, local)));
  showEmpty();
  renderRings(data);
}

/* ---------- the whole view ---------- */

/* ---------- live pill: the current lesson stays on top while scrolling ---------- */

let momentVisible = true;

function watchMoment() {
  if (!("IntersectionObserver" in window)) return;
  new IntersectionObserver(([entry]) => {
    momentVisible = entry.isIntersecting;
    if (state.data) renderLive(state.data);
  }, { threshold: 0 }).observe($("moment"));
}
watchMoment();

function renderLive(data) {
  const pill = $("live-pill");
  const t = ticket(data);
  const live = t.label === "Сейчас" && t.count && !$("view-today").hidden;
  pill.hidden = !live || momentVisible;
  if (!live) return;
  const [num, unit] = countParts(Math.max(0, t.count.n));
  $("live-title").textContent = t.title;
  $("live-left").textContent = num + " " + (unit === "ч" ? "ч" : "мин");
  $("live-next").textContent = t.then ? t.then.replace(/^Потом /, "дальше ") : (t.meta || "");
  $("live-img").src = icon3dFor(t.title);
  $("live-fill").style.transform = "scaleX(" + Math.max(0, Math.min(1, t.done || 0)).toFixed(3) + ")";
  pill.setAttribute("aria-label", t.title + ", до конца " + num + " " + (unit === "ч" ? "ч" : "мин"));
}

function renderToday(data) {
  companion.update(data);
  const moment = momentOf(data);
  renderSky(data, moment);
  renderHead(data, moment);
  renderMoment(data, moment);
  renderHours(data, moment);
  renderMailLine(data);
  renderRings(data);
  renderLive(data);
}
