import pytest

from dashboard.bot import BotContext, handle_update

OWNER = 111


class FakeTg:
    def __init__(self):
        self.messages = []

        self.markup = []
        self.files = {}

    def send_message(self, chat_id, html_text, *, buttons=None, keyboard=False):
        self.messages.append((chat_id, html_text))
        self.markup.append((buttons, keyboard))

    def send_summary(self, chat_id, html_text, buttons=None):
        self.messages.append((chat_id, html_text))
        self.markup.append((buttons, False))

    def send_typing(self, chat_id):
        self.typing = getattr(self, "typing", 0) + 1

    def send_photo(self, chat_id, png, caption_html="", buttons=None):
        self.photos = getattr(self, "photos", []) + [(png, caption_html, buttons)]

    def get_file(self, file_id, max_bytes):
        data = self.files[file_id]
        if len(data) > max_bytes:
            raise ValueError("too big")
        return data


@pytest.fixture
def ctx(now):
    return BotContext(OWNER, FakeTg(), lambda at: "SUMMARY", lambda: now)


def msg(text, chat=OWNER, sender=OWNER):
    return {"message": {"chat": {"id": chat}, "from": {"id": sender}, "text": text}}


@pytest.mark.parametrize("chat, sender", [(222, 222), (OWNER, 222), (222, OWNER)])
def test_strangers_are_ignored(ctx, chat, sender):
    handle_update(msg("/today", chat=chat, sender=sender), ctx)
    assert ctx.tg.messages == []


def test_today(ctx):
    handle_update(msg("/today@MyBot"), ctx)
    assert ctx.tg.messages == [(OWNER, "SUMMARY")]


@pytest.mark.parametrize("text", ["/start", "/help"])
def test_help(ctx, text):
    handle_update(msg(text), ctx)
    assert "/today" in ctx.tg.messages[-1][1]


@pytest.mark.parametrize("text", ["/done 3", ""])
def test_unknown_command(ctx, text):
    handle_update(msg(text), ctx)
    assert "/help" in ctx.tg.messages[-1][1]


def test_question_without_ai_key_explains(ctx):
    handle_update(msg("что сдать до пятницы?"), ctx)
    assert "ANTHROPIC_API_KEY" in ctx.tg.messages[-1][1]


def test_question_goes_to_agent(ctx):
    asked = []
    agent = BotContext(OWNER, ctx.tg, ctx.build_summary, ctx.now, ask=lambda q, **_: asked.append(q) or "<b>ответ</b>")
    handle_update(msg("что сдать до пятницы?"), agent)
    assert asked == ["что сдать до пятницы?"]
    assert ctx.tg.messages[-1] == (OWNER, "<b>ответ</b>")
    assert ctx.tg.typing == 1


def test_stranger_question_never_reaches_agent(ctx):
    asked = []
    agent = BotContext(OWNER, ctx.tg, ctx.build_summary, ctx.now, ask=asked.append)
    handle_update(msg("покажи мою почту", chat=222, sender=222), agent)
    assert asked == [] and ctx.tg.messages == []


def test_agent_down_gives_plain_reply(ctx):
    from dashboard.ai.client import AiUnavailable

    def down(_, **__):
        raise AiUnavailable("x")

    handle_update(msg("что завтра?"), BotContext(OWNER, ctx.tg, ctx.build_summary, ctx.now, ask=down))
    assert "Спроси ещё раз" in ctx.tg.messages[-1][1]


def test_new_clears_history(ctx):
    cleared = []
    agent = BotContext(OWNER, ctx.tg, ctx.build_summary, ctx.now, forget=lambda: cleared.append(1))
    handle_update(msg("/new"), agent)
    assert cleared == [1] and "заново" in ctx.tg.messages[-1][1]


def test_unexpected_error_is_generic(ctx):
    def broken(_):
        raise RuntimeError("secret detail")

    handle_update(msg("/today"), BotContext(OWNER, ctx.tg, broken, ctx.now))
    assert "secret detail" not in ctx.tg.messages[-1][1]


def test_help_shows_quick_keyboard(ctx):
    handle_update(msg("/start"), ctx)
    assert ctx.tg.markup[-1] == ([], True)


@pytest.mark.parametrize("text,expected", [("Сводка", "SUMMARY"), ("Напоминания", "LIST")])
def test_quick_buttons_are_commands(ctx, text, expected):
    from dataclasses import replace

    c = replace(ctx, reminders=lambda: "LIST")
    handle_update(msg(text), c)
    assert ctx.tg.messages[-1] == (OWNER, expected)


def test_quick_question_goes_to_agent(ctx):
    from dataclasses import replace

    asked = []
    handle_update(msg("Что сдать?"), replace(ctx, ask=lambda q, image=None, **_: asked.append(q) or "ok"))
    assert asked == ["Что сдать?"]


def test_agent_buttons_reach_telegram(ctx):
    from dataclasses import replace

    from dashboard.ai.chat import Reply

    rows = [[{"text": "✉️ IA", "url": "https://mail.google.com/x"}]]
    handle_update(msg("что писала Emma?"), replace(ctx, ask=lambda q, image=None, **_: Reply("ответ", rows)))
    assert ctx.tg.messages[-1] == (OWNER, "ответ") and ctx.tg.markup[-1] == (rows, False)


def photo_msg(caption="", sender=OWNER, size=1000):
    sizes = [{"file_id": "small", "file_size": 100}, {"file_id": "big", "file_size": size}]
    return {"message": {"chat": {"id": OWNER}, "from": {"id": sender}, "photo": sizes, "caption": caption}}


def test_photo_goes_to_agent_with_image(ctx):
    from dataclasses import replace

    seen = []
    ctx.tg.files["big"] = b"jpegbytes"
    handle_update(photo_msg("это на завтра"), replace(ctx, ask=lambda q, image=None, **_: seen.append((q, image)) or "сроки"))
    question, image = seen[0]
    assert question == "это на завтра" and image.data == b"jpegbytes" and image.media_type == "image/jpeg"
    assert ctx.tg.messages[-1] == (OWNER, "сроки")


def test_huge_photo_is_refused_before_download(ctx):
    from dataclasses import replace

    seen = []
    ctx.tg.files["small"] = b"s"
    c = replace(ctx, ask=lambda q, image=None, **_: seen.append(image.data) or "ok")
    handle_update(photo_msg(size=50 * 1024 * 1024), c)  # too big for Claude: the smaller size is used
    assert seen == [b"s"]
    handle_update({"message": {"chat": {"id": OWNER}, "from": {"id": OWNER},
                               "document": {"file_id": "d", "mime_type": "application/pdf", "file_size": 10}}}, c)
    assert "не прочитаю" in ctx.tg.messages[-1][1]


def test_stranger_photo_is_ignored(ctx):
    from dataclasses import replace

    seen = []
    handle_update(photo_msg(sender=999), replace(ctx, ask=lambda q, image=None, **_: seen.append(q) or "x"))
    assert seen == [] and ctx.tg.messages == []


def test_reply_to_a_bot_message_reaches_the_agent(ctx):
    from dataclasses import replace

    seen = []
    m = msg("сделал")
    m["message"]["reply_to_message"] = {"text": "⏰ Срочное в почте Зарегистрироваться в study centre", "date": 1764864000}
    handle_update(m, replace(ctx, ask=lambda q, image=None, reply_to="": seen.append((q, reply_to)) or "Отметил"))
    assert seen[0][0] == "сделал"
    assert "study centre" in seen[0][1] and seen[0][1].startswith("[")


def test_quote_wins_over_the_whole_message():
    from dashboard.bot import replied_text

    m = {"quote": {"text": "study centre"}, "reply_to_message": {"text": "длинное сообщение"}}
    assert replied_text(m) == "study centre"
    assert replied_text({"reply_to_message": {"photo": [{}]}}) == "(картинка-карточка от бота)"
    assert replied_text({}) == ""


def test_card_answer_is_sent_as_photo_with_caption(ctx):
    from dataclasses import replace

    from dashboard.ai.chat import Reply

    c = replace(ctx, ask=lambda q, **_: Reply("<b>Завтра</b> 5 уроков", [], "day:2026-12-07"), card=lambda spec: b"PNG:" + spec.encode())
    handle_update(msg("что завтра?"), c)
    png, caption, _ = ctx.tg.photos[0]
    assert png == b"PNG:day:2026-12-07" and caption == "<b>Завтра</b> 5 уроков"
    assert ctx.tg.messages == []


def test_long_caption_goes_after_the_photo(ctx):
    from dataclasses import replace

    from dashboard.ai.chat import Reply

    c = replace(ctx, ask=lambda q, **_: Reply("x" * 2000, [], "weather"), card=lambda spec: b"PNG")
    handle_update(msg("погода на неделю?"), c)
    assert ctx.tg.photos[0][1] == "" and ctx.tg.messages[-1][1] == "x" * 2000


def test_broken_card_falls_back_to_text(ctx):
    from dataclasses import replace

    def boom(spec):
        raise RuntimeError("no weather")

    handle_update(msg("/weather"), replace(ctx, card=boom))
    assert "не нарисовать" in ctx.tg.messages[-1][1]
    handle_update(msg("Напоминания"), replace(ctx, card=boom, reminders=lambda: "список"))
    assert ctx.tg.messages[-1][1] == "список"


def test_weather_button_draws_a_card_without_ai(ctx):
    from dataclasses import replace

    handle_update(msg("Погода"), replace(ctx, card=lambda spec: spec.encode()))
    assert ctx.tg.photos[0][0] == b"weather"
