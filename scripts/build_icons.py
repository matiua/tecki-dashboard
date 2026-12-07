"""Put the Iconoir icons (public/app/icons/*.svg, MIT) into index.html as one inline sprite.

Inline because the page's CSP allows no external SVG; run after adding an icon:
.venv/bin/python scripts/build_icons.py
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "public/app/icons"
PAGE = ROOT / "public/app/index.html"
START, END = "<!-- icons:start -->", "<!-- icons:end -->"


def symbol(path: Path) -> str:
    svg = path.read_text()
    body = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
    body = " ".join(body.split())
    return f'<symbol id="i-{path.stem}" viewBox="0 0 24 24">{body}</symbol>'


def main() -> None:
    symbols = "".join(symbol(p) for p in sorted(ICONS.glob("*.svg")))
    sprite = (f'{START}\n<svg class="sprite" aria-hidden="true" fill="none" stroke-width="1.6">'
              f"{symbols}</svg>\n{END}")
    html = PAGE.read_text()
    html = re.sub(re.escape(START) + ".*?" + re.escape(END), sprite, html, flags=re.S)
    PAGE.write_text(html)
    print(f"{len(list(ICONS.glob('*.svg')))} icons")


if __name__ == "__main__":
    main()
