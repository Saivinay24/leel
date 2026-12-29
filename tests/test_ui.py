"""
The window is one HTML file, one stylesheet and one script, and they can
disagree. When they do, the failure is not subtle: `$("btn-rules")` returned
null after that button was deleted from the markup, the resulting TypeError
killed the whole IIFE, and the client rendered a dead page with no sessions,
no meters and no sockets. One missing id took out everything.

These are the three disagreements that are worth a test — they are mechanical,
they are silent at author time, and each has already happened here at least
once.
"""
from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "leel" / "voice" / "ui"
HTML = (UI / "index.html").read_text(encoding="utf-8")
JS = (UI / "app.js").read_text(encoding="utf-8")
CSS = (UI / "style.css").read_text(encoding="utf-8")

HTML_IDS = set(re.findall(r'\bid="([^"]+)"', HTML))


def test_every_id_the_script_reaches_for_exists():
    """`$("x")` on a deleted element throws, and one throw ends the client."""
    wanted = set(re.findall(r'\$\("([\w-]+)"\)', JS))
    missing = sorted(wanted - HTML_IDS)
    assert not missing, f"app.js reaches for ids that are not in index.html: {missing}"


def test_ids_are_unique():
    """Two elements with one id: `$()` silently returns whichever is first,
    so half the handlers bind to a control nobody can see."""
    all_ids = re.findall(r'\bid="([^"]+)"', HTML)
    dupes = sorted({i for i in all_ids if all_ids.count(i) > 1})
    assert not dupes, f"duplicate ids in index.html: {dupes}"


def test_every_css_variable_used_is_defined():
    """A misspelt custom property is not an error — the declaration is simply
    dropped, and the element renders with an inherited colour that is usually
    close enough to look intentional."""
    defined = set(re.findall(r'^\s*(--[\w-]+)\s*:', CSS, re.M))
    used = set(re.findall(r'var\((--[\w-]+)', CSS))
    # `var(--cols, 1)` and friends are set from JS at runtime.
    from_js = set(re.findall(r'setProperty\("(--[\w-]+)"', JS))
    missing = sorted(used - defined - from_js)
    assert not missing, f"style.css uses undefined variables: {missing}"


def test_the_vault_pointer_is_read_where_it_is_written(tmp_path, monkeypatch):
    """A double-clicked app inherits no environment, so the chosen vault has
    to live in a file. LEEL_DIR still outranks it: a throwaway vault for a test
    must not be overridable by whatever this machine happens to prefer."""
    from leel import config

    monkeypatch.setattr(config, "SETTINGS", tmp_path / "config.json")
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    assert config.saved_vault() is None
    assert config.vault_path() == config.DEFAULT_VAULT

    chosen = config.set_vault(tmp_path / "somewhere")
    assert config.vault_path() == chosen

    monkeypatch.setenv(config.ENV_VAR, str(tmp_path / "elsewhere"))
    assert config.vault_path() == (tmp_path / "elsewhere").resolve()

    # and a corrupt settings file degrades to the default rather than taking
    # down a hook that runs inside somebody's coding session
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    (tmp_path / "config.json").write_text("{not json", encoding="utf-8")
    assert config.vault_path() == config.DEFAULT_VAULT


# ---- first run: the markup, the script and the stylesheet have to agree ----

def _block(tag_id: str) -> str:
    """The markup of one dialog, by id."""
    match = re.search(r'<dialog id="%s".*?</dialog>' % tag_id, HTML, re.S)
    assert match, f"no <dialog id={tag_id!r}>"
    return match.group(0)


POWER = _block("power")


def test_the_question_opens_before_the_app_script_loads():
    """Finding 17: nothing of the developer window may show before the choice."""
    opener = HTML.index('document.getElementById("power").showModal()')
    assert HTML.index('<dialog id="power"') < opener < HTML.index('<script src=')
    assert re.search(r"body\.first-run #app\s*\{\s*visibility:\s*hidden", CSS)
    assert '<body class="driving">' in HTML      # server.py swaps exactly this string


def test_each_choice_says_what_it_is_what_it_costs_and_if_it_is_ready():
    labels = re.findall(r"<label><input type=\"radio\" name=\"power\" value=\"(\w+)\"(.*?)</label>", POWER, re.S)
    assert [name for name, _ in labels] == ["claude", "codex", "opencode"]
    cost = {"claude": "pay Anthropic", "codex": "pay OpenAI", "opencode": "nothing to pay"}
    for name, body in labels:
        assert f'id="power-{name}"' in body            # ready or not, on this Mac
        what = re.search(r'class="power-what">(.*?)</span>', body, re.S).group(1)
        assert "AI" in what and cost[name] in what
    # the script has words for every state setup_ctl can report
    states = set(re.findall(r'"([\w ]+)"|(\w+):', re.search(r"POWER_LABELS = \{(.*?)\}", JS, re.S).group(1)))
    named = {a or b for a, b in states}
    assert {"ready", "missing", "signed out", "unknown"} <= named


def test_the_words_are_not_for_engineers():
    for phrase in ("Use selection", "visible control text", "resets the OpenCode voice model",
                   "Hands on Watch", "You decide when to send", "Choose a helper"):
        assert phrase not in HTML and phrase not in JS, phrase


def test_every_power_state_has_a_next_step():
    """Missing installs (or gets Node first), signed out signs in, and the
    window says so when it has lost the server."""
    hint = JS[JS.index("function powerHint()"):JS.index("function showPower()")]
    for words in ("Get Node.js", '"Install " + app', '"Sign in to " + app', "Check again",
                  "is ready. Continue", "reconnecting"):
        assert words in hint, words
    assert 'action: missing ? "install" : "login"' in JS
    closed = JS.index("    sock.onclose")          # the window's own socket, not a pane's
    assert "powerOffline();" in JS[closed:closed + 200]
    # Leel never takes a password: sign-in is only ever the CLI's own command.
    assert not re.search(r'type="password"', HTML)


def test_nothing_is_ticked_for_the_person():
    """No preselected helper in the markup, no preticked consent anywhere."""
    assert not re.search(r"<input[^>]*\bchecked\b", POWER)
    assert not re.search(r"<input[^>]*\bchecked\b", _block("drive-permission"))
    assert re.search(r'<input type="checkbox" id="drive-image">', HTML)


def test_chatgpt_web_is_a_separate_warned_opt_in_and_shows_when_on():
    web = re.search(r'<details id="web-choice" hidden>.*?</details>', POWER, re.S).group(0)
    assert "<details id=\"web-choice\" hidden>" in web and " open" not in web.split(">")[0]
    assert "terms forbid automating them" in web and "account could be suspended" in web
    box = re.search(r'<input type="checkbox" id="power-web"[^>]*>', web).group(0)
    assert "checked" not in box and 'aria-describedby="power-web-warn"' in box
    assert web.index("power-web-warn") < web.index('id="power-web"')    # warning before the box
    # only Free can carry it, and only a true tick is sent
    assert 'if (name !== "opencode") $("power-web").checked = false;' in JS
    assert 'driveWeb: agent === "opencode" && $("power-web").checked' in JS
    # when it is on, the window says so
    assert re.search(r'<span id="drive-web" role="status" hidden>Web chat is on</span>', HTML)
    assert '$("drive-web").hidden = !powerState.web;' in JS
    # The site list stays hidden until the warning is accepted, and sign-in is
    # the person's own: the screen only opens the site.
    assert '<div id="web-sites" hidden>' in web and "never sees your password" in web
    assert '$("web-sites").hidden = !$("power-web").checked;' in JS
    assert 'send({ t: "web.open", site: site.key })' in JS


def test_drive_is_the_main_thing_and_coding_is_one_click_away():
    assert '<label id="drive-q" for="prompt-input">What should I do on your Mac?</label>' in HTML
    assert 'aria-label="What should I do on your Mac?"' in HTML
    assert re.search(r'<button type="button" id="drive-code"[^>]*>Coding sessions</button>', HTML)
    assert '$("drive-code").onclick = () => driveMode(false);' in JS


def test_first_success_is_read_only_and_access_starts_off():
    assert '<button type="button" id="drive-example" class="btn-solid">What apps are open?</button>' in HTML
    more = re.search(r'<div id="drive-more"[^>]*hidden>(.*?)</div>', HTML, re.S).group(1)
    assert 2 <= more.count("<button") <= 3
    assert 'let level = "off";' in JS
    ask = JS[JS.index("function beginDrive("):JS.index("function checkAccess()")]
    assert "Ask first (recommended)" in ask and 'grantLevel("ask")' in ask
    assert "Cancel: nothing changes" in ask
    # macOS panels are opened by a click in the reasoned dialog, never on load
    assert JS.count('send({ t: "setup.access", open: needed })') == 1


def test_first_run_dialogs_are_reachable_without_a_mouse_or_eyes():
    for dialog in (POWER, _block("drive-permission")):
        for ref in re.findall(r'aria-(?:labelledby|describedby)="([\w-]+)"', dialog):
            assert ref in HTML_IDS, ref
        assert not re.search(r"<button(?![^>]*\btype=)", dialog), "a button without a type submits the form"
    assert '<fieldset>' in POWER and "<legend>" in POWER
    assert '<p role="status" id="power-next">' in POWER
    assert '<p id="permission-note" role="status">' in HTML
    assert re.search(r'<ol class="chat" id="chat" aria-live="polite"', HTML)
    assert re.search(r"prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important", CSS)
    assert "prefers-contrast: more" in CSS
    assert "#power :focus-visible" in CSS
    assert "\u2014" not in POWER and "\u2014" not in _block("drive-permission")
