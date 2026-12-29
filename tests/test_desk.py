"""The desk in the phone app: off unless a desk is set, behind the same two
logins as everything else, and a tap lands in the user's own ledger."""
import asyncio
import json

import pytest

pytest.importorskip("aiohttp")

from aiohttp.test_utils import TestClient, TestServer               # noqa: E402

from leel.voice import desk, localauth, phone                        # noqa: E402
from leel.voice.server import Dashboard                              # noqa: E402

REMOTE = {"Host": "mac.tailnet.ts.net"}

FAKE = '''
import json, pathlib
HERE = pathlib.Path(__file__).parent
LOG = HERE / "events.jsonl"
ITEMS = [{"id": "alpha", "title": "Alpha", "status": "soon", "due": "2030-01-01 10:00"},
         {"id": "alto", "title": "Alto", "status": "unknown", "due": None},
         {"id": "beta", "title": "Beta", "status": "open", "due": None}]
def sync():
    done = {json.loads(l)["id"] for l in LOG.read_text().splitlines()} if LOG.exists() else set()
    return {"items": [dict(i, status="done" if i["id"] in done else i["status"]) for i in ITEMS]}
def board(led, live=False):
    return "<html><body><main>" + " ".join(i["id"] + ":" + i["status"] for i in led["items"]) + "</main></body></html>"
def resolve(key):
    hits = [i["id"] for i in ITEMS if key in i["id"]]
    if key in hits: return key
    if len(hits) != 1: raise SystemExit("no single match")
    return hits[0]
def append_event(item_id, op, by="x", **f):
    with LOG.open("a") as fh: fh.write(json.dumps({"id": item_id, "op": op, "by": by, **f}) + "\\n")
'''


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "CONFIG", tmp_path / "phone.json")
    monkeypatch.setattr(desk, "CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(desk, "_cache", None)
    monkeypatch.delenv("LEEL_DESK", raising=False)
    monkeypatch.delenv("MEM_DESK", raising=False)


@pytest.fixture
def a_desk(tmp_path, monkeypatch):
    d = tmp_path / "desk"
    d.mkdir()
    (d / "desk.py").write_text(FAKE)
    monkeypatch.setenv("LEEL_DESK", str(d))
    return d


def _go(fn):
    async def run():
        dash = Dashboard(model="sonnet", permission_mode="acceptEdits")
        async with TestClient(TestServer(dash.app)) as c:
            return await fn(c, {localauth.HEADER: dash.local_token})
    return asyncio.run(run())


def test_no_desk_set_means_no_button_and_404():
    async def fn(c, h):
        st = await (await c.get("/phone/desk/state", headers=h)).json()
        return st, (await c.get("/phone/desk", headers=h)).status, \
            (await c.post("/phone/desk/event", headers=h, json={"id": "alpha", "op": "done"})).status
    assert _go(fn) == ({"on": False}, 404, 404)


def test_desk_from_the_config_file_when_no_env(a_desk, tmp_path, monkeypatch):
    monkeypatch.delenv("LEEL_DESK")
    (tmp_path / "config.json").write_text(json.dumps({"desk": str(a_desk)}))
    assert desk.state()["on"] is True


def test_local_requests_need_the_launch_token(a_desk):
    async def fn(c, _h):
        return [(await c.get("/phone/desk")).status, (await c.get("/phone/desk/state")).status,
                (await c.post("/phone/desk/event", json={"id": "alpha", "op": "done"})).status]
    assert _go(fn) == [403, 403, 403]
    assert not (a_desk / "events.jsonl").exists()


def test_the_phone_needs_its_own_login(a_desk):
    phone.update(enabled=True)
    tok = phone.web_token()

    async def fn(c, _h):
        out = [(await c.get("/phone/desk/state", headers=REMOTE)).status,
               (await c.post("/phone/desk/event", headers=REMOTE, json={"id": "alpha", "op": "done"})).status]
        ck = dict(REMOTE, Cookie=f"mem_k={tok}")
        out.append((await c.get("/phone/desk/state", headers=ck)).status)
        out.append((await c.post("/phone/desk/event", headers=ck, json={"id": "alpha", "op": "done"})).status)
        return out
    assert _go(fn) == [401, 401, 200, 200]
    assert json.loads((a_desk / "events.jsonl").read_text())["by"] == "phone"


def test_state_counts_and_page_with_a_way_back(a_desk):
    async def fn(c, h):
        st = await (await c.get("/phone/desk/state", headers=h)).json()
        return st, await (await c.get("/phone/desk", headers=h)).text()
    st, page = _go(fn)
    assert st == {"on": True, "soon": 1, "unknown": 1}
    assert "alpha:soon" in page and 'href="/phone"' in page


def test_a_tap_lands_in_the_ledger_with_proof_and_the_deadline_it_closed(a_desk):
    async def fn(c, h):
        r = await c.post("/phone/desk/event", headers=h, json={"id": "alpha", "op": "done", "note": "shot.png"})
        return r.status, await (await c.get("/phone/desk", headers=h)).text()
    status, page = _go(fn)
    e = json.loads((a_desk / "events.jsonl").read_text())
    assert status == 200 and "alpha:done" in page
    assert e == {"id": "alpha", "op": "done", "by": "window", "note": "shot.png",
                 "proof": "shot.png", "due": "2030-01-01 10:00"}


def test_unknown_op_ambiguous_id_and_bad_json_write_nothing(a_desk):
    async def fn(c, h):
        return [(await c.post("/phone/desk/event", headers=h, json={"id": "alpha", "op": "rm -rf"})).status,
                (await c.post("/phone/desk/event", headers=h, json={"id": "al", "op": "done"})).status,
                (await c.post("/phone/desk/event", headers=h, data=b"nope")).status]
    assert _go(fn) == [400, 400, 400]
    assert not (a_desk / "events.jsonl").exists()


def test_the_open_board_can_tell_when_the_ledger_moved(a_desk):
    (a_desk / "desk.py").write_text(FAKE.replace('return {"items":', 'return {"rev": str(len(done)), "items":'))

    async def fn(c, h):
        a = await (await c.get("/phone/desk/rev", headers=h)).text()
        await c.post("/phone/desk/event", headers=h, json={"id": "beta", "op": "done"})
        return a, await (await c.get("/phone/desk/rev", headers=h)).text(), (await c.get("/phone/desk/rev")).status
    assert _go(fn) == ("0", "1", 403)


def test_another_site_cannot_tap_for_you(a_desk):
    async def fn(c, h):
        return (await c.post("/phone/desk/event", headers=dict(h, Origin="https://evil.example"),
                             json={"id": "alpha", "op": "done"})).status
    assert _go(fn) == 403
    assert not (a_desk / "events.jsonl").exists()


def test_a_broken_desk_does_not_break_the_phone(a_desk):
    (a_desk / "desk.py").write_text("raise RuntimeError('boom')")

    async def fn(c, h):
        st = await (await c.get("/phone/desk/state", headers=h)).json()
        return st["on"], (await c.get("/phone/desk", headers=h)).status, (await c.get("/phone", headers=h)).status
    assert _go(fn) == (False, 500, 200)


# ---- a desk.py is somebody's script: nothing it does may take the phone app down ----

async def _all(c, h):
    out = {}
    for path in ("/phone/desk/state", "/phone/desk/rev", "/phone/desk"):
        r = await asyncio.wait_for(c.get(path, headers=h), 10)
        out[path.rsplit("/", 1)[1]] = (r.status, await r.text())
    out["phone"] = (await c.get("/phone", headers=h)).status
    return out


@pytest.mark.parametrize("source", ["import sys\nsys.exit(3)",
                                    "def sync():\n    raise SystemExit('bye')\ndef board(l, live=False): return ''",
                                    "def sync(): return {'items': []}\ndef board(l, live=False):\n    import sys; sys.exit(1)"])
def test_a_desk_that_calls_exit_does_not_stop_the_app(a_desk, source):
    """SystemExit raised inside a request handler stops the whole event loop."""
    (a_desk / "desk.py").write_text(source)
    out = _go(_all)
    assert out["phone"] == 200 and out["desk"][0] == 500 and "exited" in out["desk"][1]


def test_a_desk_that_hangs_is_given_up_on(a_desk, monkeypatch):
    import time
    monkeypatch.setenv("LEEL_DESK_TIMEOUT", "0.3")
    (a_desk / "desk.py").write_text("import time\ndef sync():\n    time.sleep(2)\n    return {'items': []}\n"
                                    "def board(l, live=False): return '<body>x'")
    t = time.time()
    out = _go(_all)
    assert time.time() - t < 1.9                                  # three calls, none waited for the desk
    assert json.loads(out["state"][1])["on"] is False and "too long" in out["state"][1]
    assert out["rev"][0] == 500 and out["desk"][0] == 500 and out["phone"] == 200
    assert desk.POOL._max_workers == 2                            # a hung desk can hold two threads, not the app's pool


def test_a_tap_on_a_hung_desk_fails_cleanly(a_desk, monkeypatch):
    monkeypatch.setenv("LEEL_DESK_TIMEOUT", "0.3")
    (a_desk / "desk.py").write_text(FAKE + "\nimport time\n_sync = sync\ndef sync():\n    time.sleep(2)\n    return _sync()\n")

    async def fn(c, h):
        r = await c.post("/phone/desk/event", headers=h, json={"id": "alpha", "op": "done"})
        return r.status, await r.text()
    status, text = _go(fn)
    assert status == 500 and "too long" in text


@pytest.mark.parametrize("source, on", [
    ("def sync(): return None\ndef board(l, live=False): return '<body>x'", False),
    ("def sync(): return {}\ndef board(l, live=False): return 5", True),
    ("def sync(): return {'items': [1, 'a', None, {'status': 'soon'}], 'rev': 5}\ndef board(l, live=False): return None", True)])
def test_a_ledger_or_page_of_the_wrong_shape_is_an_error_not_a_crash(a_desk, source, on):
    (a_desk / "desk.py").write_text(source)
    out = _go(_all)
    st = json.loads(out["state"][1])
    assert st["on"] is on and out["phone"] == 200
    assert out["desk"][0] == 500 and out["desk"][1].startswith("The desk could not be read")
    if on:
        assert out["rev"][0] == 200 and st["unknown"] == 0


def test_a_desk_that_fails_while_recording_a_tap_answers_500(a_desk):
    (a_desk / "desk.py").write_text(FAKE.replace('with LOG.open("a") as fh:', 'raise SystemExit("disk full")\n    with LOG.open("a") as fh:'))

    async def fn(c, h):
        r = await c.post("/phone/desk/event", headers=h, json={"id": "alpha", "op": "done"})
        return r.status, await r.text(), (await c.get("/phone", headers=h)).status
    status, text, phone_page = _go(fn)
    assert status == 500 and "disk full" in text and phone_page == 200


def test_a_relative_desk_path_is_taken_from_home_not_the_working_directory(a_desk, tmp_path, monkeypatch):
    monkeypatch.delenv("LEEL_DESK")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path / "desk")                          # the wrong place to resolve "desk" from
    (tmp_path / "config.json").write_text(json.dumps({"desk": "desk"}))
    assert desk.folder() == tmp_path / "desk"
    (tmp_path / "config.json").write_text(json.dumps({"desk": "~/desk"}))
    assert desk.folder() == tmp_path / "desk"


@pytest.mark.parametrize("value", [5, True, ["desk"], {"path": "desk"}, None, ""])
def test_a_desk_setting_that_is_not_a_path_means_no_desk(a_desk, tmp_path, monkeypatch, value):
    monkeypatch.delenv("LEEL_DESK")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "True").mkdir()
    (tmp_path / "True" / "desk.py").write_text(FAKE)
    (tmp_path / "config.json").write_text(json.dumps({"desk": value}))
    assert desk.folder() is None and desk.state() == {"on": False}


def test_an_edited_desk_is_picked_up_even_within_the_same_second(a_desk):
    import os
    assert desk.state()["soon"] == 1
    st = (a_desk / "desk.py").stat()
    (a_desk / "desk.py").write_text(FAKE.replace('"status": "soon"', '"status": "open"') + "\n")
    os.utime(a_desk / "desk.py", ns=(st.st_atime_ns, st.st_mtime_ns))    # same timestamp, different file
    assert desk.state()["soon"] == 0


def test_every_desk_route_needs_the_phone_login_from_outside(a_desk):
    phone.update(enabled=True)

    async def fn(c, _h):
        gets = [(await c.get(p, headers=REMOTE)).status for p in ("/phone/desk", "/phone/desk/state", "/phone/desk/rev")]
        return gets + [(await c.post("/phone/desk/event", headers=REMOTE, json={"id": "alpha", "op": "done"})).status]
    assert _go(fn) == [401, 401, 401, 401]
    phone.update(enabled=False)
    assert _go(fn) == [403, 403, 403, 403]
    assert not (a_desk / "events.jsonl").exists()


def test_the_desk_button_is_a_44px_target():
    """Drawn at 40px beside the screen button; the tappable area reaches 44px."""
    import re
    from leel.voice.server import UI_DIR
    css = (UI_DIR / "phone.css").read_text()
    size = re.search(r"\.screen-btn \{[^}]*width: (\d+)px; height: (\d+)px", css)
    grow = re.search(r"\.desk-btn::after \{[^}]*inset: -(\d+)px", css)
    assert size and grow and "place-self: stretch" in css          # without stretch the grid shrinks it to nothing
    past_border = int(grow.group(1)) - 1                           # the inset is measured from inside the 1px border
    assert int(size.group(1)) + 2 * past_border >= 44 and int(size.group(2)) + 2 * past_border >= 44
