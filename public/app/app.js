"use strict";
// Boot: views and the bottom bar, loading the summary, then the bot's short take on the day.

const VIEWS = ["today", "week", "mail", "chat", "wardrobe"];

function showView(name) {
  const view = VIEWS.includes(name) ? name : "today";
  if (!$("letter").hidden) showLetter(false);
  VIEWS.forEach((v) => {
    $("view-" + v).hidden = v !== view;
  });
  document.querySelectorAll(".bar-btn").forEach((a) => {
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  if (location.hash.slice(1) !== view) history.replaceState(null, "", location.pathname + location.search + "#" + view);
  window.scrollTo(0, 0);
  companion.setView(view);
  if (state.data) renderLive(state.data);
  if (view === "wardrobe") {
    wardrobe.render();
    wardrobe.seed();
  }
}

function setupDock() {
  $("compose").addEventListener("click", () => {
    haptic("tap");
    showView("chat");
    $("question").focus();
  });
  $("ask-next").addEventListener("click", () => {
    haptic("tap");
    showView("chat");
    const question = $("question");
    if (!question.value.trim()) {
      const deep = $("deep");
      if (deep.checked) {
        deep.checked = false;
        deep.dispatchEvent(new Event("change"));
      }
      question.value = "С чего мне начать сейчас? Учти ближайшие дедлайны и время до следующего урока. Предложи один конкретный шаг.";
      question.dispatchEvent(new Event("input", { bubbles: true }));
    }
    question.focus();
  });
  $("mail-line").addEventListener("click", () => {
    haptic("tap");
    showView("mail");
  });
}

function setupBar() {
  document.querySelectorAll(".bar-btn").forEach((a) =>
    a.addEventListener("click", (ev) => {
      ev.preventDefault();
      haptic("tap");
      showView(a.dataset.view);
    })
  );
  window.addEventListener("hashchange", () => showView(location.hash.slice(1)));
}

const TICK_MS = 60 * 1000;
let tickTimer = 0;

/** Every minute: the ticket's countdown and which lesson is "now" in the schedule. */
function liveTick() {
  const data = state.data;
  if (!data) return;
  renderToday(data);
  if (data.days && data.days[0]) {
    renderPlan($("today-plan"), data.days[0], nowMinute(), data.school_day && data.school_day.approx);
  }
}

function startClock() {
  clearTimeout(tickTimer);
  const toNextMinute = TICK_MS - ((Date.now() - state.loadedAt) % TICK_MS);
  tickTimer = setTimeout(function step() {
    liveTick();
    tickTimer = setTimeout(step, TICK_MS);
  }, toNextMinute + 50);
}

function render(data) {
  state.data = data;
  state.loadedAt = Date.now();
  state.done = new Set((data.done || []).map(doneKeyOf));
  state.snoozed = new Set(data.snoozed || []);
  state.weekDone = data.week_done || 0;
  renderChecklist(data, data.today || []);
  renderToday(data);
  renderSoon(data.deadlines);
  if (!$("view-wardrobe").hidden) wardrobe.render();
  if (data.days && data.days[0]) {
    renderPlan($("today-plan"), data.days[0], nowMinute(), data.school_day && data.school_day.approx);
  }
  renderWeek(data);
  renderMail(data);
  const failed = $("failed");
  failed.hidden = !data.failed.length;
  failed.textContent = data.failed.length ? "Не открылось: " + data.failed.join(", ") + ". Остальное на месте." : "";
  $("updated").textContent = "Обновлено в " + data.updated;
  $("refresh").setAttribute("aria-label", "Обновить, последнее в " + data.updated);
}

function fail(title, text) {
  $("greeting").textContent = "Хм";
  $("temp").textContent = "";
  $("moment-label").textContent = "Не открылось";
  $("moment-title").textContent = title;
  $("moment-meta").textContent = text;
  setSay("", false);
}

async function load() {
  const btn = $("refresh");
  if (!tg || !tg.initData) {
    fail("Открой через бота", "Кнопка «Дашборд» в чате с ботом: так Telegram подтверждает, что это ты.");
    btn.hidden = true;
    return;
  }
  if (btn.getAttribute("aria-busy") === "true") return;
  btn.setAttribute("aria-busy", "true");
  try {
    const resp = await post({ mode: "summary" });
    if (resp.status === 403) return fail("Не твой дашборд", "Он открывается только у владельца бота.");
    if (!resp.ok) {
      if (state.data) return toast("Не удалось обновить. Показана последняя сводка.");
      return fail("Сводка не собралась", "Нажми «Обновить» наверху через минуту.");
    }
    render(await resp.json());
    startClock();
    loadBrief();
  } catch (_) {
    if (state.data) toast("Не удалось обновить. Показана последняя сводка.");
    else fail("Нет интернета", "Проверь связь и нажми «Обновить» наверху.");
  } finally {
    btn.removeAttribute("aria-busy");
  }
}

async function loadBrief() {
  const data = state.data;
  setSay("", true);
  try {
    const resp = await post({ mode: "brief" });
    const brief = resp.ok ? await resp.json() : { ai: "down" };
    if (state.data !== data) return;
    if (brief.ai !== "on") return setSay(ruleLine(data), false);
    setSay(brief.brief || ruleLine(data), false);
    state.priority = brief.priority || {};
    if (brief.today && brief.today.length) renderChecklist(data, brief.today);
    renderMail(data);
    renderMailLine(data);
  } catch (_) {
    if (state.data === data) setSay(ruleLine(data), false);
  }
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) liveTick(); // back from the background: catch up at once
});

if (tg) {
  tg.ready();
  tg.expand();
  if (tg.disableVerticalSwipes) tg.disableVerticalSwipes(); // scrolling the page must not close the app
  if (tg.onEvent) tg.onEvent("themeChanged", applyTheme);
}
applyTheme();
setupBar();
setupDock();
wardrobe.setup();
setupMail();
setupChat();
setupReport();
companion.setup();
showView(location.hash.slice(1) || "today");
document.querySelector(".app").classList.add("is-in");
loadTasks();
$("refresh").addEventListener("click", () => {
  haptic();
  load();
});
load();
