#!/bin/sh
# leel: one-screen diagnosis of the INSTALL (the app, its Python, its imports).
# For the memory itself, run `leel doctor`. Answers "is this even the build I
# think it is" first, because three separate fixes once looked broken when the
# machine was still running the old one.
PREFIX="${LEEL_PREFIX:-$HOME/Library/Application Support/Leel}"
V="$PREFIX/venv/bin/python"
echo "machine   : $(uname -m)  apple-silicon=$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)"

if [ -f "$PREFIX/install-receipt" ]; then
  echo "installed : $(grep -E '^(commit|mode|installed)=' "$PREFIX/install-receipt" | tr '\n' ' ')"
  echo "source    : $(sed -n 's/^source=//p' "$PREFIX/install-receipt")"
  APP="$(sed -n 's/^app=//p' "$PREFIX/install-receipt")"
else
  echo "installed : no receipt in $PREFIX (not installed by install.sh)"
  APP=""
fi
[ -n "$APP" ] || APP="$HOME/Applications/Leel.app"

if [ -d "$APP" ]; then
  echo "app       : $APP  exec=$(grep -c '^exec' "$APP/Contents/MacOS/Leel") arch=$(grep -c hw.optional.arm64 "$APP/Contents/MacOS/Leel") icon=$([ -f "$APP/Contents/Resources/icon.icns" ] && echo yes || echo no)"
else
  echo "app       : $APP MISSING"
fi
echo "running   : $(pgrep -f "$PREFIX/venv/bin/python.* -m leel voice" | wc -l | tr -d ' ') process(es)"

if [ -x "$V" ]; then
  echo "python    : $("$V" -c 'import sys,platform;print(sys.version.split()[0], platform.machine())' 2>&1 | head -1)"
  echo "pip       : $("$V" -m pip --version 2>&1 | awk '{print $2}')"
  for m in leel webview numpy certifi sounddevice; do
    if "$V" -c "import $m" 2>/dev/null; then echo "import $m: ok"
    else echo "import $m: FAILED"; fi
  done
  echo "https     : $("$V" -c 'import ssl,urllib.request,certifi;urllib.request.urlopen("https://github.com",timeout=15,context=ssl.create_default_context(cafile=certifi.where()));print("ok")' 2>&1 | tail -1 | cut -c1-60)"
  echo "models    : $("$V" -m leel models 2>&1 | tail -2 | head -1)"
else
  echo "python    : $V MISSING (run install.sh)"
fi
echo "--- log ---"
grep -E '^\[(leel|mem)\]|error -|ModuleNotFound|incompatible architecture|CERTIFICATE' "$HOME/Library/Logs/Leel.log" 2>/dev/null | tail -5
