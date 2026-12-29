"""A throwaway headless Chrome for tests, over the DevTools pipe (fds 3 and 4).
Only a test profile can load an extension this way; your own Chrome cannot."""
import fcntl
import json
import os
import select
import signal
import time


class Pipe:
    def __init__(self, argv):
        child_in, self.w = os.pipe()
        self.r, child_out = os.pipe()
        # Clear of 3 and 4, so neither dup2 can land on the other's source.
        a = fcntl.fcntl(child_in, fcntl.F_DUPFD_CLOEXEC, 20)
        b = fcntl.fcntl(child_out, fcntl.F_DUPFD_CLOEXEC, 20)
        os.close(child_in), os.close(child_out)
        self.pid = os.posix_spawn(argv[0], argv, os.environ, file_actions=[
            (os.POSIX_SPAWN_DUP2, a, 3), (os.POSIX_SPAWN_DUP2, b, 4)])
        os.close(a), os.close(b)
        self.buf, self.n = b"", 0

    def call(self, method, params=None, timeout=20):
        self.n += 1
        os.write(self.w, json.dumps({"id": self.n, "method": method,
                                     "params": params or {}}).encode() + b"\0")
        end = time.monotonic() + timeout
        while True:
            while b"\0" in self.buf:
                raw, self.buf = self.buf.split(b"\0", 1)
                got = json.loads(raw)
                if got.get("id") == self.n:
                    assert "error" not in got, got
                    return got["result"]
            assert select.select([self.r], [], [], max(0, end - time.monotonic()))[0], \
                f"Chrome did not answer {method}"
            chunk = os.read(self.r, 1 << 16)
            assert chunk, "Chrome quit"
            self.buf += chunk

    def close(self):
        try:
            self.call("Browser.close", timeout=5)
        except (AssertionError, OSError):
            pass
        os.close(self.r), os.close(self.w)
        for _ in range(50):
            if os.waitpid(self.pid, os.WNOHANG)[0]:
                return
            time.sleep(0.1)
        os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)
