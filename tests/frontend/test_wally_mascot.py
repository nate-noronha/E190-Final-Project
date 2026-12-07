"""Wally mascot: pose assets, intro dialog markup, and no network/LLM calls in the intro."""
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "app"
TEMPLATE = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
IMG_DIR = ROOT / "static" / "img" / "wally"


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.ids, self.imgs = [], set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append(tag)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "img":
            self.imgs.append(a)


def _parse():
    c = _Collector()
    c.feed(TEMPLATE)
    return c


def test_every_referenced_wally_image_exists():
    refs = set(re.findall(r"/static/img/wally/([\w-]+\.webp)", TEMPLATE + JS))
    assert {"wave.webp", "face.webp", "blueprint.webp", "pensive.webp"} <= refs
    for name in refs:
        assert (IMG_DIR / name).is_file(), name


def test_intro_dialog_is_semantic_and_accessible():
    c = _parse()
    assert "div" not in c.tags
    assert {"wally-intro-modal", "wally-intro-title", "btn-wally-intro-start", "btn-meet-wally"} <= c.ids
    assert 'aria-labelledby="wally-intro-title"' in TEMPLATE
    # Every Wally image has an alt attribute (empty when the text beside it says it all).
    for img in c.imgs:
        if "/img/wally/" in (img.get("src") or ""):
            assert "alt" in img


def test_intro_runs_without_network_calls_and_survives_blocked_storage():
    start = JS.index("Meet Wally intro")
    end = JS.index('document.addEventListener("DOMContentLoaded"', start)
    intro_js = JS[start:end]
    assert "fetch(" not in intro_js
    # localStorage access is always wrapped in try/catch.
    assert intro_js.count("localStorage") == intro_js.count("try {")
    assert "maybeShowWallyIntro();" in JS


def test_wally_styles_use_tokens_and_respect_reduced_motion():
    assert "--wally-paper:" in CSS
    mascot_css = CSS[CSS.index("WALLY MASCOT"):]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", mascot_css)
    assert "prefers-reduced-motion" in mascot_css
