# Tecki: a sixth-former's morning dashboard in Telegram

Русская версия: [README.ru.md](README.ru.md)

A Telegram bot and Mini App that reads a student's school and personal Gmail, Google Calendar,
Google Classroom and the weather, and turns them into one calm morning message, a live dashboard
and a chat assistant that can answer "what's due by Friday?". Built for an IB student at a UK
boarding school; everything personal is configuration.

It runs on Vercel (Python functions + cron), so the laptop can stay closed.

<p>
  <img src="docs/today-light.png" width="300" alt="Today tab in the morning: weather, what to take, next lesson, Tecki's summary">
  <img src="docs/today-dark.png" width="300" alt="Evening view in dark theme: tomorrow's train and test, Tecki resting">
</p>

## What's interesting in here

* **Exactly-once morning message on a UTC cron.** Vercel cron is UTC and London switches between
  GMT and BST, so two crons fire. `scheduler.py` checks local time and takes an atomic Redis lock
  `sent:<date>`; the second call sees it and stays quiet. A failed send releases the lock so the next
  call retries.
* **Read-only mail with prompt-injection hygiene.** Gmail is queried for sender, subject and Gmail's
  snippet only; the client can only GET. Codes, card, account, IBAN and sort-code numbers are masked
  (`sanitize.py`), mail labelled *Authenticator* is skipped, and mail text is passed to the model as
  data inside a `<data>` tag that the prompts tell it never to obey.
* **A Mini App that only its owner can open.** `/api/app` verifies Telegram `initData` with the bot
  token and checks the user id against `TELEGRAM_CHAT_ID`; everyone else gets 403. Nothing from the
  mailbox is cached in the browser.
* **Claude as a read-only agent** (`dashboard/ai/`): morning triage of mail and calendar, chat with
  tool use over both mailboxes and the calendar, photo of a worksheet → deadlines and reminder
  suggestions, and `/task` background jobs (up to 10 minutes) that may read full text of school mail
  and school Google Drive files only. Without an API key everything falls back to plain rules.
* **Reminders that notice trains.** Every hour it scans the next two days of calendar for trips
  (train, LNER, station, вокзал…), works out station codes and schedules a reminder the evening
  before and an hour before departure, with a button to the live National Rail board.
* **Picture cards.** Answers about the day, weather and deadlines come as images drawn with Pillow
  (`dashboard/cards/`), with data taken from the timetable, calendar and Open-Meteo, never from model text.
* **Tecki, the companion.** A dachshund in the Mini App whose pose follows real context: reading,
  thinking during a request, packing 15 minutes before a lesson, a backpack before today's train,
  an umbrella when the next hour has rain, resting after 18:00. One-shot animations, then a long rest;
  static frames under `prefers-reduced-motion` (`public/app/companion.js`).
* **School timetable with A/B weeks**, term dates and half-terms in `dashboard/school.py`, so
  "what's next?" works without a calendar feed.
* **Wardrobe tab**: a small outfit planner kept on the phone (`public/app/wardrobe.js`).

## Layout

| Path | What |
|---|---|
| `api/` | Vercel functions: `morning`, `telegram` (webhook), `app` (Mini App), `remind`, `tick`, `task` |
| `dashboard/sources/` | Gmail, Calendar, Classroom, Drive (for `/task`), Open-Meteo |
| `dashboard/sanitize.py` | masking and escaping |
| `dashboard/rank.py`, `render.py`, `summary.py` | rules for "Today" and the message text |
| `dashboard/scheduler.py` | "not before 06:50, at most once a day" |
| `dashboard/bot.py` | bot commands |
| `dashboard/ai/` | Claude: triage, chat agent and tools, reminders, background tasks, memory |
| `dashboard/cards/` | picture cards (Pillow) |
| `public/app/` | the Mini App (plain JS, no build step) |
| `scripts/` | setup: secrets, Google sign-in, Vercel env, webhook, local preview |
| `tests/` | 218 pytest + 20 node tests, all on fake data |

## Try it locally (no accounts needed)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
node --test tests/*.test.cjs
.venv/bin/python scripts/preview_dashboard.py 4317
```

Then open http://127.0.0.1:4317/app (add `?theme=dark&at=19:00` for the evening view). The preview
uses demo data and a stand-in for Telegram: no Google, no Claude.

## Make it yours

Personal settings come from environment variables; the defaults in `dashboard/config.py` are
placeholders.

| Variable | Meaning | Example |
|---|---|---|
| `SCHOOL_NAME` | school name used in AI prompts | `Example College` |
| `SCHOOL_DOMAIN` | school mail domain | `school.example.org` |
| `SCHOOL_ADDRESSES` | your school addresses, comma separated | `student@school.example.org` |
| `PERSONAL_EMAIL` | personal Gmail, for "Open in Gmail" buttons | `me@example.com` |
| `HOME_PLACE`, `HOME_LAT`, `HOME_LON` | town for the weather | `York`, `53.96`, `-1.08` |
| `HOME_STATION_PATTERN`, `HOME_STATION_CODE` | your station (regex, National Rail code) | `york`, `YRK` |
| `PUBLIC_URL` | deployment address; the Mini App lives at `<PUBLIC_URL>/app` | `https://…vercel.app` |

Secrets (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, Google OAuth, Upstash Redis, optional
`ANTHROPIC_API_KEY`) are listed in `.env.example`. They are read from the environment, then `.env`,
then the macOS Keychain, and are never printed. `dashboard/school.py` holds a sample timetable with
made-up teachers: replace it with yours. The interface and prompts are in Russian.

Full setup (BotFather, Google Cloud OAuth, Vercel, Redis, webhook, Classroom) is in
[README.ru.md](README.ru.md).

## Third-party

Iconoir and Framework7 Icons (MIT), Phosphor icons (MIT), Commissioner font (SIL OFL 1.1),
weather from [Open-Meteo](https://open-meteo.com).

## License

MIT
