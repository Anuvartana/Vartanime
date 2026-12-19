# Plain console log helpers for the backend. The styled UI lives in the Expo
# app (`app/`) — nothing here renders a TUI or ANSI escapes.
import sys

# Windows pipes default to cp1252 which can't encode emoji — force UTF-8 so
# log prints never crash.
def _force_utf8(stream):
  reconf = getattr(stream, "reconfigure", None)
  if callable(reconf):
    try:
      reconf(encoding="utf-8", errors="replace")
    except (ValueError, OSError):
      pass


for _s in (sys.stdout, sys.stderr):
  _force_utf8(_s)


def style(text, *_):
  # Callers pass Palette.* color codes; the log is plain text now.
  return str(text)


class Palette:
  # Attribute names kept so callers stay unchanged.
  primary = accent = error = warning = secondary = success = 0
  muted = border = text = dim = surface = 0


def _emit(icon, msg):
  stream = sys.stdout or sys.stderr
  if stream is None:  # no console attached: nothing to log to
    return
  try:
    stream.write(f"  {icon}  {msg}\n")
  except Exception:
    pass


def print_step(msg):
  _emit("➜", msg)


def print_success(msg):
  _emit("✓", msg)


def print_error(msg):
  _emit("✘", msg)


def print_warning(msg):
  _emit("⚠", msg)


class _Progress:
  # No-op: download progress reaches the app through the HTTP job API.
  def __enter__(self):
    return self

  def __exit__(self, *exc):
    return False

  def __call__(self, n=None):
    pass


def progress(desc="", total=None, out=None):
  return _Progress()
