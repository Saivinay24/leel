"""relay: the answer format, the folder walls, the sandbox, the loop, and the
web chat driver against a chat page served from this file."""
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

import pytest

from leel.relay import chrome, cli, protocol
from leel.relay.sources import Stopped
from leel.relay.workspace import Refused, Workspace, has_sandbox, undo

mac = pytest.mark.skipif(not has_sandbox(), reason="needs the macOS sandbox")


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return Workspace(root, timeout=20)


class Script:
    """A source that says what it is told to."""
    label = "script"

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def ask(self, text):
        self.asked.append(text)
        return self.replies.pop(0)

    def close(self):
        pass


def go(source, ws, **kw):
    return cli.relay("the task", source, ws, say=lambda _: None, **kw)


# ---- the format

def test_parse_every_action_and_fences_inside_files():
    r = protocol.parse(
        "Sure!\n~~~~~~\n@@READ a.py\n@@FILE README.md\n# hi\n```sh\nls\n```\n@@END\n"
        "@@EDIT a.py\n@@FIND\nold\n@@REPLACE\nnew\n@@END\n@@RUN ls -la\n"
        "@@DONE works\n@@OVER\n~~~~~~\nHope that helps")
    assert not r.errors
    assert [a.kind for a in r.actions] == ["read", "file", "edit", "run", "done"]
    assert r.actions[1].body == "# hi\n```sh\nls\n```\n"
    assert (r.actions[2].find, r.actions[2].body) == ("old\n", "new\n")


@pytest.mark.parametrize("text", [
    "@@RUN ls", "@@FILE a.py\nhalf a fi", "just prose\n@@OVER",
    "@@EDIT a\n@@FIND\nx\n@@END\n@@OVER"])
def test_parse_reports_cut_off_or_broken_answers(text):
    assert protocol.parse(text).errors


def test_edit_can_delete():
    r = protocol.parse("@@EDIT a\n@@FIND\nx\n@@REPLACE\n@@END\n@@OVER")
    assert not r.errors and r.actions[0].body == ""


# ---- the folder

@pytest.mark.parametrize("path", [
    "../x", "/etc/passwd", ".", ".git/hooks/pre-commit", ".env", "a/.env.local",
    "key.pem", "link/x"])
def test_paths_off_limits(ws, tmp_path, path):
    (ws.root / "link").symlink_to(tmp_path)
    with pytest.raises(Refused):
        ws.write(path, "x")


def test_tree_leaves_out_secrets(ws):
    for n in (".env", ".env.example", "a.py"):
        (ws.root / n).write_text("x")
    assert ws.tree().split() == [".env.example", "a.py"]


def test_home_is_refused():
    with pytest.raises(SystemExit):
        Workspace("~")


def test_edit_must_match_once(ws):
    (ws.root / "a").write_text("x\nx\n")
    with pytest.raises(Refused, match="2 times"):
        ws.edit("a", "x\n", "y\n")


def test_undo_restores_and_removes(ws):
    (ws.root / "old").write_text("before")
    ws.write("old", "after"), ws.write("old", "again"), ws.write("new", "n")
    assert "2 file" in undo()
    assert (ws.root / "old").read_text() == "before"
    assert not (ws.root / "new").exists()
    assert undo() == "nothing to undo"


# ---- commands

def test_run_reports_exit_output_and_timeout(ws):
    assert ws.run("echo hi; exit 3") == (3, "hi")
    ws.timeout = 1
    code, out = ws.run("echo a; sleep 30")
    assert code == 124 and "stopped after" in out


def test_run_hides_secret_variables(ws, monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "hunter2")
    assert "hunter2" not in ws.run("env")[1]


@mac
def test_sandbox_walls(ws, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh/config").write_text("hunter2")
    monkeypatch.setenv("HOME", str(home))
    (ws.root / ".env").write_text("T=hunter2")
    (ws.root / ".git").mkdir()
    for bad in (f"echo x > {tmp_path}/escaped", f"cat {home}/.ssh/config",
                "cat .env", "echo x > .git/config", "osascript -e 'return 1'",
                "curl -sS -m 5 https://example.com"):
        code, out = ws.run(bad)
        assert code != 0 and "hunter2" not in out, bad
    assert not (tmp_path / "escaped").exists()
    assert ws.run("echo ok > f && cat f") == (0, "ok")
    assert ws.run(f"{sys.executable} -c 'import json; print(1)'") == (0, "1")


# ---- the loop

def test_loop_feeds_the_error_back_and_finishes(ws):
    s = Script("@@FILE a.sh\nexit 1\n@@END\n@@RUN sh a.sh\n@@DONE x\n@@OVER",
               "@@FILE a.sh\necho fine\n@@END\n@@RUN sh a.sh\n@@OVER",
               "@@DONE it runs\n@@OVER")
    out = go(s, ws)
    assert out.ok and out.rounds == 3 and out.text == "it runs"
    assert "exit code 1" in s.asked[1] and "fine" in s.asked[2]


def test_done_is_not_believed_when_the_check_fails(ws):
    s = Script("@@DONE yes\n@@OVER", "@@FILE ok\n1\n@@END\n@@DONE yes\n@@OVER")
    out = go(s, ws, check="test -f ok")
    assert out.ok and out.rounds == 2 and "check failed" in s.asked[1]


def test_cut_off_answer_changes_nothing(ws):
    s = Script("@@FILE a\nx\n@@END\n", "@@DONE k\n@@OVER")
    assert go(s, ws).ok and not (ws.root / "a").exists()


def test_gives_up_on_repeats(ws):
    assert "three times" in go(Script(*["@@RUN false\n@@OVER"] * 3), ws).text


def test_refused_command_does_not_run(ws):
    s = Script("@@RUN touch a\n@@OVER", "@@DONE k\n@@OVER")
    go(s, ws, approve=lambda c: False)
    assert not (ws.root / "a").exists() and "did not allow" in s.asked[1]


def test_helper_tidies_a_loose_answer(ws):
    helper = Script("@@FILE a\nx\n@@END\n@@DONE k\n@@OVER")
    out = go(Script("Put x in a file called a."), ws, helper=lambda: helper)
    assert out.ok and (ws.root / "a").read_text() == "x\n"
    assert "Put x in a file" in helper.asked[0]


# ---- ChatGPT in Chrome: the real extension and host, on a page of our own

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# Built like chatgpt.com on 2026-12-22: an editable div in a form, a submit
# button, and code in a bare <code> with white-space: pre.
PAGE = """<!doctype html><title>chat</title><body><main></main>
<form><div id=box contenteditable=true style="width:500px;min-height:40px;
white-space:break-spaces"></div><button type=submit>Send</button></form>
<script>
const replies = %s, main = document.querySelector('main'); let n = 0;
document.forms[0].onsubmit = e => {
  e.preventDefault();
  const me = document.createElement('div');
  me.style.whiteSpace = 'pre-wrap';
  me.textContent = box.innerText; box.textContent = ''; main.append(me);
  const text = replies[n++];
  if (text.startsWith('PLAIN ')) {
    const p = document.createElement('p'); p.textContent = text.slice(6);
    main.append(p); return;
  }
  const code = document.createElement('code');
  code.style.cssText = 'white-space:pre;display:block'; main.append(code);
  let i = 0; const t = setInterval(() => {
    code.textContent = text.slice(0, i += 25);
    if (i >= text.length) clearInterval(t); }, 20);
};
</script>"""


@pytest.fixture
def chat(tmp_path, monkeypatch):
    if not os.access(MAC_CHROME, os.X_OK):
        pytest.skip("needs Chrome")
    from chrome_pipe import Pipe
    # A socket's path has to be short, and pytest's folders are not.
    short = tempfile.mkdtemp(prefix="leel", dir="/tmp")
    monkeypatch.setenv("LEEL_STATE_DIR", short)
    profile, site_dir = tmp_path / "chrome", tmp_path / "site"
    site_dir.mkdir()
    folder = chrome.install(profile)
    manifest = folder / "manifest.json"
    manifest.write_text(manifest.read_text().replace(
        "https://chatgpt.com/*", "http://127.0.0.1/*"))
    handler = functools.partial(QuietHandler, directory=str(site_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Pipe([MAC_CHROME, f"--user-data-dir={profile}", "--headless=new",
                    "--no-first-run", "--remote-debugging-pipe",
                    "--enable-unsafe-extension-debugging", "about:blank"])
    opened = []

    def start(*replies, html=PAGE, site="chatgpt"):
        page = f"http://127.0.0.1:{server.server_port}/chat.html"
        write = lambda text: (site_dir / "chat.html").write_text(text)
        write(html % json.dumps(replies) if "%s" in html else html)
        c = chrome.WebChat(page, timeout=30, quiet=2, site=site,
                           bridge=chrome.Bridge(wait=15, launch=False))
        c.page, c.write = page, write
        opened.append(c)
        return opened[-1]
    try:
        got = browser.call("Extensions.loadUnpacked", {"path": str(folder)})
        assert got["id"] == chrome.extension_id()
        yield start
        for c in opened:
            c.close()
    finally:
        browser.close()
        server.shutdown()
        shutil.rmtree(short, ignore_errors=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def test_web_chat_runs_the_whole_loop(chat, ws):
    body = "def f():\n    return 'a  b'\n\nprint(f())\n"
    c = chat(f"@@FILE a.py\nraise SystemExit(1)\n@@END\n@@RUN {sys.executable} a.py\n@@OVER",
             f"@@FILE a.py\n{body}@@END\n@@RUN {sys.executable} a.py\n@@OVER",
             "@@DONE prints\n@@OVER")
    out = go(c, ws)
    assert out.ok and out.rounds == 3
    assert (ws.root / "a.py").read_text() == body


# Like chatgpt.com on 2026-12-30: for a moment after an answer is complete the
# send button is still a stop button, and a message sent then is not taken.
LINGER = PAGE.replace("  e.preventDefault();\n", """  e.preventDefault();
  if (document.getElementById('stop')) return;
  const stop = document.createElement('button');
  stop.id = 'stop'; stop.type = 'button'; stop.textContent = 'Stop generating';
  document.body.append(stop); setTimeout(() => stop.remove(), 1500);
""")


def test_a_message_waits_for_the_site_to_finish_its_last_answer(chat, ws):
    assert "Stop generating" in LINGER
    c = chat(f"@@FILE a.py\nprint(1)\n@@END\n@@RUN {sys.executable} a.py\n@@OVER",
             "@@DONE prints\n@@OVER", html=LINGER)
    out = go(c, ws)
    assert out.ok and out.rounds == 2


def test_web_chat_stops_at_a_limit(chat):
    c = chat("PLAIN You've reached your message limit. Upgrade or wait.")
    with pytest.raises(Stopped, match="usage limit"):
        c.ask("hello")


def test_web_chat_returns_loose_prose(chat):
    assert chat("PLAIN Just use ls.").ask("hello") == "Just use ls."


def test_web_chat_stops_when_asked_if_human(chat):
    with pytest.raises(Stopped, match="human"):
        chat(html="<title>Just a moment...</title><p>checking")


def test_extension_touches_only_its_own_windows_and_site(chat):
    c = chat("x")
    with pytest.raises(Stopped, match="was closed"):
        c.bridge.call("state", tab=c.tab + 1)
    shipped = json.loads((chrome.EXTENSION / "manifest.json").read_text())
    hosts = {h.split("/")[2] for h in shipped["host_permissions"]}
    assert hosts == {s.url.split("/")[2] for s in chrome.SITES.values()}
    assert all(h.startswith("https://") for h in shipped["host_permissions"])
    assert not {"cookies", "tabs", "debugger"} & set(shipped["permissions"])


# Built like gemini.google.com on 2026-12-30: no form, a send button that only
# exists once there is text, a stop button while the answer is written, a pause
# before the first word, and code in <pre><code>.
BARE = """<!doctype html><title>chat</title><body><main></main>
<div id=composer><div id=box contenteditable=true style="width:500px;min-height:40px">
</div><span id=slot></span></div><button aria-label="Search chats" type=submit>s</button>
<script>
const replies = %s, main = document.querySelector('main'); let n = 0;
const slot = document.getElementById('slot');
function go() {
  const me = document.createElement('div');
  me.textContent = box.innerText; box.textContent = ''; main.append(me);
  slot.innerHTML = '<button aria-label="Stop response">x</button>';
  const text = replies[n++];
  setTimeout(() => {
    const pre = document.createElement('pre'), code = document.createElement('code');
    pre.append(code); main.append(pre);
    let i = 0; const t = setInterval(() => {
      code.textContent = text.slice(0, i += 25);
      if (i >= text.length) { clearInterval(t); slot.innerHTML = ''; } }, 20);
  }, 3500);
}
box.addEventListener('input', () => {
  if (!box.innerText.trim() || slot.firstChild) return;
  slot.innerHTML = '<button aria-label="Send message">go</button>';
  slot.firstChild.onclick = go;
});
</script>"""

SIGN_IN = """<!doctype html><title>Sign in</title><body>
<h1>Welcome back</h1><button style="width:120px;height:40px">Log in</button>
<a href="#" style="display:block;width:120px;height:30px">Sign up</a>"""


def test_web_chat_on_a_site_with_no_form_waits_out_a_slow_start(chat):
    # quiet is 2 seconds and the answer starts after 3.5: the stop button is
    # what says it is still coming.
    c = chat("@@DONE fine\n@@OVER", "@@RUN ls\n@@OVER", html=BARE)
    assert c.ask("one\ntwo").splitlines() == ["@@DONE fine", "@@OVER"]
    assert c.ask("again").splitlines()[0] == "@@RUN ls"


def test_web_chat_says_where_to_sign_in(chat):
    with pytest.raises(Stopped, match="not signed in.*gemini.google.com") as e:
        chat(html=SIGN_IN.replace("<body>", "<body><!-- gemini -->"), site="gemini")
    assert e.value.kind == "signin"


def test_check_tells_ready_from_signed_out(chat, monkeypatch):
    c = chat("x")
    here = c.page
    monkeypatch.setitem(chrome.SITES, "gemini",
                        chrome.Site("gemini", "Gemini", "Google", here, here, ""))
    assert chrome.check("gemini", c.bridge, wait=10) == "ready"
    c.write(SIGN_IN)
    assert chrome.check("gemini", c.bridge, wait=10) == "sign in"
    said = []
    assert chrome.accounts(said.append, ["gemini"]) == {"gemini": "sign in"}
    assert "not signed in" in said[0] and here in said[0]


class Limited:
    """A chat that answers a set number of times, then hits its limit."""
    made = []

    def __init__(self, site="chatgpt", **_):
        self.site, self.label, self.asked = site, site, []
        self.left = {"chatgpt": 1, "grok": 5}.get(site, 0)
        if site == "deepseek":
            stop = Stopped("deepseek: you are not signed in")
            stop.kind = "signin"
            raise stop
        Limited.made.append(self)

    def ask(self, text):
        self.asked.append(text)
        if not self.left:
            stop = Stopped(f"{self.site}: a usage limit was reached")
            stop.kind = "limit"
            raise stop
        self.left -= 1
        return f"{self.site} answer {len(self.asked)}"

    def close(self):
        pass


def test_pool_moves_to_the_next_site_and_brings_the_task_along(monkeypatch):
    Limited.made = []
    monkeypatch.setattr(chrome, "WebChat", Limited)
    said = []
    pool = chrome.WebPool(["chatgpt", "deepseek", "gemini", "grok"], say=said.append)
    assert pool.ask("THE TASK") == "chatgpt answer 1"
    assert pool.ask("results one") == "grok answer 1"
    assert pool.label == "grok"
    carried = Limited.made[-1].asked[0]
    assert carried.startswith("THE TASK") and "chatgpt answer 1" in carried
    assert carried.endswith("results one")
    assert len(said) == 3 and "not signed in" in said[1]
    assert pool.ask("results two") == "grok answer 2"
    assert Limited.made[-1].asked[1] == "results two"


def test_pool_stops_when_every_site_has(monkeypatch):
    monkeypatch.setattr(chrome, "WebChat", Limited)
    pool = chrome.WebPool(["gemini"])
    with pytest.raises(Stopped, match="every chosen chat site stopped.*usage limit"):
        pool.ask("x")


def test_pool_does_not_hide_a_check_for_humans(monkeypatch):
    class Gate(Limited):
        def ask(self, text):
            stop = Stopped("asks whether you are human")
            stop.kind = "human"
            raise stop
    monkeypatch.setattr(chrome, "WebChat", Gate)
    with pytest.raises(Stopped, match="human"):
        chrome.WebPool(["chatgpt", "grok"]).ask("x")


def test_send_picks_the_message_box_button_not_another_form(chat):
    # chatgpt.com on 2026-12-30 had a second form with its own submit button.
    page = PAGE.replace("<script>", "<form onsubmit=\"document.title='wrong';"
                        "return false\"><button type=submit>Continue</button></form><script>")
    c = chat("@@DONE ok\n@@OVER", html=page)
    assert c.ask("hello").startswith("@@DONE")
    assert c.bridge.call("state", tab=c.tab)["text"].count("wrong") == 0


def test_a_notice_over_the_page_is_closed_but_a_question_is_not(chat):
    # chatgpt.com on 2026-12-30 opened a temporary chat under a notice.
    notice = ("<div role=dialog id=note style='position:fixed;inset:0;width:300px;height:200px'>"
              "Temporary chat. This chat will not appear in history."
              "<button style='width:90px;height:30px' onclick='note.remove();box.inert=false'>"
              "Continue</button></div><script>box.inert=true</script><script>")
    c = chat("@@DONE ok\n@@OVER", html=PAGE.replace("<script>", notice, 1))
    assert c.ask("hello").startswith("@@DONE")
    asks = notice.replace("Temporary chat. This chat will not appear in history.",
                          "We updated our terms. Continue to agree.")
    c = chat("@@DONE ok\n@@OVER", html=PAGE.replace("<script>", asks, 1))
    with pytest.raises(Stopped, match="could not be typed in"):
        c.ask("hello")


def test_without_the_extension_it_says_what_to_do():
    with pytest.raises(Stopped, match="leel relay connect"):
        chrome.Bridge(wait=0, launch=False)


def test_web_chat_is_never_the_default(monkeypatch):
    from leel.relay import sources
    monkeypatch.setattr(type(sources.adapters.get("codex")), "installed",
                        lambda self: False)
    monkeypatch.setattr(type(sources.adapters.get("opencode")), "installed",
                        lambda self: False)
    assert sources.default_source() == ""


def test_help_has_no_traceback():
    p = subprocess.run([sys.executable, "-m", "leel", "relay", "--help"],
                       capture_output=True, text=True, env=os.environ)
    assert p.returncode == 0 and "--via" in p.stdout


def test_agent_source_stops_at_once_on_a_refusal(tmp_path, monkeypatch):
    """OpenCode logs "limit reached" and hangs. That must not cost minutes."""
    from leel import adapters
    from leel.relay.sources import AgentSource
    fake = tmp_path / "opencode"
    fake.write_text("#!/bin/sh\necho 'x: Free usage limit reached. more' >&2\n"
                    "exec sleep 60\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(adapters, "EXTRACT_DIR", tmp_path / "x")
    with pytest.raises(Stopped, match="Free usage limit reached"):
        AgentSource("opencode", timeout=10).ask("hi")
