"""Telegram commands. Only the owner's chat is answered; everyone else is ignored."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Protocol

log = logging.getLogger("dashboard")

HELP = (
    "Привет! Утром в 06:50 кидаю сводку на день, а днём пишу, если в почте что-то горит.\n\n"
    "Спрашивай как другу, например:\n"
    "• что мне сдать до пятницы?\n"
    "• что писала Emma Lowe?\n"
    "• напомни в 18:00 доделать IA\n\n"
    "Скинь фото листка с заданием или расписания, выпишу сроки и предложу напоминания.\n"
    "Отвечай свайпом на любое моё сообщение: «сделал», «а когда?», «подробнее». "
    "Пойму, о чём ты, и запомню, что сделано.\n\n"
    "/today: сводка прямо сейчас\n"
    "/reminders: мои напоминания\n"
    "/weather: погода карточкой\n"
    "/new: начать разговор с чистого листа\n"
    "/task: большая задача на пару минут, например\n"
    "<code>/task разбери письма учителей за месяц и составь план подготовки к экзаменам</code>\n"
    "или <code>/task найди в Drive всё по IA</code>\n"
    "Кнопка «Дашборд» внизу открывает всё подробно."
)
NO_AI = "Отвечать пока не могу: на сервере нет ключа Claude (ANTHROPIC_API_KEY). /today и дашборд работают."
AI_FAILED = "Что-то я завис и не ответил. Спроси ещё раз через минуту, а сводка есть в /today."


PHOTO_MAX_BYTES = 5 * 1024 * 1024  # Claude's limit for one image
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
QUICK = {"сводка": "/today", "напоминания": "/reminders", "погода": "/weather"}  # quick buttons that are commands
CAPTION_MAX = 1024


class Messenger(Protocol):
    def send_message(self, chat_id: int, html_text: str, *, buttons: Any = None, keyboard: bool = False) -> None: ...

    def send_summary(self, chat_id: int, html_text: str, buttons: Any = None) -> None: ...

    def send_typing(self, chat_id: int) -> None: ...

    def get_file(self, file_id: str, max_bytes: int) -> bytes: ...

    def send_photo(self, chat_id: int, png: bytes, caption_html: str = "", buttons: Any = None) -> None: ...


@dataclass(frozen=True)
class Reply:
    html: str
    buttons: list[list[dict[str, str]]] = field(default_factory=list)
    keyboard: bool = False  # show the quick-question keyboard (it stays until replaced)
    card: str | None = None  # a picture card to send with html as its caption (cards.build)


@dataclass(frozen=True)
class BotContext:
    owner_chat_id: int
    tg: Messenger
    build_summary: Callable[[datetime], Any]  # -> summary.Message (html + buttons)
    now: Callable[[], datetime]
    ask: Callable[..., Any] | None = None  # agent: (question, image=None) -> chat.Reply or HTML; None when no key
    forget: Callable[[], None] | None = None  # clears the chat history
    start_task: Callable[[str], str] | None = None  # big background task: goal -> reply text
    reminders: Callable[[], str] | None = None  # the list of reminders as Telegram HTML
    card: Callable[[str], bytes | None] | None = None  # card spec -> PNG; None where cards can't be drawn


def is_owner(message: dict[str, Any], owner_chat_id: int) -> bool:
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    return chat.get("id") == owner_chat_id and sender.get("id") == owner_chat_id


def handle_update(update: dict[str, Any], ctx: BotContext) -> None:
    message = update.get("message")
    if not isinstance(message, dict) or not is_owner(message, ctx.owner_chat_id):
        return  # silently ignore everyone else
    try:
        reply = _dispatch(message, ctx)
    except Exception as exc:  # noqa: BLE001 - report to the owner without details
        log.warning("command failed (%s)", type(exc).__name__)
        reply = "❌ Что-то сломалось. Подробности в логах Vercel."
    if isinstance(reply, str):
        reply = Reply(reply)
    if reply:
        send_reply(reply, ctx)


def _draw(spec: str, ctx: BotContext) -> bytes | None:
    if ctx.card is None:
        return None
    try:
        return ctx.card(spec)
    except Exception as exc:  # noqa: BLE001 - fall back to the text answer
        log.warning("card %s failed (%s)", spec.split(":")[0], type(exc).__name__)
        return None


def send_reply(reply: Reply, ctx: BotContext) -> None:
    """Text, or a card picture with the text as its caption (a long text goes after the picture)."""
    png = _draw(reply.card, ctx) if reply.card else None
    chat = ctx.owner_chat_id
    if png is None:
        html = reply.html
        if not html and reply.card == "reminders" and ctx.reminders:
            html = ctx.reminders()
        elif not html and reply.card:
            html = "Карточку сейчас не нарисовать: данные не загрузились. Глянь через минуту."
        if html:
            ctx.tg.send_message(chat, html, buttons=reply.buttons, keyboard=reply.keyboard)
        return
    if len(reply.html) <= CAPTION_MAX:
        ctx.tg.send_photo(chat, png, reply.html, reply.buttons or None)
        return
    ctx.tg.send_photo(chat, png)
    ctx.tg.send_message(chat, reply.html, buttons=reply.buttons)


def replied_text(message: dict[str, Any]) -> str:
    """What the student is answering: the quoted part, or the whole message he swiped to reply to."""
    quote = message.get("quote")
    if isinstance(quote, dict) and isinstance(quote.get("text"), str) and quote["text"].strip():
        return quote["text"]
    replied = message.get("reply_to_message")
    if not isinstance(replied, dict):
        return ""
    text = replied.get("text") or replied.get("caption") or ""
    if not text and replied.get("photo"):
        text = "(картинка-карточка от бота)"
    if replied.get("date"):
        from datetime import timezone

        from . import config

        at = datetime.fromtimestamp(int(replied["date"]), tz=timezone.utc).astimezone(config.TZ)
        text = f"[{at:%d.%m %H:%M}] {text}"
    return str(text)


def _image(message: dict[str, Any]) -> tuple[str, str] | None:
    """(file_id, media type) of a photo, or of an image sent as a file."""
    photos = message.get("photo")
    if isinstance(photos, list) and photos:
        fitting = [p for p in photos if isinstance(p, dict) and int(p.get("file_size") or 0) <= PHOTO_MAX_BYTES]
        if fitting:
            return str(fitting[-1].get("file_id", "")), "image/jpeg"  # sizes come smallest first
    doc = message.get("document")
    if isinstance(doc, dict) and doc.get("mime_type") in IMAGE_TYPES:
        if int(doc.get("file_size") or 0) <= PHOTO_MAX_BYTES:
            return str(doc.get("file_id", "")), str(doc["mime_type"])
    return None


def _photo(message: dict[str, Any], found: tuple[str, str], ctx: BotContext) -> Reply | str:
    if ctx.ask is None:
        return NO_AI
    from .ai.agent import Image
    from .ai.client import AiUnavailable

    ctx.tg.send_typing(ctx.owner_chat_id)
    try:
        data = ctx.tg.get_file(found[0], PHOTO_MAX_BYTES)
    except ValueError:
        return "Фото слишком большое. Скинь его обычным фото, не файлом."
    try:
        return _as_reply(ctx.ask((message.get("caption") or "").strip(), image=Image(found[1], data),
                                 reply_to=replied_text(message)))
    except AiUnavailable:
        return AI_FAILED


def _as_reply(answer: Any) -> Reply:
    if isinstance(answer, str):
        return Reply(answer)
    return Reply(getattr(answer, "html", ""), list(getattr(answer, "buttons", []) or []),
                 card=getattr(answer, "card", None))


def _dispatch(message: dict[str, Any], ctx: BotContext) -> Reply | str | None:
    found = _image(message)
    if found is not None:
        return _photo(message, found, ctx)
    if message.get("photo") or message.get("document"):
        return "Такой файл я не прочитаю. Скинь фото (JPEG, PNG) до 5 МБ."
    text = (message.get("text") or "").strip()
    text = QUICK.get(text.lower(), text)
    command = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text.startswith("/") else ""
    if command in ("/start", "/help"):
        return Reply(HELP, keyboard=True)
    if command == "/today":
        ctx.tg.send_typing(ctx.owner_chat_id)
        summary = ctx.build_summary(ctx.now())
        html = getattr(summary, "html", summary)
        ctx.tg.send_summary(ctx.owner_chat_id, html, getattr(summary, "buttons", None))
        return None
    if command == "/reminders":
        if ctx.card is not None:
            return Reply("", card="reminders")
        return ctx.reminders() if ctx.reminders else "Напоминания сейчас недоступны."
    if command == "/weather":
        return Reply("", card="weather")
    if command == "/new":
        if ctx.forget:
            ctx.forget()
        return "Начали заново. Спрашивайте."
    if command == "/task":
        goal = text.split(maxsplit=1)[1] if " " in text else ""
        if ctx.start_task is None:
            return NO_AI
        if not goal.strip():
            return "Напиши задачу после /task, например: /task найди в Drive всё по IA"
        return ctx.start_task(goal)
    if command or not text:
        return "Такой команды нет. /help покажет, что я умею."
    if ctx.ask is None:
        return NO_AI
    ctx.tg.send_typing(ctx.owner_chat_id)
    from .ai.client import AiUnavailable

    try:
        return _as_reply(ctx.ask(text, reply_to=replied_text(message)))
    except AiUnavailable:
        return AI_FAILED
