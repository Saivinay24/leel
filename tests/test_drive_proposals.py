"""Script the subprocess and browser boundaries. No agent, account or desktop."""
import json
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from leel.voice import proposals

PROMPT = "Untrusted window text"
JSON = '{"actions":[]}'


def stream(*events):
    return "\n".join(json.dumps(event) for event in events)


REPLIES = {
    "claude": stream({"type": "assistant", "message": {"content": [
        {"type": "text", "text": JSON}]}}, {"type": "result"}),
    "codex": stream({"type": "item.completed", "item": {
        "type": "agent_message", "text": JSON}}, {"type": "turn.completed"}),
    "opencode": stream({"type": "text", "part": {"text": JSON}}),
}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    command = Mock()
    monkeypatch.setattr(proposals.adapters, "EXTRACT_DIR", tmp_path / "empty")
    monkeypatch.setattr(proposals.adapters.OpenCode, "installed", lambda self: True)
    monkeypatch.setattr(proposals, "codex_home", lambda: tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("LEEL_STATE_DIR", str(tmp_path / "state"))

    def popen(argv, *, stdin, stdout, stderr, cwd, env, **kwargs):
        result = command(argv, input=stdin.read(), cwd=str(cwd), env=env)
        stdout.write(result.stdout)
        stdout.flush()
        stderr.write(result.stderr or "")
        stderr.flush()
        child = Mock(returncode=result.returncode)
        child.poll.return_value = result.returncode
        return child

    monkeypatch.setattr(proposals.subprocess, "Popen", popen)
    chat = Mock()
    cfg = {"voiceAgent": "opencode", "driveWeb": True, "codexVoiceModel": "chosen"}
    monkeypatch.setattr(proposals.settings, "load_defaults", lambda: cfg)
    monkeypatch.setattr(proposals.subprocess, "run", command)
    monkeypatch.setattr(proposals, "WebChat", chat)
    return command, chat, cfg


@pytest.mark.parametrize("name", REPLIES)
def test_cli(name, fake, monkeypatch):
    command, chat, _ = fake
    monkeypatch.setenv("OPENCODE_CONFIG", "other.json")
    command.return_value = subprocess.CompletedProcess([], 0, REPLIES[name])
    assert proposals.source(name)(PROMPT) == JSON
    cmd, = command.call_args.args
    args = command.call_args.kwargs
    env = args["env"]
    assert cmd[0] == name and PROMPT not in cmd and args["input"] == PROMPT
    assert env["PWD"] == args["cwd"]
    if name == "opencode":
        assert not list(Path(args["cwd"]).iterdir())
    else:
        assert not Path(args["cwd"]).exists()
    assert env["LEEL_SKIP_HOOKS"] == "1"
    if name == "claude":
        assert "--strict-mcp-config" in cmd and cmd[cmd.index("--tools") + 1] == ""
        assert json.loads(cmd[cmd.index("--settings") + 1])["disableAllHooks"]
    elif name == "codex":
        assert "--ignore-user-config" in cmd and "read-only" in cmd
        assert "features.shell_tool=false" in cmd and "chosen" in cmd
    else:
        assert env["HOME"] != args["cwd"] and "OPENCODE_CONFIG" not in env
        assert json.loads(env["OPENCODE_CONFIG_CONTENT"])["permission"] == {
            "edit": "deny", "bash": "deny", "webfetch": "deny", "external_directory": "deny"}
        assert cmd[-1].endswith("-free")
    chat.assert_not_called()


TOOL = subprocess.CompletedProcess([], 0, stream({"type": "tool_use"}) + "\n" + REPLIES["opencode"])
SILENT = subprocess.CompletedProcess([], 0, "no response")


@pytest.mark.parametrize("result", [
    subprocess.CompletedProcess([], 1, REPLIES["opencode"]),
    FileNotFoundError(), subprocess.TimeoutExpired("opencode", 60),
])
def test_never_fallback(fake, result):
    command, chat, _ = fake
    command.side_effect = [result]
    with pytest.raises(proposals.Stopped):
        proposals.source("opencode")(PROMPT)
    command.assert_called_once()
    chat.assert_not_called()


@pytest.mark.parametrize("result", [TOOL, SILENT])
def test_tool_request_gets_one_corrected_question_then_stops(fake, result):
    command, chat, _ = fake
    command.side_effect = [result, result]
    with pytest.raises(proposals.Stopped, match="did not answer with a plan") as info:
        proposals.source("opencode")(PROMPT)
    assert info.value.soft and command.call_count == 2
    first, second = (call.kwargs["input"] for call in command.call_args_list)
    assert first == PROMPT and second.startswith(PROMPT) and "no tools" in second
    chat.assert_not_called()


@pytest.mark.parametrize("name", REPLIES)
def test_corrected_question_can_succeed(fake, name):
    command, chat, _ = fake
    good = subprocess.CompletedProcess([], 0, REPLIES[name])
    bad = TOOL if name == "opencode" else subprocess.CompletedProcess(
        [], 0, stream({"type": "result"}) if name == "claude" else stream({"type": "turn.completed"}))
    command.side_effect = [bad, good]
    assert proposals.source(name)(PROMPT) == JSON
    assert command.call_count == 2
    chat.assert_not_called()


def test_web(fake):
    command, chat, cfg = fake
    run = proposals.source("chatgpt")
    chat.return_value.ask.return_value = JSON + "\n@@OVER"
    assert run(PROMPT) == JSON
    chat.return_value.close.assert_called_once()
    chat.return_value.ask.return_value = JSON
    with pytest.raises(proposals.Stopped, match="incomplete"):
        run(PROMPT)
    assert chat.return_value.close.call_count == 2
    cfg["driveWeb"] = False
    with pytest.raises(proposals.Stopped, match="suspended"):
        run(PROMPT)
    assert chat.call_count == 2
    command.assert_not_called()


@pytest.mark.parametrize("cfg", [{}, {"driveWeb": True, "voiceAgent": "auto"},
                                {"driveWeb": "true", "voiceAgent": "opencode"}])
def test_explicit_only(fake, cfg):
    command, chat, current = fake
    current.clear()
    current.update(cfg)
    for name in ("chatgpt", "unknown"):
        with pytest.raises(proposals.Stopped):
            proposals.source(name)
    command.assert_not_called()
    chat.assert_not_called()


@pytest.mark.parametrize("name", REPLIES)
@pytest.mark.parametrize("detail,reason", [
    ("this login reached its time limit. Run claude auth login", "sign-in"),
    ("Free usage limit reached", "usage limit"),
    ("network unreachable", "connection"),
    ("that model is not supported by your account", "cannot use that model"),
])
def test_error_diagnosis(fake, name, detail, reason):
    command, chat, _ = fake
    command.return_value = subprocess.CompletedProcess([], 1, "", detail + " private@example.invalid")
    with pytest.raises(proposals.Stopped, match=reason) as info:
        proposals.source(name)(PROMPT)
    assert "private@" not in str(info.value) and "another provider" in str(info.value)
    command.assert_called_once()
    chat.assert_not_called()


def test_free_session_lasts_one_task(fake):
    command, _, _ = fake
    reply = stream({"type": "text", "sessionID": "task1", "part": {"text": JSON}})
    command.return_value = subprocess.CompletedProcess([], 0, reply)
    ask = proposals.source("opencode")
    ask(PROMPT)
    assert "-s" not in command.call_args.args[0]
    ask(PROMPT)
    assert command.call_args.args[0][-2:] == ["-s", "task1"]
    proposals.source("opencode")(PROMPT)
    assert "-s" not in command.call_args.args[0]


def test_codex_model_order(fake, tmp_path):
    _, _, cfg = fake
    file = tmp_path / "config.toml"
    file.write_text('model = "personal" # preferred\n[tools]\nmodel = "ignored"')
    assert proposals._codex_model() == "chosen"
    cfg["codexVoiceModel"] = ""
    assert proposals._codex_model() == "personal"
    file.write_text('[tools]\nmodel = "ignored"')
    assert not proposals._codex_model()


@pytest.mark.parametrize("name", [*REPLIES, "chatgpt"])
def test_image_transport(fake, name, tmp_path):
    command, chat, _ = fake
    image = tmp_path / "window.png"
    image.write_bytes(b"\x89PNG")
    if name in ("opencode", "chatgpt"):
        with pytest.raises(proposals.Stopped, match="screenshots"):
            proposals.source(name)(PROMPT, image)
        command.assert_not_called()
        chat.assert_not_called()
        return
    command.return_value = subprocess.CompletedProcess([], 0, REPLIES[name])
    assert proposals.source(name)(PROMPT, image) == JSON
    cmd = command.call_args.args[0]
    if name == "codex":
        assert cmd[cmd.index("-i") + 1] == str(image.resolve())
    else:
        assert "--input-format" in cmd and str(image) not in cmd
        msg = json.loads(command.call_args.kwargs["input"])["message"]
        assert msg["content"][0]["source"]["media_type"] == "image/png"
        assert msg["content"][1]["text"] == PROMPT


def test_web_moves_to_the_next_chosen_site(fake):
    command, chat, cfg = fake
    cfg["webSites"] = ["chatgpt", "gemini", "grok", "bogus"]
    out = proposals.Stopped("Gemini in Chrome: you are not signed in")
    out.kind = "signin"
    chat.return_value.ask.side_effect = [
        proposals.Stopped("a usage limit was reached"), out, JSON + "\n@@OVER"]
    assert proposals.source("chatgpt")(PROMPT) == JSON
    assert [c.kwargs["site"] for c in chat.call_args_list] == ["chatgpt", "gemini", "grok"]
    assert chat.return_value.close.call_count == 3
    chat.return_value.ask.side_effect = [proposals.Stopped("a usage limit was reached"), out,
                                         proposals.Stopped("a usage limit was reached")]
    with pytest.raises(proposals.Stopped, match="None of your chat sites.*not signed in"):
        proposals.source("chatgpt")(PROMPT)
    chat.return_value.ask.side_effect = proposals.Stopped("asks whether you are human")
    with pytest.raises(proposals.Stopped, match="human"):
        proposals.source("chatgpt")(PROMPT)
    assert chat.call_count == 7      # a check for humans is not skipped past


def test_web_limit_offers_an_explicit_change(fake):
    command, chat, _ = fake
    chat.return_value.ask.side_effect = proposals.Stopped("a usage limit was reached")
    with pytest.raises(proposals.Stopped, match="usage limit.*choose another provider"):
        proposals.source("chatgpt")(PROMPT)
    chat.return_value.close.assert_called_once()
    command.assert_not_called()
