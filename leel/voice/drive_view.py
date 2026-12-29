"""Window-scoped Cua reads. Keep tokens and full target identity local."""
import queue
import re
import subprocess
import time

from . import hands
from .control_map import READ, ROLES, rows as window_rows
from .quick_actions import Refused, candidates, sized, usable

STALE = "The target changed. Check the window before starting again."
GONE = "That window closed or moved. Check it and start again."
DRIVER_ERRORS = (RuntimeError, OSError, ValueError, queue.Empty, subprocess.SubprocessError)
CHROME = ("AXMenuBarItem", "AXMenuBar", "AXWindow", "AXApplication")
LIMIT = 160
SELECTABLE = ("AXRadioButton", "AXCheckBox", "AXTab", "AXMenuItem", "AXRow", "AXCell")


class Unreadable(Refused):
    """This window gave no accessibility tree. Another window of the app may."""
FIELDS = ("label", "placeholder", "title", "description")
CLOCK = re.compile(r"\b\d{1,2}:\d\d|\b(clock|timer|counter)\b", re.I)


def name(item):
    return next((item[k] for k in FIELDS if isinstance(item.get(k), str) and item[k].strip()), "")


def compact(rows):
    by_id = {r["element_index"]: r for r in rows if "element_index" in r}
    view, tokens = [], []
    for row in rows:
        role = row.get("role")
        if (not role or row.get("hidden") or row.get("visible") is False
                or hands.secure_field(row)):
            continue
        parents = []
        parent = by_id.get(row.get("parent_index"))
        while parent and len(parents) < 12 and not hands.secure_field(parent):
            parents.append((parent.get("role"), name(parent)))
            parent = by_id.get(parent.get("parent_index"))
        if parent:
            continue
        info = {k: row[k] for k in (*FIELDS, "value", "frame", "selected", "identifier", "subrole")
                if row.get(k) is not None}
        info.update(role=role, parents=parents)
        token = row.get("element_token")
        if token and row.get("enabled", True) and role in ROLES:
            info["action"] = ROLES[role]
        if not (name(info) or info.get("value") or "action" in info):
            continue
        view.append(info)
        tokens.append(token)
    return view, tokens


def close_frame(a, b):
    if not a or not b:
        return a == b
    return all(abs(a.get(k, 0) - b.get(k, 0)) <= 6 for k in ("x", "y", "w", "h", "width", "height"))


def resolve(item, view, loose=False):
    """The one row that is still this control. Loose ignores its own state, for the
    next step of a batch after Leel itself changed it."""
    skip = ("frame", "value", "selected") if loose else ("frame",)

    def same(row):
        return (all(row.get(k) == item.get(k) for k in item if k not in skip)
                and row.keys() - set(skip) == item.keys() - set(skip)
                and close_frame(row.get("frame"), item.get("frame")))
    matches = [i for i, row in enumerate(view) if same(row)]
    if matches and "action" not in item and "frame" not in item:
        return matches[0]  # plain text that repeats reads the same everywhere
    if len(matches) != 1:
        raise Refused(STALE)
    return matches[0]


def signature(view):
    return [(row["role"], name(row), row.get("value"), row.get("selected"))
            for row in view if not CLOCK.search(name(row) + " " + str(row.get("value", "")))]


def shown(view):
    """Which rows the model sees. Controls first when the window is large, in window order."""
    if len(view) <= LIMIT:
        return list(range(len(view)))
    controls = [i for i, item in enumerate(view) if "action" in item][:LIMIT * 3 // 4]
    chosen = set(controls)
    for i in range(len(view)):
        if len(chosen) >= LIMIT:
            break
        chosen.add(i)
    return sorted(chosen)


def screen(view):
    """Rows for the model: short, and only what tells one row from another."""
    picked = shown(view)
    seen = {}
    for i in picked:
        key = (view[i]["role"], name(view[i]))
        seen[key] = seen.get(key, 0) + 1
    result = []
    for i in picked:
        item = view[i]
        label = name(item)
        row = dict(id=i, role=item["role"].removeprefix("AX"), label=label[:80])
        value = item.get("value")
        if value not in ("", None, label):
            row["value"] = value[:100] if isinstance(value, str) else value
        if item.get("selected") or (item.get("selected") is False and item["role"] in SELECTABLE):
            row["selected"] = item["selected"]
        if "action" in item:
            row["action"] = item["action"]
        if seen[(item["role"], label)] > 1:
            group = next((n[:40] for _, n in item["parents"] if n), "")
            if group:
                row["in"] = group
        result.append(row)
    return result


def unreadable(app, windows):
    """One plain reason and one next step, from window facts alone."""
    rows = [w for w in windows if (w.get("app_name") or "").casefold() == app.casefold() and sized(w)]
    if not rows:
        return f"{app} has no window open. Open one and try again."
    if any(usable(w) for w in rows):
        return (f"Cannot read {app}. Allow Accessibility for Cua Driver in System Settings, "
                "or try image access with Claude or Codex.")
    if any(w.get("on_current_space") is False for w in rows):
        return f"{app} is on another desktop. Switch to that desktop and try again."
    return f"{app} is minimised or hidden. Bring its window back and try again."


class Window:
    def __init__(self, call, app, windows, title="", images=False):
        self.call, self.query, self.listed = call, "", windows
        rows = candidates(app, windows, title, strict=False)
        self.app = rows[0]["app_name"] if rows else app
        fallback = None
        for w in rows:
            self.target = {k: w[k] for k in ("pid", "window_id")}
            self.title = w.get("title") or ""
            try:
                self.read(pin=False)
            except Unreadable:
                continue
            if any(item["role"] not in CHROME for item in self.view):
                return
            if fallback is None:
                fallback = self.target, self.title
        if fallback and images:
            self.target, self.title = fallback
            self.read()
            return
        if fallback:
            raise Refused(f"Only menus or a canvas are visible in {self.app}. "
                          "Try image access with Claude or Codex.")
        if title and candidates(app, windows, strict=False):
            raise Refused(f"No readable {self.app} window has that title. Name it exactly as shown.")
        raise Refused(unreadable(app, windows))

    def pin(self):
        """The pinned window must still exist and still belong to the same app."""
        try:
            rows = self.call("list_windows", {"app": self.app}).get("windows", [])
        except DRIVER_ERRORS:
            raise Refused(GONE) from None
        self.listed = rows  # the app's windows as of this look, to spot one that opens next
        if not any(sized(w) and w.get("app_name") == self.app and
                   all(w.get(k) == v for k, v in self.target.items()) for w in rows):
            raise Refused(GONE)

    def _state(self):
        args = dict(self.target, **READ)
        if self.query:
            args["query"] = self.query
        try:
            state = self.call("get_window_state", args)
        except DRIVER_ERRORS:
            raise Unreadable(GONE) from None
        rows = state.get("elements")
        # A degraded read is empty on purpose when the window cannot be resolved.
        # One that still lists this window's elements is usable, and partial.
        if state.get("error") or not isinstance(rows, list) or (state.get("degraded") and not rows):
            raise Unreadable(GONE)
        return state

    def read(self, pin=True):
        if pin:
            self.pin()
        try:
            state = self._state()
        except Unreadable:
            if not pin:
                raise
            time.sleep(.3)  # Reads are safe to repeat. Actions never are.
            self.pin()
            state = self._state()
        self.rows = window_rows(state)
        self.view, self.tokens = compact(self.rows)
        self.partial = bool(self.query or state.get("truncated") or state.get("degraded")
                            or len(self.view) > LIMIT)

    def token(self, item):
        token = self.tokens[resolve(item, self.view)]
        if not token or self.tokens.count(token) != 1:
            raise Refused(STALE)
        return token
