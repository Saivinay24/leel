"""Time an explicit synthetic CLI turn and its follow-up. Uses provider quota."""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from leel.adapters import Turn, get


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["codex", "opencode"])
    parser.add_argument("--model", default="")
    args = parser.parse_args()
    agent = get(args.agent)
    session = ""
    with tempfile.TemporaryDirectory() as cwd:
        for prompt in ("Do not use tools. Reply only LEEL_OK.",
                       "Do not use tools. Repeat your last reply exactly."):
            state = Turn(session=session)
            cmd = agent.headless_argv(prompt, session, args.model)
            start = time.perf_counter()
            first = None
            reply = []
            with subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True) as proc:
                for line in proc.stdout:
                    for event in agent.parse(line, state):
                        if event["kind"] == "assistant":
                            first = first or time.perf_counter()
                            reply.append(event["text"])
                status = proc.wait()
            ok = not status and not state.error and "".join(reply).strip() == "LEEL_OK"
            print(json.dumps(dict(agent=args.agent, model=args.model or "default",
                                  resumed=bool(session), ok=ok,
                                  first_text_ms=round((first-start)*1000) if first else None,
                                  total_ms=round((time.perf_counter()-start)*1000))), flush=True)
            if not ok or not state.session or (session and session != state.session):
                raise SystemExit("No verified reply/session. Check CLI login and model.")
            session = state.session


if __name__ == "__main__":
    main()
