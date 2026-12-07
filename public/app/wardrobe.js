"use strict";

const wardrobe = (() => {
  const key = "tecki-wardrobe-v1";
  const categories = { top: "Верх", bottom: "Низ", shoes: "Обувь", layer: "Верхняя одежда" };
  const warmthLabels = { 1: "Лёгкая", 2: "Средняя", 3: "Тёплая" };
  let clothes = [];
  let filter = "all";
  let period = "soon";
  let editing = null;
  let editorSession = 0;
  let alternate = false;
  const swaps = new Map();
  let loadingSeed = false;
  let catalogSnapshot;
  let outfitSnapshot;
  let pickerCategory;
  let activeSlot = "top";
  let scrollFrame = 0;
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

  function save(next) {
    localStorage.setItem(key, JSON.stringify(next));
    clothes = next;
  }

  async function photo(file) {
    if (file.size > 20 * 1024 * 1024) throw new Error("Фото больше 20 МБ. Выбери файл поменьше.");
    const source = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
    const image = new Image();
    image.src = source;
    await image.decode();
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 480 / Math.max(image.naturalWidth, image.naturalHeight));
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/webp", 0.8);
  }

  function button(label, onClick, className = "wardrobe-action") {
    const control = el("button", className, label);
    control.type = "button";
    control.addEventListener("click", onClick);
    return control;
  }

  function weatherContext(forecast, period) {
    const hours = forecast?.hours ?? [];
    const temperatures = [forecast?.now, ...hours.map((hour) => hour.deg)].filter(Number.isFinite);
    const soon = period === "soon";
    const temp = soon
      ? (temperatures.length ? Math.min(...temperatures) : forecast?.high)
      : forecast?.tonight?.low;
    const rain = soon ? Math.max(0, ...hours.map((hour) => hour.rain ?? 0)) : forecast?.tonight?.rain;
    const wind = soon ? forecast?.wind : null;
    return { temp, rain, wind };
  }

  function outfitMessage(items, missing, weather) {
    if (!items.length) return clothes.length
      ? "Для этого образа нужны вещи из разделов: " + missing.join(", ") + "."
      : "Покажи мне пару вещей из шкафа. Соберу из них первый образ.";
    const anchor = items.find((item) => item.category === "top") ?? items[0];
    const name = "«" + anchor.name + "»";
    const layer = items.find((item) => item.category === "layer");
    const shoes = items.find((item) => item.category === "shoes");
    const { wet, windy, temp } = weather;
    const lines = [
      (period === "evening" ? "На вечер я выбрала " : alternate ? "В этом варианте я выбрала " : "Мой выбор на сегодня — ") + name + ".",
    ];
    if (wet) {
      lines.push(layer?.rain ? "Верхний слой с отметкой «Для дождя»." : "Я бы захватила зонт.");
      if (shoes?.rain) lines.push("Обувь тоже отмечена для дождя.");
      else if (shoes) lines.push("Проверь, как обувь переносит дождь.");
    } else if (layer && windy) {
      lines.push("Из-за ветра я добавила верхний слой.");
    } else if (layer && temp <= 14) {
      lines.push("Оставила верхний слой на случай, если к выходу похолодает.");
    } else if (temp >= 19) {
      lines.push("Будет тепло, так что я бы вышла без куртки.");
    } else if (!Number.isFinite(temp)) {
      lines.push("Я пока не вижу прогноз, поэтому собрала базовое сочетание.");
    }
    if (missing.length) lines.push("Чтобы закончить образ, добавь вещи из разделов: " + missing.join(", ") + ".");
    return lines.join(" ");
  }

  function openOutfitPicker(category, options, selected) {
    const dialog = $("outfit-picker");
    const list = $("outfit-picker-options");
    pickerCategory = category;
    $("outfit-picker-title").textContent = categories[category];
    list.replaceChildren();
    for (const item of options) {
      const current = item.photo === selected.photo;
      const choice = button("", () => {
        if (!current) {
          swaps.set(category, item.photo);
          renderOutfits(category);
        }
        dialog.close();
      }, "outfit-choice");
      choice.setAttribute("aria-pressed", String(current));
      const image = el("img");
      image.src = item.photo;
      image.alt = "";
      const details = el("span", "outfit-choice-details");
      details.append(el("strong", "", item.name), el("small", "mu", [
        warmthLabels[item.warmth], item.rain && "Для дождя", current && "В образе",
      ].filter(Boolean).join(" · ")));
      choice.append(image, details);
      list.append(choice);
    }
    dialog.showModal();
    list.scrollTop = 0;
  }

  const tones = new Map();

  // The card takes the colour of the garment, like a pass in Wallet. Photos are same-origin data URLs.
  async function paintTone(card, photo) {
    if (!tones.has(photo)) {
      tones.set(photo, (async () => {
        const image = new Image();
        image.src = photo;
        await image.decode();
        const size = 24;
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = size;
        const context = canvas.getContext("2d", { willReadFrequently: true });
        context.drawImage(image, 0, 0, size, size);
        const data = context.getImageData(0, 0, size, size).data;
        let red = 0, green = 0, blue = 0, count = 0;
        for (let index = 0; index < data.length; index += 4) {
          const light = (data[index] + data[index + 1] + data[index + 2]) / 3;
          if (data[index + 3] < 200 || light > 245) continue;
          red += data[index]; green += data[index + 1]; blue += data[index + 2]; count += 1;
        }
        if (!count) return null;
        const [r, g, b] = [red, green, blue].map((sum) => Math.round(sum / count));
        const luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
        return { color: "rgb(" + r + " " + g + " " + b + ")", ink: luminance > 0.55 ? "dark" : "light" };
      })().catch(() => null));
    }
    const tone = await tones.get(photo);
    if (!tone || !card.isConnected) return;
    card.style.setProperty("--tone", tone.color);
    card.dataset.ink = tone.ink;
  }

  function stepPick(pick, direction) {
    const { category, group, item } = pick;
    const index = group.indexOf(item);
    const next = group[(index + direction + group.length) % group.length];
    swaps.set(category, next.photo);
    renderOutfits(category);
    $("outfits").querySelector(".look-step[data-direction=\"" + direction + "\"]")?.focus({ preventScroll: true });
  }

  function lookCard(pick, animate) {
    const { category, group, item } = pick;
    const open = category === activeSlot;
    const card = el(open ? "article" : "button", "look-card" + (open ? " look-card-open" : ""));
    card.dataset.slot = category;
    paintTone(card, item.photo);
    const label = el("span", "look-label");
    label.append(el("small", "", categories[category]), el("strong", "", item.name));
    const photo = el("img", open ? "look-photo" : "look-mini");
    photo.src = item.photo;
    photo.alt = "";
    photo.decoding = "async";
    if (animate === "all" || animate === category) photo.classList.add("outfit-photo-enter");
    if (!open) {
      card.type = "button";
      card.setAttribute("aria-label", categories[category] + ": " + item.name + ". Открыть");
      card.addEventListener("click", () => {
        activeSlot = category;
        renderOutfits("none");
        const opened = $("outfits").querySelector(".look-card-open");
        opened?.classList.add("look-card-enter");
        opened?.focus({ preventScroll: true });
      });
      card.append(label, photo);
      return card;
    }
    card.tabIndex = -1;
    const head = el("header", "look-head");
    head.append(label);
    if (group.length > 1) {
      const all = button("Все " + group.length, () => openOutfitPicker(category, group, item), "look-all");
      all.dataset.swap = category;
      all.setAttribute("aria-haspopup", "dialog");
      head.append(all);
    }
    card.append(head, photo);
    if (group.length > 1) {
      const pager = el("div", "look-pager");
      const back = button("", () => stepPick(pick, -1), "look-step");
      back.dataset.direction = "-1";
      back.setAttribute("aria-label", "Предыдущая вещь");
      back.append(icon("nav-arrow-left"));
      const forward = button("", () => stepPick(pick, 1), "look-step");
      forward.dataset.direction = "1";
      forward.setAttribute("aria-label", "Следующая вещь");
      forward.append(icon("nav-arrow-right"));
      const dots = el("span", "look-dots");
      dots.setAttribute("aria-label", (group.indexOf(item) + 1) + " из " + group.length);
      group.slice(0, 7).forEach((option) => dots.append(el("i", option === item ? "on" : "")));
      pager.append(back, dots, forward);
      card.append(pager);
    }
    return card;
  }

  function lookStack(picks, animate) {
    const order = ["layer", "top", "bottom", "shoes"];
    if (!picks.some((pick) => pick.category === activeSlot)) {
      activeSlot = picks.find((pick) => pick.category === "top")?.category ?? picks[0].category;
    }
    const sorted = [...picks].sort((a, b) => order.indexOf(a.category) - order.indexOf(b.category));
    const stack = el("div", "look-stack");
    for (const pick of sorted) if (pick.category !== activeSlot) stack.append(lookCard(pick, animate));
    stack.append(lookCard(sorted.find((pick) => pick.category === activeSlot), animate));
    return stack;
  }

  function lookReasons({ wet, windy, temp }) {
    const list = el("ul", "look-why");
    list.setAttribute("aria-label", "Почему так");
    const add = (name, text) => {
      const chip = el("li");
      chip.append(icon(name), el("span", "", text));
      list.append(chip);
    };
    if (wet) add("umbrella", "Зонт");
    if (windy) add("wind", "Ветер");
    if (Number.isFinite(temp) && temp <= 8) add("snow", "Теплее");
    else if (Number.isFinite(temp) && temp >= 19) add("sun-light", "Можно легче");
    return list.children.length ? list : null;
  }

  function renderOutfits(animate = "") {
    const { temp, rain, wind } = weatherContext(state.data?.weather, period);
    const signature = JSON.stringify([temp, rain, wind, period, alternate]);
    if (!animate && outfitSnapshot?.clothes === clothes && outfitSnapshot.signature === signature) return;
    outfitSnapshot = { clothes, signature };
    const wet = rain >= 50;
    const windy = wind >= 35;
    const hasWeather = Number.isFinite(temp);
    const tone = wet ? "rain" : windy ? "wind" : !hasWeather ? "neutral" : temp <= 14 ? "cold" : "warm";
    const hero = $("wardrobe-looks");
    hero.dataset.weather = tone;
    hero.dataset.period = period;
    $("outfit-temperature").textContent = hasWeather ? deg(temp) + "°" : "";
    const weatherIcons = { rain: "rain", wind: "wind", neutral: "cloud", cold: "snow", warm: "sun-light" };
    $("outfit-weather-icon").setAttribute("href", "#i-" + weatherIcons[tone]);
    const pose = ({ rain: "rain", cold: "cold", warm: "sunny" })[tone] ?? "thinking";
    const portrait = "/app/mascot/" + pose + "-still.webp";
    if ($("outfit-tecki").getAttribute("src") !== portrait) $("outfit-tecki").src = portrait;
    $("outfit-weather").textContent = hasWeather
      ? [period === "evening" ? "После 21:00 до " + deg(temp) + "°" : "До " + deg(temp) + "° в ближайшие часы",
        rain > 0 && "Дождь до " + rain + "%", wind && "Ветер до " + wind + " км/ч"]
        .filter(Boolean).join(" · ")
      : "Прогноз недоступен";
    const needsLayer = wet || windy || temp <= 14;
    const slots = ["top", "bottom", "shoes", ...(needsLayer ? ["layer"] : [])];
    const groups = slots.map((category) => clothes.filter((item) => item.category === category)
      .sort((a, b) => score(b, category) - score(a, category)));
    function score(item, category) {
      let target = temp <= 8 ? 3 : temp >= 19 ? 1 : 2;
      if (category === "layer" && windy) target = Math.max(2, target);
      const protection = wet && (category === "layer" || category === "shoes") && item.rain ? 5 : 0;
      return protection - Math.abs(item.warmth - target) * 2 + (item.favorite ? 0.5 : 0);
    }

    const container = $("outfits");
    container.replaceChildren();
    if (!clothes.length) {
      $("outfit-message").textContent = outfitMessage([], [], { wet, windy, temp });
      return;
    }

    const missing = [];
    const picks = [];
    groups.forEach((group, slot) => {
      const category = slots[slot];
      if (!group.length) {
        missing.push("«" + categories[category] + "»");
        return;
      }
      const preferred = group.find((item) => item.photo === swaps.get(category));
      const second = group[1];
      const canAlternate = second && score(group[0], category) - score(second, category) <= 2;
      picks.push({ category, group, item: preferred ?? (alternate && canAlternate ? second : group[0]) });
    });
    const items = picks.map((pick) => pick.item);
    if (picks.length) container.append(lookStack(picks, animate));
    const reasons = lookReasons({ wet, windy, temp });
    if (picks.length && reasons) container.append(reasons);
    const message = outfitMessage(items, missing, { wet, windy, temp });
    if ($("outfit-message").textContent !== message) $("outfit-message").textContent = message;
    if (groups.some((group, slot) => group.length > 1 && score(group[0], slots[slot]) - score(group[1], slots[slot]) <= 2)) {
      const cycle = button(alternate ? "Первый вариант" : "Другой образ", () => {
        alternate = !alternate;
        swaps.clear();
        renderOutfits("all");
        $("wardrobe-cycle")?.focus({ preventScroll: true });
      }, "wardrobe-action outfit-cycle");
      cycle.append(icon("refresh-double"));
      cycle.id = "wardrobe-cycle";
      container.append(cycle);
    }
  }

  function openEditor(item = null) {
    editing = item;
    editorSession += 1;
    const form = $("wardrobe-form");
    form.reset();
    $("wardrobe-status").textContent = "";
    $("wardrobe-form-title").textContent = item ? "Изменить вещь" : "Добавить вещь";
    $("wardrobe-remove").hidden = !item;
    $("clothing-photo").required = !item;
    if (item) {
      $("clothing-name").value = item.name;
      $("clothing-category").value = item.category;
      $("clothing-warmth").value = item.warmth;
      $("clothing-rain").checked = item.rain;
    }
    form.hidden = false;
    $("clothing-name").focus({ preventScroll: true });
    form.scrollIntoView({ block: "start" });
  }

  function closeEditor() {
    editing = null;
    editorSession += 1;
    $("wardrobe-form").hidden = true;
  }

  const reelItems = new WeakMap();

  function toggleFavorite(item) {
    try {
      const next = { ...item, favorite: !item.favorite };
      save(clothes.map((entry) => entry === item ? next : entry));
      if (editing === item) editing = next;
      render();
      $("clothes").querySelector('.closet-star[data-photo="' + CSS.escape(item.photo.slice(-40)) + '"]')?.focus({ preventScroll: true });
    } catch (_) {
      toast("Не удалось обновить избранное.");
    }
  }

  function focusItem(row, item) {
    const focus = row.querySelector(".closet-focus");
    if (focus.dataset.photo === item.photo.slice(-40)) return;
    focus.dataset.photo = item.photo.slice(-40);
    const text = el("div", "closet-focus-text");
    text.append(el("strong", "", item.name), el("small", "", [warmthLabels[item.warmth], item.rain && "Для дождя"].filter(Boolean).join(" · ")));
    const edit = button("Изменить", () => openEditor(item), "closet-edit");
    edit.setAttribute("aria-label", "Изменить вещь: " + item.name);
    const favorite = button(item.favorite ? "★" : "☆", () => toggleFavorite(item), "closet-star");
    favorite.dataset.photo = item.photo.slice(-40);
    favorite.setAttribute("aria-pressed", String(Boolean(item.favorite)));
    favorite.setAttribute("aria-label", "Избранное: " + item.name);
    focus.replaceChildren(text, edit, favorite);
  }

  // Each category is a reel: the piece in the middle is large and named below, its neighbours shrink and fade.
  function updateReel(reel) {
    const cards = [...reel.children];
    if (!reel.clientWidth || !cards.length) return;
    if (!reel.dataset.placed) {
      reel.dataset.placed = "1";
      const start = cards[Math.min(1, cards.length - 1)];
      if (cards.length > 2) reel.scrollLeft = start.offsetLeft + start.offsetWidth / 2 - reel.clientWidth / 2;
    }
    const center = reel.scrollLeft + reel.clientWidth / 2;
    let closest = 0;
    let nearest = Infinity;
    cards.forEach((card, index) => {
      const distance = Math.abs(card.offsetLeft + card.offsetWidth / 2 - center);
      if (distance < nearest) {
        closest = index;
        nearest = distance;
      }
      const ratio = Math.min(distance / card.offsetWidth, 1);
      card.style.setProperty("--piece-scale", reducedMotion.matches ? "1" : (1 - ratio * 0.42).toFixed(3));
      card.style.setProperty("--piece-fade", (1 - ratio * 0.62).toFixed(3));
      card.setAttribute("aria-current", String(false));
    });
    cards[closest].setAttribute("aria-current", "true");
    focusItem(reel.closest(".closet-row"), reelItems.get(reel)[closest]);
  }

  function updateRail() {
    if (scrollFrame) return;
    scrollFrame = requestAnimationFrame(() => {
      scrollFrame = 0;
      for (const reel of $("clothes").querySelectorAll(".closet-reel")) updateReel(reel);
    });
  }

  function centerCard(reel, card) {
    reel.scrollTo({
      left: card.offsetLeft + card.offsetWidth / 2 - reel.clientWidth / 2,
      behavior: reducedMotion.matches ? "instant" : "smooth",
    });
  }

  function closetRow(category, items) {
    const row = el("section", "closet-row");
    const head = el("header", "closet-head");
    head.append(el("h3", "", categories[category]), el("span", "", String(items.length)));
    const reel = el("div", "closet-reel");
    reel.tabIndex = 0;
    reel.setAttribute("role", "listbox");
    reel.setAttribute("aria-label", categories[category] + ": листай, чтобы выбрать вещь");
    reelItems.set(reel, items);
    for (const item of items) {
      const card = el("button", "closet-item");
      card.type = "button";
      card.tabIndex = -1;
      card.setAttribute("role", "option");
      card.setAttribute("aria-label", item.name);
      const image = el("img");
      image.src = item.photo;
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      card.append(image);
      card.addEventListener("click", () => centerCard(reel, card));
      reel.append(card);
    }
    reel.addEventListener("scroll", () => {
      if (reel.dataset.frame) return;
      reel.dataset.frame = "1";
      requestAnimationFrame(() => {
        delete reel.dataset.frame;
        updateReel(reel);
      });
    }, { passive: true });
    reel.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const current = [...reel.children].findIndex((card) => card.getAttribute("aria-current") === "true");
      const next = reel.children[Math.max(0, Math.min(reel.children.length - 1, current + (event.key === "ArrowLeft" ? -1 : 1)))];
      if (next) centerCard(reel, next);
    });
    row.append(head, reel, el("div", "closet-focus"));
    return row;
  }

  function renderCatalog() {
    const query = $("wardrobe-search").value.trim().toLocaleLowerCase("ru");
    if (catalogSnapshot?.clothes === clothes && catalogSnapshot.filter === filter && catalogSnapshot.query === query) {
      updateRail();
      return;
    }
    const keepPosition = catalogSnapshot?.filter === filter && catalogSnapshot?.query === query;
    catalogSnapshot = { clothes, filter, query };
    const visible = clothes.filter((item) => (filter === "all"
      || (filter === "favorites" ? item.favorite : item.category === filter))
      && item.name.toLocaleLowerCase("ru").includes(query));
    const shelf = $("clothes");
    const offsets = new Map(keepPosition
      ? [...shelf.querySelectorAll(".closet-row")].map((row) => [row.dataset.category, row.querySelector(".closet-reel").scrollLeft])
      : []);
    shelf.replaceChildren();
    $("wardrobe-count").textContent = "Вещей: " + (visible.length === clothes.length ? clothes.length : visible.length + " из " + clothes.length);
    if (!visible.length) shelf.append(el("p", "mu", clothes.length ? "По этому фильтру ничего нет." : "Здесь появятся фотографии твоих вещей."));
    for (const category of ["layer", "top", "bottom", "shoes"]) {
      const items = visible.filter((item) => item.category === category);
      if (!items.length) continue;
      const row = closetRow(category, items);
      row.dataset.category = category;
      shelf.append(row);
      if (offsets.has(category)) {
        const reel = row.querySelector(".closet-reel");
        reel.dataset.placed = "1";
        reel.scrollLeft = offsets.get(category);
      }
    }
    updateRail();
  }

  function render() {
    renderOutfits();
    renderCatalog();
  }

  function validItem(item) {
    return item && Object.hasOwn(categories, item.category)
      && typeof item.name === "string" && item.name.trim().length > 0 && item.name.length <= 60
      && [1, 2, 3].includes(item.warmth) && typeof item.rain === "boolean"
      && typeof item.photo === "string" && item.photo.length <= 750000
      && /^data:image\/(webp|png);base64,[A-Za-z0-9+/]+=*$/.test(item.photo);
  }

  function mergeCatalog(catalog) {
    const photos = new Set(clothes.map((item) => item.photo));
    const added = [];
    for (const { name, category, warmth, rain, photo, favorite } of catalog.items) {
      if (photos.has(photo)) continue;
      photos.add(photo);
      added.push({ name, category, warmth, rain, photo, favorite: favorite === true });
    }
    if (added.length) {
      save([...clothes, ...added]);
      render();
    }
    return added.length;
  }

  async function refreshSeedPhotos(catalog) {
    const byHash = new Map(catalog.items.map((item) => [item.previousPhotoHash, item.photo]));
    const replacements = new Map();
    const encoder = new TextEncoder();
    await Promise.all(clothes.map(async ({ photo }) => {
      const digest = await crypto.subtle.digest("SHA-256", encoder.encode(photo));
      const hash = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
      const replacement = byHash.get(hash);
      if (replacement && replacement !== photo) replacements.set(photo, replacement);
    }));
    if (!replacements.size) return 0;
    const existing = new Set(clothes.map(({ photo }) => photo));
    let nextEditing = editing;
    let count = 0;
    const next = clothes.map((item) => {
      const replacement = replacements.get(item.photo);
      if (!replacement || existing.has(replacement)) return item;
      const updated = { ...item, photo: replacement };
      if (editing === item) nextEditing = updated;
      existing.add(replacement);
      count += 1;
      return updated;
    });
    if (count) {
      save(next);
      editing = nextEditing;
      for (const [category, photo] of swaps) {
        if (replacements.has(photo)) swaps.set(category, replacements.get(photo));
      }
      render();
    }
    return count;
  }

  async function seed() {
    if (loadingSeed || !tg?.initData) return;
    const status = $("wardrobe-import-status");
    try {
      const seeded = localStorage.getItem(key + "-seeded");
      if (seeded === "2") return;
      loadingSeed = true;
      const response = await post({ mode: "wardrobe_seed" });
      if (!response.ok) return;
      const catalog = await response.json();
      if (catalog?.version !== 1 || !Array.isArray(catalog.items) || !catalog.items.every(validItem)) return;
      const corrected = catalog.items.length > 0
        && catalog.items.every((item) => /^[a-f0-9]{64}$/.test(item.previousPhotoHash));
      if (seeded && !corrected) return;
      const refreshed = corrected ? await refreshSeedPhotos(catalog) : 0;
      const added = seeded ? 0 : mergeCatalog(catalog);
      localStorage.setItem(key + "-seeded", corrected ? "2" : "1");
      if (added) status.textContent = "Добавлено вещей: " + added + ".";
      else if (refreshed) status.textContent = "Обновлены фотографии вещей: " + refreshed + ".";
    } catch (_) {
      status.textContent = "Не удалось загрузить личный каталог. Открой гардероб ещё раз.";
    } finally {
      loadingSeed = false;
    }
  }

  async function importCatalog(input) {
    const file = input.files[0];
    if (!file) return;
    const status = $("wardrobe-import-status");
    input.disabled = true;
    try {
      if (file.size > 12_000_000) throw new Error("Файл каталога слишком большой.");
      const catalog = JSON.parse(await file.text());
      if (catalog?.version !== 1 || !Array.isArray(catalog.items)
          || !catalog.items.length || !catalog.items.every(validItem)) {
        throw new Error("Файл не похож на каталог Tecki.");
      }
      const count = mergeCatalog(catalog);
      status.textContent = count ? "Добавлено вещей: " + count + "." : "Эти вещи уже в гардеробе.";
    } catch (error) {
      status.textContent = error.name === "QuotaExceededError" ? "Закончилось место для фотографий."
        : error instanceof SyntaxError ? "Не удалось прочитать файл каталога." : error.message;
    } finally {
      input.value = "";
      input.disabled = false;
    }
  }

  function setup() {
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "[]");
      if (Array.isArray(saved)) clothes = saved.filter(validItem);
    } catch (_) { /* Storage may be disabled in the webview. */ }
    $("wardrobe-open").addEventListener("click", () => showView("wardrobe"));
    const sections = $("view-wardrobe").querySelectorAll("[data-wardrobe-section]");
    for (const control of sections) control.addEventListener("click", () => {
      for (const tab of sections) {
        const selected = tab === control;
        tab.setAttribute("aria-pressed", String(selected));
        $(tab.getAttribute("aria-controls")).hidden = !selected;
      }
      updateRail();
    });
    window.addEventListener("resize", updateRail);
    $("wardrobe-import").addEventListener("change", (event) => importCatalog(event.currentTarget));
    $("wardrobe-add").addEventListener("click", () => openEditor());
    const picker = $("outfit-picker");
    $("outfit-picker-close").addEventListener("click", () => picker.close());
    picker.addEventListener("close", () => {
      $("outfits").querySelector('[data-swap="' + pickerCategory + '"]')?.focus({ preventScroll: true });
    });
    $("wardrobe-cancel").addEventListener("click", () => {
      closeEditor();
      $("wardrobe-add").focus();
    });
    $("wardrobe-search").addEventListener("input", renderCatalog);
    const filters = $("wardrobe-filters");
    for (const [value, name] of Object.entries({ all: "Все", ...categories, favorites: "Избранное" })) {
      const control = button(name, () => {
        filter = value;
        for (const chip of filters.children) chip.setAttribute("aria-pressed", String(chip === control));
        renderCatalog();
      });
      control.setAttribute("aria-pressed", String(value === filter));
      filters.append(control);
    }
    const periods = $("view-wardrobe").querySelectorAll("[data-outfit-period]");
    for (const control of periods) control.addEventListener("click", () => {
      period = control.dataset.outfitPeriod;
      swaps.clear();
      alternate = false;
      for (const chip of periods) chip.setAttribute("aria-pressed", String(chip === control));
      renderOutfits("all");
    });
    $("wardrobe-export").addEventListener("click", () => {
      if (!clothes.length) {
        $("wardrobe-import-status").textContent = "Сначала добавь вещи.";
        return;
      }
      const url = URL.createObjectURL(new Blob([JSON.stringify({ version: 1, items: clothes })], { type: "application/json" }));
      const link = el("a");
      link.href = url;
      link.download = "tecki-wardrobe.json";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30_000);
    });

    const remove = button("Удалить вещь", () => {
      if (!editing || !window.confirm("Убрать вещь «" + editing.name + "» из гардероба?")) return;
      try {
        save(clothes.filter((entry) => entry !== editing));
        closeEditor();
        render();
        $("wardrobe-add").focus();
        toast("Вещь удалена.");
      } catch (_) {
        $("wardrobe-status").textContent = "Не удалось удалить вещь.";
      }
    });
    remove.id = "wardrobe-remove";
    const form = $("wardrobe-form");
    form.insertBefore(remove, $("wardrobe-status"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = form.querySelector('button[type="submit"]');
      const status = $("wardrobe-status");
      const file = $("clothing-photo").files[0];
      const name = $("clothing-name").value.trim();
      const original = editing;
      const session = editorSession;
      if ((!file && !original) || !name || submit.disabled) return;
      const fields = {
        name, category: $("clothing-category").value,
        warmth: Number($("clothing-warmth").value), rain: $("clothing-rain").checked,
      };
      submit.disabled = true;
      status.textContent = file ? "Подготавливаю фото…" : "";
      try {
        const image = file ? await photo(file) : editing.photo;
        if (session !== editorSession) return;
        if (clothes.some((item) => item !== editing && item.photo === image)) {
          status.textContent = "Это фото уже есть в гардеробе.";
          return;
        }
        const updated = { ...editing, ...fields, photo: image };
        save(original ? clothes.map((item) => item === editing ? updated : item) : [...clothes, updated]);
        closeEditor();
        render();
        $("wardrobe-add").focus();
        toast(original ? "Изменения сохранены." : "Вещь добавлена.");
      } catch (error) {
        if (session !== editorSession) return;
        status.textContent = error.name === "QuotaExceededError" ? "Закончилось место для фотографий."
          : file?.size > 20 * 1024 * 1024 ? error.message : "Не удалось сохранить вещь. Для фото попробуй JPG, PNG или WebP.";
      } finally {
        submit.disabled = false;
      }
    });
  }

  return { setup, render, seed };
})();
