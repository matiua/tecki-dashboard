const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createContext, runInContext } = require("node:vm");

function harness() {
  const requests = new Map();
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) {
      elements.set(id, {
        hidden: true,
        addEventListener() {},
        replaceChildren(...children) { this.children = children; },
      });
    }
    return elements.get(id);
  };
  const context = createContext({
    $: get,
    el: (_tag, _className, text) => text,
    tg: null,
    window: { scrollTo() {} },
    document: { querySelector: () => null, body: { classList: { toggle() {} } } },
    haptic() {},
    showView() {},
    post: ({ id }) => new Promise((resolve) => requests.set(id, resolve)),
  });
  runInContext(readFileSync(join(__dirname, "../public/app/views.js"), "utf8"), context);
  return {
    open: (id) => context.openLetter({ acct: "school", id, title: id, url: "https://mail.google.com/mail/" + id }),
    close: context.closeLetter,
    respond: (id) => requests.get(id)({ ok: true, json: async () => ({ letter: { subject: id, text: id + " body" } }) }),
    fail: (id) => requests.get(id)({ ok: false, status: 502 }),
    get,
  };
}

test("a late response cannot replace the displayed letter or its Gmail link", async () => {
  const h = harness();
  const first = h.open("A");
  h.close();
  const second = h.open("B");
  h.respond("B");
  await second;
  h.respond("A");
  await first;
  assert.equal(h.get("letter-subject").textContent, "B");
  assert.equal(h.get("letter-gmail").href, "https://mail.google.com/mail/B");
  assert.equal(h.get("letter-body").children[0], "B body");
});

test("a failed response after closing cannot change the letter view", async () => {
  const h = harness();
  const pending = h.open("A");
  const loading = h.get("letter-body").children;
  h.close();
  h.fail("A");
  await pending;
  assert.equal(h.get("letter").hidden, true);
  assert.equal(h.get("letter-body").children, loading);
});
