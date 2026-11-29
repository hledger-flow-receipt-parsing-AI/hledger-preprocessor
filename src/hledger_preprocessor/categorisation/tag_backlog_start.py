"""``--tag-backlog``: the start, made to show the first page at once.

The rest of the program takes seconds to import, and so does reading the
receipts and the bank CSVs.  So, when the tag backlog is all the command
asks for:

  1. the screen as it was left is painted straight from a small file,
     before anything but the standard library is imported;
  2. the screen's own process is loaded without the run-time type checks
     (their decorator compiles every function again at import: a second);
  3. the screen starts from the list as it was read last time, and another
     process reads it again when it is not up to date
     (tag_backlog_screen).

Only the standard library is imported at the top of this module, and no
type checks are used in it: it runs before step 2.
"""

import os
import sys

# The picture of the screen as it was left: rows of (colours, text).
PAGE_FILENAME = ".tag_backlog_page.json"
# As urwid does it: its own start then changes nothing on the terminal.
ENTER_SCREEN = "\x1b7\x1b[?1049h\x1b[?25l\x1b[?7l"
LEAVE_SCREEN = "\x1b[?7h\x1b[?25h\x1b[?1049l\x1b8"


def config_path_of(arguments):
    """The config file, when *arguments* ask for the tag backlog and nothing
    else; None otherwise (the whole program then deals with them)."""
    config = None
    rest = []
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument in ("-c", "--config") and index + 1 < len(arguments):
            config = arguments[index + 1]
            index += 2
        elif argument.startswith("--config="):
            config = argument.split("=", 1)[1]
            index += 1
        else:
            rest.append(argument)
            index += 1
    if rest != ["--tag-backlog"] or not config:
        return None
    return config


def scanned_root(config_path):
    """The finance root named in the config, found without a YAML parser
    (importing one takes as long as the first page may); None when the
    line is not found."""
    try:
        with open(config_path, encoding="utf-8") as handle:
            for line in handle:
                name, colon, value = line.strip().partition(":")
                if colon and name == "root_finance_path":
                    value = value.split(" #")[0].strip().strip("'\"")
                    if value:
                        return os.path.abspath(value)
    except OSError:
        pass
    return None


def parsed_root(config_path):
    """The finance root named in the config, read properly."""
    import yaml

    with open(config_path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return os.path.abspath(data["dir_paths"]["root_finance_path"])


class LastPage:
    """The screen as it was left, painted before the program is loaded.

    ``paint`` puts the terminal on its second screen and makes it hand
    over every key as it is typed, without showing it: what is typed while
    the program loads waits for the real screen (``keeping_typed_keys``).
    ``taken_over`` is called when the real screen starts (it owns the
    second screen from then on); ``restore`` puts back what is still
    changed."""

    def __init__(self, *, root):
        self._path = os.path.join(root, PAGE_FILENAME)
        self._painted = False
        self._terminal = None

    @property
    def painted(self):
        return self._painted

    def paint(self):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return
        try:
            import json

            with open(self._path, encoding="utf-8") as handle:
                rows = json.load(handle)["rows"]
            _columns, lines = os.get_terminal_size()
        except (OSError, ValueError, KeyError, TypeError):
            return
        if not rows or lines < 3:
            return
        # The column names stay on top and the keys at the bottom when
        # the terminal is not as high as it was.
        if len(rows) > lines:
            rows = rows[: lines - 1] + rows[-1:]
        elif len(rows) < lines:
            rows = rows[:-1] + [[]] * (lines - len(rows)) + rows[-1:]
        out = [ENTER_SCREEN]
        for number, row in enumerate(rows, start=1):
            out.append(f"\x1b[{number};1H")
            for colours, text in row:
                out.append(f"\x1b[0;{colours}m{text}" if colours else text)
            out.append("\x1b[0m\x1b[K")
        try:
            import termios

            descriptor = sys.stdin.fileno()
            self._terminal = (descriptor, termios.tcgetattr(descriptor))
            quiet = termios.tcgetattr(descriptor)
            quiet[3] &= ~(termios.ECHO | termios.ICANON)
            quiet[6][termios.VMIN] = 1
            quiet[6][termios.VTIME] = 0
            termios.tcsetattr(descriptor, termios.TCSANOW, quiet)
        except Exception:  # no terminal settings to change
            self._terminal = None
        sys.stdout.write("".join(out))
        sys.stdout.flush()
        self._painted = True

    def taken_over(self):
        self._painted = False

    def restore(self):
        if self._painted:
            sys.stdout.write(LEAVE_SCREEN)
            sys.stdout.flush()
            self._painted = False
        if self._terminal is not None:
            import termios

            descriptor, settings = self._terminal
            termios.tcsetattr(descriptor, termios.TCSADRAIN, settings)
            self._terminal = None


class keeping_typed_keys:
    """While the real screen starts: it would throw away the keys typed so
    far (``tty.setcbreak`` flushes what was typed); here it does not."""

    def __enter__(self):
        import termios
        import tty

        self._setcbreak = tty.setcbreak
        original = tty.setcbreak

        def without_flush(descriptor, when=termios.TCSANOW):
            return original(descriptor, termios.TCSANOW)

        tty.setcbreak = without_flush
        return self

    def __exit__(self, *_error):
        import tty

        tty.setcbreak = self._setcbreak
        return False


def skip_type_checks():
    """Make ``typeguard.typechecked`` do nothing in this process, when
    typeguard is not loaded yet.  Any other name of typeguard loads the real
    module."""
    if "typeguard" in sys.modules:
        return
    import importlib
    import types

    def typechecked(target=None, **_options):
        if target is None:
            return lambda function: function
        return target

    def other(name):
        if name.startswith("__"):
            # What the import system asks of any module (__path__, ...):
            # not a reason to load the real one.
            raise AttributeError(name)
        stub = sys.modules.pop("typeguard")
        try:
            real = importlib.import_module("typeguard")
        finally:
            sys.modules["typeguard"] = stub
        return getattr(real, name)

    stub = types.ModuleType("typeguard")
    setattr(stub, "typechecked", typechecked)
    setattr(stub, "__getattr__", other)
    sys.modules["typeguard"] = stub


def run(*, config_path, root=None):
    """The tag backlog of the finance root of *config_path*; the exit
    code."""
    page = None
    scanned = root or scanned_root(config_path)
    if scanned is not None:
        page = LastPage(root=scanned)
        page.paint()
    try:
        skip_type_checks()
        from hledger_preprocessor.categorisation.tag_backlog_screen import (
            run_tag_backlog_tui,
        )

        if page is None or not page.painted:
            return run_tag_backlog_tui(
                config_path=config_path,
                root=root or parsed_root(config_path),
            )
        with keeping_typed_keys():
            return run_tag_backlog_tui(
                config_path=config_path,
                root=root or parsed_root(config_path),
                before_screen=page.taken_over,
            )
    finally:
        if page is not None:
            page.restore()


def main():
    """The console command, when it asks for the tag backlog only."""
    config_path = config_path_of(sys.argv[1:])
    if config_path is None or not os.path.isfile(config_path):
        # Not for this start after all: the whole program says why.
        from hledger_preprocessor.__main__ import main as whole_program

        whole_program()
        return
    sys.exit(run(config_path=config_path))
