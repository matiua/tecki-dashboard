"use strict";
// Чат: questions to the bot, big background tasks and their report page.

const MAX_TURNS = 4;
const POLL_MS = 5000;
const SAFE_LINK = /^https:\/\/(docs|drive|classroom)\.google\.com\/\S+$/;
const BUTTON_LINK = /^https:\/\/(mail|classroom)\.google\.com\/[^\s"'<>]+$/;
const STATUS_TEXT = { queued: "В очереди", running: "Копаюсь", done: "Готово, открой", failed: "Не вышло" };

const chatTurns = [];
let pollTimer = 0;
let chatPending = false;

function setChatPending(on) {
  chatPending = on;
  $("send").disabled = on;
  $("new-chat").disabled = on;
  $("ask-form").setAttribute("aria-busy", String(on));
}

function newChat() {
  if (chatPending) return;
  chatTurns.length = 0;
  $("chat").replaceChildren();
  $("hello").hidden = false;
  $("chat-companion").classList.remove("is-compact");
  $("view-chat").classList.remove("has-messages");
  $("new-chat").hidden = true;
  // Keep the draft and background tasks; only this conversation starts afresh.
  companion.setComposing(Boolean($("question").value.trim()));
  $("question").focus();
  toast("Новый диалог начат");
}

function copyAnswer(text) {
  const button = el("button", "reply-action", "Копировать");
  button.type = "button";
  button.setAttribute("aria-label", "Скопировать ответ Tecki");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast("Ответ скопирован");
    } catch (_) {
      toast("Не удалось скопировать. Выдели текст ответа вручную.");
    }
  });
  return button;
}

function failedAnswer(holder, message, question) {
  holder.classList.remove("is-pending");
  const retry = el("button", "reply-action chat-retry", "Повторить запрос");
  retry.type = "button";
  retry.addEventListener("click", () => {
    if (chatPending) return;
    retry.remove();
    return ask(question, false);
  });
  holder.replaceChildren(el("p", "", message), retry);
}

/** Gmail and Classroom buttons the server made from the agent's markers. */
function linkButtons(links) {
  const row = el("div", "link-row");
  (Array.isArray(links) ? links : []).slice(0, 3).forEach((link) => {
    if (!link || typeof link.text !== "string" || !BUTTON_LINK.test(link.url || "")) return;
    const b = el("button", "chip", link.text);
    b.type = "button";
    b.prepend(icon("open-new-window"));
    b.addEventListener("click", () => openLink(link.url));
    row.append(b);
  });
  return row;
}

/** Inline **bold**; a bare Google Docs/Drive/Classroom address becomes a button. Never HTML. */
function inline(holder, line) {
  const trimmed = line.trim();
  if (SAFE_LINK.test(trimmed)) {
    const a = el("button", "chip", "Открыть в Google");
    a.type = "button";
    a.prepend(icon("google-docs"));
    a.addEventListener("click", () => openLink(trimmed));
    holder.append(a);
    return holder;
  }
  line.split("**").forEach((part, i) => {
    if (part) holder.append(i % 2 ? el("b", "", part) : document.createTextNode(part));
  });
  return holder;
}

/** Light markdown from the agent, built as DOM nodes: #, ##, ###, "- ", "1. ", **bold**. */
function richText(text) {
  const frag = document.createDocumentFragment();
  let list = null;
  let listTag = "";
  text.split("\n").forEach((line) => {
    const heading = /^(#{1,3}) (.*)$/.exec(line);
    const bullet = /^\s*- (.*)$/.exec(line);
    const numbered = /^\s*\d+[.)] (.*)$/.exec(line);
    const item = bullet || numbered;
    if (item) {
      const tag = bullet ? "ul" : "ol";
      if (!list || listTag !== tag) frag.append((list = el(tag)));
      listTag = tag;
      list.append(inline(el("li"), item[1]));
      return;
    }
    list = null;
    if (heading) frag.append(inline(el("h" + (heading[1].length + 1)), heading[2]));
    else if (line.trim()) frag.append(inline(el("p"), line));
  });
  return frag;
}

function bubble(who, content) {
  const li = el("li", "msg msg-" + who);
  if (typeof content === "string") li.textContent = content;
  else li.append(content);
  $("chat").append(li);
  $("hello").hidden = true;
  $("chat-companion").classList.add("is-compact");
  $("view-chat").classList.add("has-messages");
  $("new-chat").hidden = false;
  li.scrollIntoView({ block: "end", behavior: "smooth" });
  return li;
}

async function ask(question, deepTask) {
  const text = question.trim().slice(0, 1000);
  if (!text || !tg || !tg.initData || chatPending) return;
  companion.setComposing(false);
  if (deepTask) return startTask(text);
  bubble("me", text);
  const wait = bubble("bot", "Смотрю…");
  wait.classList.add("is-pending");
  setChatPending(true);
  companion.setBusy("chat", true);
  try {
    const resp = await post({ mode: "ask", question: text, history: chatTurns.slice(-MAX_TURNS) });
    const data = resp.ok ? await resp.json() : { ai: "down" };
    wait.classList.remove("is-pending");
    wait.replaceChildren();
    if (data.ai === "on" && typeof data.answer === "string" && data.answer.trim()) {
      wait.append(richText(data.answer), linkButtons(data.links), copyAnswer(data.answer));
      chatTurns.push({ q: text, a: data.answer });
    } else if (data.ai === "off") {
      wait.textContent = "Tecki сейчас недоступна. Попробуй позже.";
    } else {
      failedAnswer(wait, "Не получилось получить ответ. Попробуй ещё раз.", text);
    }
  } catch (_) {
    failedAnswer(wait, "Не удалось получить ответ. Проверь связь и повтори запрос.", text);
  } finally {
    companion.setBusy("chat", false);
    setChatPending(false);
    haptic();
  }
}

function setupChat() {
  const form = $("ask-form");
  const box = $("question");
  $("new-chat").addEventListener("click", newChat);
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (chatPending || !box.value.trim() || !tg || !tg.initData) return;
    const q = box.value;
    box.value = "";
    box.style.height = "";
    ask(q, $("deep").checked);
  });
  $("deep").addEventListener("change", () => {
    box.placeholder = $("deep").checked ? "Что найти или разобрать?" : "Напиши Tecki…";
    box.focus();
    haptic();
  });
  box.addEventListener("input", () => {
    companion.setComposing(Boolean(box.value.trim()));
    box.style.height = "";
    box.style.height = Math.min(box.scrollHeight, 140) + "px";
  });
  box.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      form.requestSubmit();
    }
  });
  document.querySelectorAll(".idea").forEach((b) =>
    b.addEventListener("click", () => ask(b.dataset.question || b.textContent, b.classList.contains("idea-task")))
  );
}

/* ---------- big tasks ---------- */

function taskTime(iso) {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function renderTasks(tasks) {
  const active = tasks.some((t) => t.status === "queued" || t.status === "running");
  companion.setBusy("deep-work", active);
  const panel = $("tasks");
  $("tasks-count").textContent = String(tasks.length);
  if (active && panel.dataset.active !== "true") panel.open = true;
  panel.dataset.active = String(active);
  const list = $("task-list");
  list.replaceChildren();
  $("tasks").hidden = !tasks.length;
  tasks.forEach((t) => {
    const card = el("button", "task s-" + t.status);
    card.type = "button";
    card.disabled = t.status !== "done";
    card.append(el("span", "task-goal", t.goal));
    const line = t.status === "running" && t.step ? t.step : STATUS_TEXT[t.status] || t.status;
    card.append(el("span", "task-meta", [line, taskTime(t.finished || t.created)].filter(Boolean).join(", ")));
    card.addEventListener("click", () => openReport(t.id));
    const li = el("li");
    li.append(card);
    list.append(li);
  });
  clearTimeout(pollTimer);
  if (tasks.some((t) => t.status === "queued" || t.status === "running")) pollTimer = setTimeout(loadTasks, POLL_MS);
}

async function loadTasks() {
  if (!tg || !tg.initData) return;
  try {
    const resp = await post({ mode: "tasks" });
    if (resp.ok) renderTasks((await resp.json()).tasks || []);
  } catch (_) {
    pollTimer = setTimeout(loadTasks, POLL_MS * 2);
  }
}

async function startTask(goal) {
  if (chatPending) return;
  setChatPending(true);
  bubble("me", goal);
  const note = bubble("bot", "Запускаю…");
  companion.setBusy("task-start", true);
  try {
    const resp = await post({ mode: "task_start", goal });
    const data = resp.ok ? await resp.json() : {};
    if (data.ai === "off") note.textContent = "Чат выключен: на сервере нет ключа Claude.";
    else if (data.error) note.textContent = data.error;
    else if (data.task) {
      note.textContent = "Взялся. Это на пару минут, пришлю в Telegram, когда будет готово.";
      $("deep").checked = false;
      $("question").placeholder = "Напиши Tecki…";
      loadTasks();
    } else note.textContent = "Не запустилось. Попробуй через минуту.";
  } catch (_) {
    note.textContent = "Нет интернета. Проверь связь и попробуй ещё раз.";
  } finally {
    companion.setBusy("task-start", false);
    setChatPending(false);
  }
}

/* ---------- report page ---------- */

function showReport(on) {
  document.body.classList.toggle("is-report", on);
  companion.setReport(on);
  $("report").hidden = !on;
  if (tg && tg.BackButton) on ? tg.BackButton.show() : tg.BackButton.hide();
  window.scrollTo(0, 0);
}

async function openReport(id) {
  $("report-goal").textContent = "Открываю…";
  $("report-body").replaceChildren();
  showReport(true);
  try {
    const resp = await post({ mode: "task", id });
    if (!resp.ok) throw new Error("status " + resp.status);
    const t = (await resp.json()).task;
    $("report-goal").textContent = t.goal;
    if (t.status === "done") $("report-body").append(richText(t.report));
    else $("report-body").append(el("p", "empty", STATUS_TEXT[t.status] || t.status));
  } catch (_) {
    $("report-goal").textContent = "Отчёт не открылся. Отчёты хранятся 30 дней.";
  }
}

function closeReport() {
  if ($("report").hidden) return;
  showReport(false);
  if (location.search) history.replaceState(null, "", location.pathname + "#chat");
  showView("chat");
}

function setupReport() {
  $("report-back").addEventListener("click", closeReport);
  if (tg && tg.BackButton) tg.BackButton.onClick(closeReport);
  const match = /[?&]task=([a-f0-9]{6,32})/.exec(location.search);
  if (match) openReport(match[1]);
}
