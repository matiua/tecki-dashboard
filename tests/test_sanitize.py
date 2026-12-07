import pytest

from dashboard.sanitize import clean_mail_text, esc, mask_sensitive


@pytest.mark.parametrize(
    "raw, hidden",
    [
        ("Card 4111 1111 1111 1234 charged", "4111 1111"),
        ("card 4111-1111-1111-1234", "4111-1111"),
        ("Your code is 482913", "482913"),
        ("Ваш код 554 120", "554 120"),
        ("Code: 7781", "7781"),
        ("PIN 0000 for card", "0000"),
        ("account 12345678.", "12345678"),
        ("sort code 12-34-56", "12-34-56"),
        ("IBAN GB29 NWBK 6016 1331 9268 19", "NWBK 6016"),
        ("код подтверждения: 12-34", "12-34"),
        ("login code G-123456", "123456"),
    ],
)
def test_masks_sensitive_numbers(raw, hidden):
    assert hidden not in mask_sensitive(raw)


def test_card_keeps_last_four():
    assert mask_sensitive("4111 1111 1111 1234") == "•••1234"


@pytest.mark.parametrize("text", ["Meet at 18:00", "£1,234.56 refund", "Year 2026 plan", "Room 12"])
def test_leaves_ordinary_text(text):
    assert mask_sensitive(text) == text


def test_clean_unescapes_and_shortens():
    out = clean_mail_text("Tom &amp; Jerry " + "x" * 300, 50)
    assert out.startswith("Tom & Jerry")
    assert len(out) == 50 and out.endswith("…")


def test_esc_neutralises_html():
    assert esc("<b>hi</b> & <a href=x>") == "&lt;b&gt;hi&lt;/b&gt; &amp; &lt;a href=x&gt;"
