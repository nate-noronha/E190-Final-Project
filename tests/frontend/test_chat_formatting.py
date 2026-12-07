"""Wally's chat replies: numbered/bulleted lists render as spaced lists, not a wall of text.

Runs the real renderRichChatText() from app.js under Node (skipped if Node is absent).
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS_PATH = Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "app.js"

_HARNESS = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[1], "utf8");
function grabFn(name) {
  const start = src.indexOf(`function ${name}(`);
  let i = src.indexOf("{", start), depth = 0;
  for (; i < src.length; i++) { if (src[i] === "{") depth++; else if (src[i] === "}" && --depth === 0) break; }
  return src.slice(start, i + 1);
}
const body = src.slice(src.indexOf("const TABLE_SEPARATOR_RE"), src.indexOf("function appendChatMessage"));
const m = { exports: {} };
new Function("module", grabFn("escapeHtml") + "\n" + body + "\nmodule.exports = renderRichChatText;")(m);
let input = "";
process.stdin.on("data", (d) => (input += d));
process.stdin.on("end", () => process.stdout.write(m.exports(JSON.parse(input))));
"""


def render(text: str) -> str:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "-e", _HARNESS, str(JS_PATH)],
        input=json.dumps(text),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_numbered_steps_become_an_ordered_list_with_titles():
    html = render(
        "Here are a few tips:\n"
        "1. **Account for Thickness:** Use a linked dimension.\n"
        "2. **Add Kerf (Optional):** Undersize slots\n"
        "slightly for a snug fit.\n\n"
        "Want more detail?"
    )
    assert '<p class="chat-text">Here are a few tips:</p>' in html
    assert '<ol class="chat-list">' in html
    assert html.count("<li") == 2
    # Bold lead-in becomes the item title; the colon is dropped.
    assert '<strong class="chat-list-lead">Account for Thickness</strong>Use a linked dimension.' in html
    # A line without a marker continues the previous item.
    assert "Undersize slots slightly for a snug fit.</li>" in html
    assert html.endswith('<p class="chat-text">Want more detail?</p>')


def test_bullets_become_an_unordered_list_and_numbers_are_kept():
    html = render("- Sketch the base\n* Add the backrest\n\n3. Third step\n4. Fourth step")
    assert '<ul class="chat-list"><li>Sketch the base</li><li>Add the backrest</li></ul>' in html
    assert '<li value="3">Third step</li>' in html


def test_plain_paragraphs_and_html_are_unchanged_and_escaped():
    html = render("Just one paragraph with <b>tags</b> and 2.5 mm.")
    assert html == '<p class="chat-text">Just one paragraph with &lt;b&gt;tags&lt;/b&gt; and 2.5 mm.</p>'
