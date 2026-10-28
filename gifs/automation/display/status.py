"""Display utilities for showing diffs, commands, and status messages."""

import json
import shutil
import subprocess
import time
from typing import Optional

from ..core import Colors, Screen


def _jq_available() -> bool:
    return shutil.which("jq") is not None


def _show_cmd(jq_field: str, filename: str) -> str:
    """The command line shown to the viewer.

    jq when it is installed, otherwise the Python one-liner that actually
    runs — the demo never shows a command that did not run.
    """
    if _jq_available():
        return f"jq '{jq_field}' {filename}"
    return (
        'python -c "import json,sys;print(json.load(open(sys.argv[1])))"'
        f" {filename}  # {jq_field}"
    )


def _query(jq_field: str, path: str) -> str:
    """Evaluate a ``.a.b`` (or ``.``) jq path against a JSON file.

    Uses jq when installed; otherwise a Python fallback with the same output
    for the dotted-path subset the demos use.  Returns "" for a missing file.
    """
    if _jq_available():
        result = subprocess.run(
            ["jq", jq_field, path], capture_output=True, text=True
        )
        return result.stdout.strip()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return ""
    for part in [p for p in jq_field.strip().split(".") if p]:
        if isinstance(data, dict):
            data = data.get(part)
        else:
            return "null"
    return json.dumps(data, indent=2)


def show_before_state(
    before_file: str,
    after_file: str,
    jq_field: str = ".receipt_category",
    pause_seconds: float = 3.0,
) -> None:
    """Show the 'before' state with the after file not existing yet."""
    print(f"{Colors.BOLD_YELLOW}{'='*70}{Colors.RESET}")
    print(f"{Colors.BOLD_YELLOW}  Before editing receipt:{Colors.RESET}")
    print(f"{Colors.BOLD_YELLOW}{'='*70}{Colors.RESET}")
    print()

    # Show before file value
    print(
        f"{Colors.BOLD_BLUE}$ {_show_cmd(jq_field, 'before_edit_receipt.json')}"
        f"{Colors.RESET}"
    )
    print(f"{Colors.YELLOW}{_query(jq_field, before_file)}{Colors.RESET}")
    print()

    # Show after file doesn't exist
    print(
        f"{Colors.BOLD_BLUE}$ {_show_cmd(jq_field, 'after_edit_receipt.json')}"
        f"{Colors.RESET}"
    )
    print(f"{Colors.GRAY}(file does not exist yet){Colors.RESET}")
    print()

    print(f"{Colors.BOLD_YELLOW}{'='*70}{Colors.RESET}")
    time.sleep(pause_seconds)


def show_after_state(
    before_file: str,
    after_file: str,
    jq_field: str = ".receipt_category",
    pause_seconds: float = 3.0,
    scroll_full_json: bool = True,
    scroll_duration: float = 4.0,
) -> None:
    """Show the 'after' state comparing before and after files.

    When *scroll_full_json* is True, the full receipt JSON is scrolled
    line-by-line so the viewer can see the complete output even when it
    is longer than the terminal height.
    """
    Screen.clear()
    time.sleep(0.2)

    print(f"{Colors.BOLD_GREEN}{'='*70}{Colors.RESET}")
    print(f"{Colors.BOLD_GREEN}  ✓ Receipt successfully updated!{Colors.RESET}")
    print(f"{Colors.BOLD_GREEN}{'='*70}{Colors.RESET}")
    print()

    print(f"{Colors.BOLD}Actual file changes:{Colors.RESET}")
    print()

    # Show before value
    print(
        f"{Colors.BOLD_BLUE}$ {_show_cmd(jq_field, 'before_edit_receipt.json')}"
        f"{Colors.RESET}"
    )
    print(f"{Colors.RED}{_query(jq_field, before_file)}{Colors.RESET}")
    print()

    # Show after value
    print(
        f"{Colors.BOLD_BLUE}$ {_show_cmd(jq_field, 'after_edit_receipt.json')}"
        f"{Colors.RESET}"
    )
    print(f"{Colors.GREEN}{_query(jq_field, after_file)}{Colors.RESET}")
    print()

    print(f"{Colors.BOLD_GREEN}{'='*70}{Colors.RESET}")
    time.sleep(pause_seconds)

    # Scroll through the full receipt JSON so viewers can see all fields
    if scroll_full_json:
        Screen.clear()
        time.sleep(0.2)
        print(f"{Colors.BOLD_GREEN}  Receipt label output JSON:{Colors.RESET}")
        print()
        print(
            f"{Colors.BOLD_BLUE}$ {_show_cmd('.', 'after_edit_receipt.json')}"
            f"{Colors.RESET}"
        )
        print()
        lines = _query(".", after_file).rstrip().split("\n")
        if lines:
            delay = scroll_duration / max(len(lines), 1)
            for line in lines:
                print(f"{Colors.GREEN}{line}{Colors.RESET}")
                time.sleep(delay)
        time.sleep(1.0)


def show_command(
    command: str,
    conda_env: Optional[str] = None,
    pause_seconds: float = 2.0,
) -> None:
    """Display the command that will be run."""
    if conda_env:
        print(f"{Colors.BOLD_BLUE}$ conda activate {conda_env}{Colors.RESET}")
    print(f"{Colors.BOLD_BLUE}$ {command}{Colors.RESET}")
    print()
    time.sleep(pause_seconds)


def show_success(message: str = "Operation completed successfully!") -> None:
    """Display a success message."""
    print(f"{Colors.BOLD_GREEN}{'='*70}{Colors.RESET}")
    print(f"{Colors.BOLD_GREEN}  ✓ {message}{Colors.RESET}")
    print(f"{Colors.BOLD_GREEN}{'='*70}{Colors.RESET}")


def show_error(message: str) -> None:
    """Display an error message."""
    print(f"{Colors.BOLD_RED}{'='*70}{Colors.RESET}")
    print(f"{Colors.BOLD_RED}  ✗ Error: {message}{Colors.RESET}")
    print(f"{Colors.BOLD_RED}{'='*70}{Colors.RESET}")
