"use strict";
// Shared helpers for the dashboard. All text from the server goes in with textContent, never as HTML.

const tg = window.Telegram && window.Telegram.WebApp;
const SVG_NS = "http://www.w3.org/2000/svg";

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null && text !== "") node.textContent = text;
  return node;
}

/** An Iconoir icon from the inline sprite. */
function icon(name) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "i");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

function plural(n, one, few, many) {
  const a = Math.abs(n) % 100;
  const b = a % 10;
  if (b === 1 && a !== 11) return one;
  if (b >= 2 && b <= 4 && (a < 12 || a > 14)) return few;
  return many;
}

/** A small vibration. Older Telegram clients lack some kinds; that must never stop the action itself. */
function haptic(kind) {
  const h = tg && tg.HapticFeedback;
  if (!h) return;
  try {
    if (kind === "done") h.notificationOccurred("success");
    else if (kind === "error") h.notificationOccurred("error");
    else if (kind === "tap") h.impactOccurred("light");
    else h.selectionChanged();
  } catch (_) {
    /* no vibration on this client */
  }
}

/** "08:45" -> 525 */
function minutes(hhmm) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm || "");
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

function deg(t) {
  return t > 0 ? "+" + t : String(t);
}

const SUBJECT_ICONS = [
  ["physics", "atom"], ["biology", "leaf"], ["econom", "graph-up"], ["math", "math-book"],
  ["german", "language"], ["eng", "open-book"], ["knowledge", "brain"], ["tok", "brain"],
  ["games", "soccer-ball"], ["core", "community"], ["pshe", "heart"],
];

function subjectIcon(title) {
  const low = (title || "").toLowerCase();
  const hit = SUBJECT_ICONS.find(([key]) => low.includes(key));
  return hit ? hit[1] : "journal-page";
}

function eventIcon(title) {
  const low = (title || "").toLowerCase();
  if (/train|поезд|lner|→/.test(low)) return "train";
  if (/deadline|due|сдать|срок/.test(low)) return "hourglass";
  if (/football|rowing|games|gym|матч|трениров/.test(low)) return "soccer-ball";
  return "star";
}

/* 3D icons drawn for the home screen (Higgsfield, transparent webp). */
const ICON3D_DIR = "/app/icons3d/";
const SUBJECT_3D = [
  [/physic/, "s_physics"], [/biolog/, "s_bio"], [/econom/, "s_econ"], [/math/, "s_maths"], [/chem/, "s_chem"],
  [/german|deutsch/, "s_german"], [/knowledge|\btok\b/, "s_tok"], [/pshe|wellbeing/, "s_pshe"], [/\bcore\b|\bcas\b/, "s_core"],
  [/eng|lang|lit/, "s_english"], [/football|games|rowing|gym|матч|трениров/, "s_football"],
  [/form|consent|бланк/, "s_form"], [/deadline|due|сдать|срок/, "x_week"],
];

/** 3D icon file for a lesson or event title; a calendar page when nothing fits. */
function icon3dFor(title) {
  const low = (title || "").toLowerCase();
  const hit = SUBJECT_3D.find(([re]) => re.test(low));
  return ICON3D_DIR + (hit ? hit[1] : "s_event") + ".webp";
}

/** 3D weather icon for a WMO code. */
function weather3d(code, night) {
  if (code <= 1) return ICON3D_DIR + (night ? "w_moon" : "w_sun") + ".webp";
  if (code >= 51) return ICON3D_DIR + "w_rain.webp";
  return ICON3D_DIR + "w_cloud.webp";
}

function img3d(src, size, cls) {
  const img = document.createElement("img");
  img.className = cls || "ico3d";
  img.src = src;
  img.alt = "";
  img.width = size;
  img.height = size;
  img.decoding = "async";
  return img;
}

/** Iconoir icon for a WMO weather code. */
function weatherIcon(code, night) {
  if (code === 0 || code === 1) return night ? "half-moon" : "sun-light";
  if (code === 2) return "cloud-sunny";
  if (code === 45 || code === 48) return "fog";
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "snow";
  if (code >= 95) return "thunderstorm";
  if (code >= 51) return "rain";
  return "cloud";
}

/** Which bay picture fits the weather (same rule as the chat cards). */
function scene(code, night) {
  if (code >= 95) return "storm";
  if (night) return "night";
  if (code === 45 || code === 48) return "fog";
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "snow";
  if (code >= 51) return "rain";
  if (code >= 2) return "cloudy";
  return "clear";
}

function post(body) {
  return fetch("/api/app", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ initData: tg.initData, ...body }),
  });
}

function openLink(url) {
  if (tg && tg.openLink) tg.openLink(url);
  else window.open(url, "_blank", "noopener");
}

function applyTheme() {
  const dark = tg && tg.colorScheme ? tg.colorScheme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const bg = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  if (tg && tg.setHeaderColor && bg) {
    try {
      tg.setHeaderColor(bg);
      tg.setBackgroundColor(bg);
      if (tg.setBottomBarColor) tg.setBottomBarColor(bg);
    } catch (_) {
      /* older Telegram clients only accept theme keys */
    }
  }
}

let toastTimer = 0;

/** A short message at the bottom that goes away by itself. */
function toast(text) {
  const node = $("toast");
  node.textContent = text;
  node.hidden = false;
  requestAnimationFrame(() => node.classList.add("is-on"));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.classList.remove("is-on");
    toastTimer = setTimeout(() => { node.hidden = true; }, 200);
  }, 3200);
}
