#!/bin/sh
# Leel installer. Two ways in, one script:
#
#   from a clone (works while the repository is private):
#     git clone https://github.com/Saivinay24/leel && cd leel && ./install.sh
#
#   piped (once the repository is public):
#     curl -fsSL https://raw.githubusercontent.com/Saivinay24/leel/main/install.sh | sh
#
# Re-running it is the upgrade: `git pull && ./install.sh`, or the curl line
# again. It never needs sudo and never writes outside your home directory.
#
# WHY A SCRIPT AND NOT A .DMG
# macOS quarantines anything a browser downloads, and Gatekeeper refuses a
# quarantined app that is not notarised (a paid Apple Developer ID). Neither
# curl nor git sets that attribute, and an app BUILT on the machine it runs on
# never carries it. So this installs the package, then builds Leel.app locally.
#
# WHAT IT TOUCHES
#   ~/Library/Application Support/Leel/   its own Python environment
#   ~/Applications/Leel.app               the app
#   ~/.local/bin/leel                     a symlink, so `leel` works in a terminal
#   Claude Code                           the leel plugin, via `claude plugin`
#   ~/.leel-voice/models                  speech models, only if you say yes
# Your memory itself lives in ~/.leel and is created on first use, not here.

set -eu

REPO_URL="https://github.com/Saivinay24/leel"
REPO_SLUG="Saivinay24/leel"
# A tarball, not git+https: pip fetches it itself, so a Mac with no git (no
# Xcode Command Line Tools) installs without a system dialog in the way.
DEFAULT_SRC="https://github.com/Saivinay24/leel/archive/refs/heads/main.tar.gz"
APP_NAME="Leel"
MIN_PY_MINOR=10

# ---- output ---------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  B=$(printf '\033[1m'); Y=$(printf '\033[33m'); R=$(printf '\033[31m')
  D=$(printf '\033[2m'); Z=$(printf '\033[0m')
else
  B=''; Y=''; R=''; D=''; Z=''
fi
say()  { printf '  %s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$Y" "$Z" "$*"; }
step() { printf '  %s·%s %s\n' "$D" "$Z" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$Z" "$*"; }
die()  { printf '\n  %s✗ %s%s\n\n' "$R" "$*" "$Z" >&2; exit 1; }

# ---- options ----------------------------------------------------------------
# A piped script has no file to read back for --help.
usage() {
  cat <<'HELP'
Leel installer. Run ./install.sh from a checkout or pipe the installer to sh.

Options (after `sh -s --` when piped):
  --voice-models      also download the speech models now (~365 MB)
  --no-voice-models   skip them (fetch later with: leel models --fetch)
  --no-hands          skip Cua Driver, the part that controls Mac apps
  --no-claude         do not touch Claude Code at all
  -h, --help          this text

Environment overrides (for forks and testing):
  LEEL_SRC         what pip installs: a local checkout, a tarball, or a URL
                   (default: this checkout when run from one, else the repo)
  LEEL_PLUGIN_SRC  the Claude Code marketplace source: a path or owner/repo
  LEEL_PREFIX      where the venv goes (default ~/Library/Application Support/Leel)
  LEEL_APP_TO      where Leel.app goes (default ~/Applications)
  LEEL_VOICE_MODELS=yes|no   same as the two flags above

HELP
}

MODELS="${LEEL_VOICE_MODELS:-ask}"
HANDS=1
CLAUDE=1
for arg in "$@"; do
  case "$arg" in
    --voice-models)    MODELS=yes ;;
    --no-voice-models) MODELS=no ;;
    --with-hands)      HANDS=1 ;;
    --no-hands)        HANDS=0 ;;
    --no-claude)       CLAUDE=0 ;;
    -h|--help)         usage; exit 0 ;;
    *) die "unknown option: $arg (try --help)" ;;
  esac
done

printf '\n  %sleel%s  ·  a model of you that any agent can read\n\n' "$B" "$Z"

# ---- 0. where from ----------------------------------------------------------
# Run as a file from inside a checkout: install THAT checkout, and point Claude
# Code's marketplace at it, so a private clone needs no GitHub access past the
# clone itself. Piped from curl, $0 is the shell, not a path, and the source is
# the repository.
MODE=curl
HERE=""
case "$0" in
  *install.sh)
    HERE="$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)"
    if [ -n "$HERE" ] && [ -f "$HERE/pyproject.toml" ] \
       && [ -f "$HERE/.claude-plugin/marketplace.json" ]; then
      MODE=clone
    fi
    ;;
esac
if [ "$MODE" = clone ]; then
  SRC="${LEEL_SRC:-$HERE}"
else
  SRC="${LEEL_SRC:-$DEFAULT_SRC}"
fi
# The marketplace follows the package: a local checkout serves both, the
# repository serves both. Never one from here and the other from there.
if [ -n "${LEEL_PLUGIN_SRC:-}" ]; then
  PLUGIN_SRC="$LEEL_PLUGIN_SRC"
elif [ -d "$SRC" ] && [ -f "$SRC/.claude-plugin/marketplace.json" ]; then
  PLUGIN_SRC="$(cd "$SRC" && pwd)"
else
  PLUGIN_SRC="$REPO_SLUG"
fi
PREFIX="${LEEL_PREFIX:-$HOME/Library/Application Support/Leel}"
APP_DIR="${LEEL_APP_TO:-$HOME/Applications}"
BIN_DIR="$HOME/.local/bin"
VENV="$PREFIX/venv"
step "installing from $SRC ($MODE mode)"

# ---- 1. a Mac ---------------------------------------------------------------
if [ "$(uname -s)" != "Darwin" ]; then
  say "This installs the macOS app. Elsewhere the memory half works on its own:"
  say ""
  say "    pip install \"leel @ $DEFAULT_SRC\""
  say ""
  exit 1
fi

# ---- 2. a Python new enough -------------------------------------------------
# Checked BEFORE anything is created, so a machine that cannot run this ends up
# with nothing rather than a half-built directory. Homebrew and python.org put
# theirs outside a non-login shell's PATH often enough to look there too.
PY=""
for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3 \
                 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
                 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  p="$(command -v "$candidate" 2>/dev/null || true)"
  [ -n "$p" ] || continue
  # /usr/bin/python3 without the Command Line Tools is a stub that opens a GUI
  # installer and exits non-zero: treat that as "not here", which it is.
  v="$("$p" -c 'import sys; print(sys.version_info[1] if sys.version_info[0]==3 else 0)' 2>/dev/null || echo 0)"
  if [ "$v" -ge "$MIN_PY_MINOR" ] 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  printf '\n  %sLeel needs Python 3.%s or newer, and this Mac does not have one.%s\n\n' "$R" "$MIN_PY_MINOR" "$Z"
  say "The python3 that comes with Apple's Command Line Tools is 3.9. Any one of:"
  say ""
  say "    brew install python@3.12                       # with Homebrew"
  say "    https://www.python.org/downloads/macos/        # the official installer"
  say ""
  say "Then run this again. Nothing has been installed."
  exit 1
fi
ok "python $("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])') ($PY)"

if [ "$MODE" = curl ] && printf '%s' "$SRC" | grep -q '^git+'; then
  command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1 \
    || die "git is needed to install from $REPO_URL.
      Run: xcode-select --install   (Apple's Command Line Tools), then this again."
fi

# ---- 3. its own environment -------------------------------------------------
# A venv of its own, never the system Python and never --user: this pulls
# onnxruntime, numpy and ctranslate2, and putting those into whatever
# interpreter was first on PATH is how you break somebody else's project.
mkdir -p "$PREFIX" || die "cannot write to $PREFIX"
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c \
     "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_PY_MINOR) else 1)" 2>/dev/null; then
  # The Python it was made from was removed or upgraded away: rebuild it.
  step "the old environment no longer runs; rebuilding it"
  "$PY" -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$VENV"
fi
if [ ! -x "$VENV/bin/python" ]; then
  "$PY" -m venv "$VENV" 2>/dev/null || die "could not create a virtualenv in $VENV.
      Try: $PY -m ensurepip --upgrade"
  ok "environment created ($VENV)"
else
  ok "environment reused ($VENV)"
fi

# ---- 4. the package ---------------------------------------------------------
# BOTH EXTRAS, AND `gui` IS THE ONE THAT MAKES A WINDOW EXIST. `voice` is the
# microphone and speech; `gui` is pywebview. With only `voice` the app starts,
# serves its UI to nobody, and the Dock icon bounces and dies.
step "installing leel and the window's libraries (a few minutes the first time)"
"$VENV/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
if printf '%s' "$SRC" | grep -q '://'; then
  SPEC="leel[voice,gui] @ $SRC"
else
  SPEC="$SRC[voice,gui]"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade "$SPEC" \
  || die "could not install from:
      $SRC
    Check your internet connection. Even a local install needs packages.
    If that address is wrong, set LEEL_SRC and run this again."

# pip exiting 0 is not the same as the window existing: some pip versions drop
# extras on a direct-URL requirement and --quiet hides it. Ask the interpreter.
MISSING=""
"$VENV/bin/python" -c "import webview" 2>/dev/null || MISSING="$MISSING pywebview"
"$VENV/bin/python" -c "import aiohttp" 2>/dev/null || MISSING="$MISSING aiohttp>=3.9"
"$VENV/bin/python" -c "import numpy"   2>/dev/null || MISSING="$MISSING numpy>=1.24"
"$VENV/bin/python" -c "import certifi" 2>/dev/null || MISSING="$MISSING certifi"
if [ -n "$MISSING" ]; then
  step "repairing:$MISSING"
  # shellcheck disable=SC2086
  "$VENV/bin/python" -m pip install --upgrade $MISSING || die "could not install:$MISSING"
fi
"$VENV/bin/python" -c "import webview" 2>/dev/null \
  || die "pywebview would not install, so the app has no window to open.
    For the browser address, run:  \"$VENV/bin/leel\" voice --browser"

# AND REPLACE LEEL'S OWN FILES, UNCONDITIONALLY. The version string does not
# change between commits, and pip treats "0.1.0 is already installed" as done,
# so without this a re-run would keep the old code. --no-deps keeps it to
# seconds; --no-cache-dir because pip's wheel cache is keyed on name and
# version, not on the bytes it was built from.
"$VENV/bin/python" -m pip install --quiet --no-cache-dir --force-reinstall \
  --no-deps "$SPEC" || die "could not replace leel from: $SRC"
ok "leel $("$VENV/bin/python" -c 'import leel; print(getattr(leel, "__version__", "?"))' 2>/dev/null)"

# Speech on the GPU, Apple Silicon only (leel/voice/gpu.py): about 1.4 s off
# every spoken reply. --no-deps because these declare torch, spaCy and
# transformers, two gigabytes the inference path never imports. Optional.
if [ "$(uname -m)" = arm64 ]; then
  if "$VENV/bin/python" -m pip install --quiet --no-deps \
       "mlx-whisper==0.4.3" "mlx-audio==0.6.5" >/dev/null 2>&1; then
    ok "speech on the GPU"
  else
    step "speech stays on the CPU (GPU libraries would not install)"
  fi
fi

# Certificates, before anything downloads over https. python.org's Python
# ships no CA store and every fetch fails with CERTIFICATE_VERIFY_FAILED.
cert_ok() {
  "$VENV/bin/python" - <<'PYCHECK' >/dev/null 2>&1
import ssl, urllib.request
try:
    import certifi
    ctx = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    ctx = ssl.create_default_context()
urllib.request.urlopen("https://pypi.org/simple/", timeout=15, context=ctx)
PYCHECK
}
if [ "$MODELS" = yes ] || [ "$HANDS" = 1 ]; then
  if ! cert_ok; then
    # The python.org repair script changes the shared Python installation.
    warn "downloads may fail. Check your connection or update certificates:"
    say "  \"$VENV/bin/python\" -m pip install --upgrade certifi"
  fi
fi

# ---- 5. the driver that controls Mac apps -----------------------------------
# Installed by default so control works out of the box. Installing it grants
# nothing: Mac access still starts off, and macOS asks before it can see or click.
# Cua Driver (github.com/trycua/cua, MIT) is a signed app installed with its own
# verified installer, pinned, telemetry off, connected to nothing else.
if [ "$HANDS" = 1 ]; then
  CUA_PIN="0.49.11"
  CUA="$BIN_DIR/cua-driver"
  HAVE="$("$CUA" --version 2>/dev/null | awk '{print $2}' || true)"
  if [ "$HAVE" = "$CUA_PIN" ]; then
    ok "cursor (Cua Driver $HAVE)"
  else
    CUA_SH="$(mktemp -t leel-cua.XXXXXX)"
    if curl -fsSL https://cua.ai/driver/install.sh -o "$CUA_SH" \
       && CUA_DRIVER_RS_VERSION="$CUA_PIN" CUA_DRIVER_RS_TELEMETRY_ENABLED=0 \
          CUA_TELEMETRY_ENABLED=0 CUA_DRIVER_NO_CONNECT=1 CUA_DRIVER_NO_TEST=1 \
          /bin/bash "$CUA_SH" --no-connect --no-test --no-modify-path </dev/null >/dev/null 2>&1; then
      ok "cursor (Cua Driver $CUA_PIN)"
    else
      warn "no cursor for now (Cua Driver would not install)"
    fi
    rm -f "$CUA_SH"
  fi
  "$CUA" telemetry disable >/dev/null 2>&1 || true
fi

# ---- 6. stop a running copy of THIS install ---------------------------------
# New code on disk is not new code in memory. Only processes running this
# venv's Python are stopped, never another install's window.
if pgrep -f "$VENV/bin/python.* -m leel voice" >/dev/null 2>&1; then
  step "closing the running Leel so the new version is what starts"
  pkill -f "$VENV/bin/python.* -m leel voice" 2>/dev/null || true
  i=0
  while pgrep -f "$VENV/bin/python.* -m leel voice" >/dev/null 2>&1 && [ $i -lt 20 ]; do
    sleep 0.5; i=$((i+1))
  done
  pkill -9 -f "$VENV/bin/python.* -m leel voice" 2>/dev/null || true
fi

# ---- 7. the app -------------------------------------------------------------
# Built here, so it carries no quarantine flag and Gatekeeper never asks.
# ~/Applications, not /Applications: no admin rights, nothing outside home.
# Spotlight and Launchpad index both; Finder's sidebar shows /Applications only.
APP_PATH="$("$VENV/bin/python" -m leel app --no-reveal --to "$APP_DIR" 2>/dev/null \
            | sed -n 's/^installed //p' || true)"
if [ -n "$APP_PATH" ] && [ -d "$APP_PATH" ]; then
  ok "$APP_PATH"
else
  APP_PATH=""
  warn "could not build the app. Run \"$VENV/bin/leel\" voice to open the window."
fi

# ---- 8. `leel` on PATH --------------------------------------------------------
# A symlink, never a shell-profile edit.
mkdir -p "$BIN_DIR"
ln -sf "$VENV/bin/leel" "$BIN_DIR/leel"
ok "leel command: $BIN_DIR/leel"
ON_PATH=0
case ":$PATH:" in *":$BIN_DIR:"*) ON_PATH=1 ;; esac

# ---- 9. Claude Code ---------------------------------------------------------
# Through Claude Code's own plugin CLI, non-interactively. This script never
# edits ~/.claude/settings.json itself. Re-running refreshes the marketplace
# and updates the plugin, which is how an upgrade reaches Claude Code too.
PLUGIN_OK=0
if [ "$CLAUDE" = 1 ] && command -v claude >/dev/null 2>&1; then
  step "wiring Claude Code (marketplace: $PLUGIN_SRC)"
  # Both commands are idempotent (exit 0 when already done). A folder
  # marketplace (clone mode) is read in place, so `git pull` alone updates
  # what Claude Code loads; a GitHub one is refreshed, then updated.
  claude plugin marketplace add "$PLUGIN_SRC" >/dev/null 2>&1 \
    || warn "could not add the marketplace: claude plugin marketplace add $PLUGIN_SRC"
  if [ ! -d "$PLUGIN_SRC" ]; then
    claude plugin marketplace update leel >/dev/null 2>&1 || true
  fi
  claude plugin install leel@leel >/dev/null 2>&1 \
    || warn "could not install the plugin: claude plugin install leel@leel"
  if [ ! -d "$PLUGIN_SRC" ]; then
    claude plugin update leel@leel >/dev/null 2>&1 || true
  fi
  if claude plugin list 2>/dev/null | grep -q 'leel@leel'; then
    PLUGIN_OK=1
    ok "Claude Code plugin leel@leel (restart any open claude session)"
  fi
elif [ "$CLAUDE" = 1 ]; then
  if command -v opencode >/dev/null 2>&1 || command -v codex >/dev/null 2>&1 \
     || command -v gemini >/dev/null 2>&1 || command -v cursor-agent >/dev/null 2>&1; then
    say "  Claude Code is absent. Choose your agent when you open Leel."
  else
    warn "No coding agent found. Leel needs one to talk to."
    say  "  Free, no account:  npm i -g opencode-ai     (Leel uses its free models)"
    say  "  Or install Codex or Claude Code and sign in."
  fi
fi

# ---- 10. the speech models, only with a yes ---------------------------------
# 365 MB. Asked rather than assumed; piped from curl, stdin is the script, so
# the question goes to the terminal directly, and with no terminal it is a no.
if [ "$MODELS" = ask ]; then
  MODELS=no
  if [ -t 1 ] && [ -r /dev/tty ] && ( : </dev/tty ) 2>/dev/null; then
    printf '  Download the speech models now? About 365 MB, needed to talk to it. [y/N] '
    read -r answer </dev/tty || answer=""
    case "$answer" in [yY]*) MODELS=yes ;; esac
  fi
fi
MODELS_OK=0
if [ "$MODELS" = yes ]; then
  step "speech models"
  if "$VENV/bin/python" -m leel models --fetch; then
    MODELS_OK=1
  else
    warn "the models did not all download. Nothing else is broken: run \`leel models --fetch\`, it resumes."
  fi
fi

# ---- 11. a receipt, for doctor and for the next run --------------------------
COMMIT=""
if [ -d "$SRC/.git" ] || git -C "$SRC" rev-parse >/dev/null 2>&1; then
  COMMIT="$(git -C "$SRC" rev-parse --short HEAD 2>/dev/null || true)"
fi
{
  echo "source=$SRC"
  echo "mode=$MODE"
  echo "commit=${COMMIT:-unknown}"
  echo "plugin_source=$PLUGIN_SRC"
  echo "app=${APP_PATH:-}"
  echo "installed=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$PREFIX/install-receipt"

# ---- 12. doctor ---------------------------------------------------------------
printf '\n'
step "leel doctor"
"$VENV/bin/leel" doctor || true

# ---- 13. what next ----------------------------------------------------------
printf '\n  %sDone.%s\n' "$B" "$Z"
if [ "$ON_PATH" = 0 ]; then
  printf '\n  %s%s is not on your PATH yet.%s Add it once:\n' "$Y" "$BIN_DIR" "$Z"
  say "  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc && exec zsh"
fi
if [ "$MODELS_OK" = 0 ]; then
  say ""
  say "${D}voice${Z}: no speech models yet. Typing works; to talk:  leel models --fetch"
fi
printf '\n  %sNext%s\n' "$B" "$Z"
if [ -n "$APP_PATH" ]; then
  say "Open Leel: Cmd Space, type Leel (it is in $APP_DIR)."
else
  say "Open the window:  leel voice"
fi
say "Choose Claude, Codex or Free on first run."
if [ "$HANDS" = 1 ]; then
  say "Under Mac access choose Ask first, and allow the two macOS switches it shows."
  say "Then type a task, for example: Open Calculator and work out 12 times 7"
  say "${D}Your model sees app names and the text in the window it works in.${Z}"
else
  say "Mac control was skipped. Run the installer again without --no-hands to add it."
fi
say ""
say "${D}Optional memory import and interview from Terminal:${Z}"
say "  leel backfill --apply && leel consolidate      # learn from past sessions"
say "  leel onboard --template ~/leel-answers.md      # ten questions; edit it, then:"
say "  leel onboard ~/leel-answers.md --apply"
if [ "$PLUGIN_OK" = 1 ]; then
  say "   Every new claude session now loads your memory. /leel:status shows it."
fi
if command -v opencode >/dev/null 2>&1; then
  say "${D}OpenCode${Z}: let its sessions read your memory too:  leel init opencode"
fi
if ! command -v cloudflared >/dev/null 2>&1; then
  say "${D}phone${Z}: to use Leel from your phone, install the free tunnel:  brew install cloudflared"
fi

printf '\n  %sUpdate%s\n' "$D" "$Z"
if [ -n "${LEEL_SRC:-}" ]; then
  say "  Run this installer again with your LEEL_SRC setting."
elif [ "$MODE" = clone ]; then
  say "  cd \"$HERE\" && git pull && ./install.sh"
else
  say "  curl -fsSL https://raw.githubusercontent.com/$REPO_SLUG/main/install.sh | sh"
fi
printf '\n  %sUninstall%s (the app, its environment and the plugin; your memory stays)\n' "$D" "$Z"
if [ "$PLUGIN_OK" = 1 ]; then
  say "  claude plugin uninstall leel@leel; claude plugin marketplace remove leel"
fi
# A custom prefix can be shared. Print only our files, quoted for pasting.
show_remove() {
  "$PY" -I -c 'import shlex, sys; print("    rm -rf --", shlex.join(sys.argv[1:]))' "$@"
}
show_remove "$VENV" "$PREFIX/install-receipt" "$APP_DIR/$APP_NAME.app" "$BIN_DIR/leel" "$HOME/Library/Logs/$APP_NAME.log"
say "  and to delete your memory and voice settings too (cannot be undone):"
show_remove "$HOME/.leel" "$HOME/.leel-voice"
printf '\n'
