const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createContext, runInContext } = require("node:vm");

function chatHarness(handler) {
  const elements = new Map();
  const calls = [];
  const copied = [];
  const notices = [];
  class Element {
    constructor(tag = "div", className = "", text = "") {
      this.tag = tag;
      this.children = [];
      this.value = "";
      this.dataset = {};
      this.style = {};
      this.listeners = {};
      this.textContent = text;
      const classes = new Set(className.split(" "));
      this.classList = { add: (x) => classes.add(x), remove: (x) => classes.delete(x), contains: (x) => classes.has(x) };
    }
    set textContent(text) { this.text = text; this.children = []; }
    get textContent() { return this.text + this.children.map((child) => child.textContent || "").join(""); }
    append(...children) { children.forEach((child) => { child.parent = this; this.children.push(child); }); }
    replaceChildren(...children) { this.text = ""; this.children = []; this.append(...children); }
    setAttribute(key, value) { this[key] = value; }
    addEventListener(key, callback) { this.listeners[key] = callback; }
    remove() { this.parent.children = this.parent.children.filter((child) => child !== this); }
    focus() { this.focused = true; }
    scrollIntoView() {}
  }
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const response = (answer = "Ответ Tecki") => ({ ok: true, json: async () => ({ ai: "on", answer }) });
  const context = createContext({
    $: get, el: (tag, cls, text) => new Element(tag, cls, text), icon: () => new Element("svg"),
    document: { createDocumentFragment: () => new Element(), createTextNode: (text) => new Element("text", "", text), querySelectorAll: () => [] },
    tg: { initData: "test" }, companion: { setComposing() {}, setBusy() {} },
    post: (body) => { calls.push(JSON.parse(JSON.stringify(body))); return handler ? handler(body) : Promise.resolve(response()); },
    navigator: { clipboard: { writeText: async (text) => { copied.push(text); } } },
    toast: (text) => notices.push(text), haptic() {}, openLink() {}, setTimeout: () => 0, clearTimeout() {},
  });
  runInContext(readFileSync(join(__dirname, "../public/app/chat.js"), "utf8"), context);
  context.setupChat();
  return { context, get, calls, copied, notices, response, ask: context.ask, newChat: context.newChat };
}

test("only one request runs at a time and Enter preserves the next draft", async () => {
  let resolve;
  const d = chatHarness(() => new Promise((done) => { resolve = done; }));
  const first = d.ask("Первый вопрос");
  assert.equal(d.get("send").disabled, true);
  assert.equal(d.get("new-chat").disabled, true);
  await d.ask("Второй вопрос");
  d.get("question").value = "Следующий черновик";
  d.get("ask-form").listeners.submit({ preventDefault() {} });
  assert.equal(d.calls.length, 1);
  assert.equal(d.get("question").value, "Следующий черновик");
  resolve(d.response());
  await first;
  assert.equal(d.get("send").disabled, false);
  assert.equal(d.get("new-chat").disabled, false);
});

test("new conversation clears its history but keeps the draft and background tasks", async () => {
  const d = chatHarness();
  await d.ask("Первый вопрос");
  d.get("question").value = "Черновик";
  const tasks = d.get("task-list");
  tasks.textContent = "Задача в работе";
  d.newChat();
  assert.equal(d.get("chat").children.length, 0);
  assert.equal(d.get("question").value, "Черновик");
  assert.equal(tasks.textContent, "Задача в работе");
  assert.equal(d.get("hello").hidden, false);
  assert.equal(d.get("new-chat").hidden, true);
  await d.ask("Новый вопрос");
  assert.deepEqual(d.calls.at(-1).history, []);
});

test("new conversation cannot reset history while a response is pending", async () => {
  let resolve;
  const d = chatHarness(() => new Promise((done) => { resolve = done; }));
  const pending = d.ask("Вопрос");
  const count = d.get("chat").children.length;
  d.newChat();
  assert.equal(d.get("chat").children.length, count);
  resolve(d.response());
  await pending;
});

test("copy writes the complete answer and reports clipboard failure honestly", async () => {
  const answer = "**Ответ**\n- Первый пункт\n- Второй пункт";
  const d = chatHarness(async () => ({ ok: true, json: async () => ({ ai: "on", answer }) }));
  await d.ask("Вопрос");
  const button = d.get("chat").children.at(-1).children.at(-1);
  await button.listeners.click();
  assert.deepEqual(d.copied, [answer]);
  assert.equal(d.notices.at(-1), "Ответ скопирован");
  d.context.navigator.clipboard.writeText = async () => { throw new Error("denied"); };
  await button.listeners.click();
  assert.match(d.notices.at(-1), /Не удалось скопировать/);
});

test("network failure offers a retry of the original question without saving a failed turn", async () => {
  let fail = true;
  const d = chatHarness(async () => {
    if (fail) throw new Error("offline");
    return d.response();
  });
  await d.ask("  Что завтра?  ");
  const retry = d.get("chat").children.at(-1).children.at(-1);
  assert.equal(retry.textContent, "Повторить запрос");
  fail = false;
  await retry.listeners.click();
  assert.equal(d.calls.at(-1).question, "Что завтра?");
  assert.deepEqual(d.calls.at(-1).history, []);
  assert.equal(d.calls.length, 2);
});

test("empty or malformed answers offer retry instead of a false successful turn", async () => {
  const d = chatHarness(async () => ({ ok: true, json: async () => ({ ai: "on", answer: null }) }));
  await d.ask("Вопрос");
  assert.equal(d.get("chat").children.at(-1).children.at(-1).textContent, "Повторить запрос");
  assert.equal(d.get("send").disabled, false);
});
