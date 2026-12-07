"use strict";

// Short scenes, quiet pauses and a soft dissolve keep the companion in the background.
const companion = (() => {
  const ROOT = "/app/mascot/";
  const DURATION = 2240;
  const EXTRA_DURATION = 2880;
  const FADE_MS = 240;
  const REST_MIN_MS = 18000;
  const REST_RANGE_MS = 14000;
  const longerPoses = new Set(["welcome", "listening", "notes", "travel", "tea", "rain", "cold", "sunny"]);
  const captions = {
    idle: "Я рядом. Что разберём?",
    thinking: "Смотрю, что удалось найти…",
    done: "Ещё одно дело готово!",
    "lesson-soon": "Скоро урок. Всё с собой?",
    evening: "Можно выдохнуть. Что осталось на завтра?",
    welcome: "Привет! Что сегодня разберём?",
    listening: "Слушаю. Рассказывай…",
    notes: "Разбираюсь и собираю заметки…",
    travel: "Скоро в дорогу. Всё собрано?",
    tea: "Есть минутка на передышку.",
    rain: "Возьми зонт, если собираешься выходить.",
    cold: "На улице прохладно. Одевайся теплее.",
    sunny: "Солнечно. В перерыве можно немного пройтись.",
  };
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const busy = new Set();
  const players = new Map();
  let view = "today";
  let report = false;
  let data = null;
  let workload = null;
  let celebrating = false;
  let composing = false;
  let celebrationTimer = 0;
  let images = [];

  function dayContext() {
    const now = nowMinute();
    const day = data && data.days && data.days[0];
    const lessons = day && Array.isArray(day.lessons) ? day.lessons.filter((lesson) => lesson.subject) : null;
    const left = lessons && lessons.filter((lesson) => {
      const end = minutes(lesson.end);
      const start = minutes(lesson.time);
      return end !== null ? end > now : start !== null && start >= now;
    }).length;
    const weather = data && data.weather;
    const hour = weather && weather.hours && weather.hours[0];
    const code = hour && Number.isFinite(hour.code) ? hour.code : weather && weather.code;
    const temp = weather && Number.isFinite(weather.now) ? weather.now : hour && hour.deg;
    const snow = (code >= 71 && code <= 77) || code === 85 || code === 86;
    const rain = (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || (code >= 95 && code <= 99);
    const sky = rain ? "rain" : snow || (Number.isFinite(temp) && temp <= 5) ? "cold"
      : weather && code >= 0 && code <= 1 && !weather.night ? "sunny" : null;
    const heavy = Boolean((workload && workload.open >= 4) || (left !== null && left >= 4));
    return { lessons, left, sky, snow, temp, heavy };
  }

  function contextPose(context) {
    if (!data) return "idle";
    const now = nowMinute();
    const departure = data.trip && data.trip.day === "Сегодня" ? minutes(data.trip.time) : null;
    if (departure !== null && departure >= now && departure - now <= 90) return "travel";
    if (now >= 18 * 60 || now < 5 * 60) return "evening";
    const lessons = (data.days && data.days[0] && data.days[0].lessons) || [];
    const soon = lessons.some((lesson) => {
      const start = minutes(lesson.time);
      return lesson.subject && start !== null && start > now && start - now <= 15;
    });
    if (soon) return "lesson-soon";
    const breaks = (data.school_day && data.school_day.breaks) || [];
    if (breaks.some((pause) => pause.start <= now && now < pause.end)) return "tea";
    if (workload && workload.total > 0 && workload.open === 0 && context.left === 0) return "tea";
    if (context.heavy) return "notes";
    if (context.sky) return context.sky;
    return now < 9 * 60 ? "welcome" : "idle";
  }

  function pose(context) {
    if (celebrating) return "done";
    if (busy.has("task-start") || (view === "chat" && busy.has("deep-work"))) return "notes";
    if (busy.has("chat") || (view === "today" && busy.has("brief"))) return "thinking";
    if (view === "chat" && composing) return "listening";
    if (view === "chat" && $("chat").childElementCount === 0) return "welcome";
    return contextPose(context);
  }

  function updateShortcuts(context) {
    const tasks = $("companion-tasks");
    const lessons = $("companion-lessons");
    const summary = $("companion-context");
    tasks.hidden = !data || !workload;
    lessons.hidden = !context.lessons;
    tasks.textContent = tasks.hidden ? "" : workload.open
      ? "Осталось " + workload.open + " " + plural(workload.open, "дело", "дела", "дел")
      : workload.total ? "Дела в списке закрыты" : "Список дел пуст";
    lessons.textContent = lessons.hidden ? "" : context.lessons.length
      ? "Уроки: осталось " + context.left + " из " + context.lessons.length
      : "Сегодня без уроков";
    summary.hidden = !data?.failed?.length;
    summary.textContent = summary.hidden ? "" : "Данные неполные";
  }

  function caption(name, context) {
    if (name === "done" && workload && workload.total > 0 && workload.open === 0) return "Все дела в списке закрыты. Здорово!";
    if (name === "notes" && !busy.has("task-start") && !busy.has("deep-work")) return "День насыщенный. Давай по одному делу, без спешки.";
    if (name === "tea" && workload && workload.total > 0 && workload.open === 0 && context.left === 0) return "Дела закрыты, уроки закончились. Можно выдохнуть.";
    return captions[name];
  }

  function stopPlayer(player) {
    player.version += 1;
    player.timers.forEach(clearTimeout);
    player.timers.clear();
    player.ghost.hidden = true;
    player.stage.classList.remove("is-nodding");
    if (player.pending) {
      player.pending.onload = null;
      player.pending.onerror = null;
      player.pending = null;
    }
  }

  function later(player, callback, delay) {
    const timer = setTimeout(() => {
      player.timers.delete(timer);
      callback();
    }, delay);
    player.timers.add(timer);
  }

  // Preload before swapping: slow connections must not leave an empty silhouette.
  function swap(image, player, source, ready) {
    const version = player.version;
    const incoming = new Image();
    player.pending = incoming;
    incoming.onload = () => {
      if (version !== player.version) return;
      player.pending = null;
      const fade = !motion.matches && image.complete && image.naturalWidth > 0;
      if (fade) {
        player.ghost.src = image.src;
        player.ghost.classList.remove("is-fading");
        player.ghost.hidden = false;
        void player.ghost.offsetWidth;
      }
      image.style.visibility = "";
      image.src = source;
      if (fade) {
        player.ghost.classList.add("is-fading");
        later(player, () => { player.ghost.hidden = true; }, FADE_MS);
      }
      if (ready) ready();
    };
    incoming.onerror = () => {
      if (version !== player.version) return;
      player.pending = null;
      // Keep the last good frame if either version of a new pose is unavailable.
      if (!source.includes("-still.webp")) swap(image, player, ROOT + player.name + "-still.webp");
    };
    incoming.src = source;
  }

  function play(image, player) {
    const name = player.name;
    swap(image, player, ROOT + name + ".webp?v=loop2", () => {
      later(player, () => {
        swap(image, player, ROOT + name + "-still.webp", () => {
          if (name === "done") return;
          const calm = dayContext().heavy || name === "evening";
          const pause = (calm ? 28000 : REST_MIN_MS) + Math.random() * REST_RANGE_MS;
          // A tiny nod during the pause; the larger scene is much less frequent.
          later(player, () => {
            player.stage.classList.add("is-nodding");
            later(player, () => player.stage.classList.remove("is-nodding"), 900);
          }, pause / 2);
          later(player, () => play(image, player), pause);
        });
      }, longerPoses.has(name) ? EXTRA_DURATION : DURATION);
    });
  }

  function paint(image, name, visible) {
    const player = players.get(image);
    const animated = visible && !motion.matches;
    const key = name + ":" + animated;
    if (player.key === key) return;
    stopPlayer(player);
    player.key = key;
    player.name = name;
    image.dataset.pose = name;
    if (animated) play(image, player);
    else image.src = ROOT + name + "-still.webp";
  }

  function sync() {
    if (!images.length) return;
    const context = dayContext();
    const name = pose(context);
    $("companion-caption").textContent = caption(name, context);
    updateShortcuts(context);
    images.forEach((image) => {
      const visible = !document.hidden && !report && image.id === "companion-" + view;
      paint(image, name, visible);
    });
  }

  return {
    setup() {
      images = [$("companion-today"), $("companion-chat")];
      images.forEach((image) => {
        const stage = el("span", "companion-frame");
        const ghost = image.cloneNode(false);
        ghost.removeAttribute("id");
        ghost.classList.add("companion-outgoing");
        ghost.hidden = true;
        image.before(stage);
        stage.append(image, ghost);
        players.set(image, { stage, ghost, key: "", name: "", version: 0, timers: new Set(), pending: null });
      });
      $("companion-open").addEventListener("click", () => {
        haptic("tap");
        showView("chat");
        $("question").focus();
      });
      for (const [button, heading] of [["companion-tasks", "todo-title"], ["companion-lessons", "day-title"]]) {
        $(button).addEventListener("click", () => $(heading).focus());
      }
      motion.addEventListener("change", sync);
      document.addEventListener("visibilitychange", sync);
      sync();
    },
    update(next) {
      data = next;
      sync();
    },
    setWorkload(next) {
      workload = next;
      sync();
    },
    setView(next) {
      view = next;
      sync();
    },
    setReport(on) {
      report = on;
      sync();
    },
    setBusy(key, on) {
      if (on) busy.add(key); else busy.delete(key);
      sync();
    },
    setComposing(on) {
      composing = on;
      sync();
    },
    celebrate() {
      clearTimeout(celebrationTimer);
      celebrating = true;
      sync();
      celebrationTimer = setTimeout(() => {
        celebrating = false;
        sync();
      }, DURATION + FADE_MS + 250);
    },
  };
})();
