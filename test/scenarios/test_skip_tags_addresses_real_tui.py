"""Round 2 of the labelling TUI, end to end in the real program:

  1. receipt A gets the tag "workbench" with Alt+t, a shop typed in by hand, and
     is labelled to the end: its label keeps the tag;
  2. receipt B's "Select Shop Address" list already offers that shop (it
     used to appear only after restarting the TUI);
  3. receipt B is skipped with Alt+s and a "y" in the red dialog: it gets
     no label, and the loop ends without error.

The US-2b.1 scenario on invented data, one extra photo (B), no AI
(--skip-ai); the home directory is replaced.
"""

import json
import os
import sys
from pathlib import Path

# pytestmark gives this test the same marks: slow, local only, real tools.
from .test_ai_suggestions_real_tui import pytestmark  # noqa: F401

ALT_S, ALT_T = "\x1bs", "\x1bt"


def _second_photo(*, root: Path) -> str:
    """A copy of the scenario's receipt photo with one pixel changed (a
    different photo for the labeller, which tells photos apart by hash),
    named to come after it."""
    from PIL import Image

    inputs = root / "receipt_images_input"
    (first,) = sorted(inputs.iterdir())
    second = inputs / f"zz_{first.stem}.jpg"
    image = Image.open(first).convert("RGB")
    red, green, blue = image.getpixel((0, 0))
    image.putpixel((0, 0), (255 - red, 255 - green, 255 - blue))
    image.save(second, "JPEG", quality=95)
    return second.name


def test_tags_skip_and_a_new_shop_on_the_next_receipt(tmp_path: Path) -> None:
    import pexpect
    import yaml

    from gifs.automation.receipt_editor import (
        FocusDriver,
        _precreate_rotation_and_crop_metadata,
    )
    from gifs.automation.tui_navigator import TuiNavigator
    from scenarios.harness.answers import to_answers
    from scenarios.harness.manifest import load_manifest
    from scenarios.harness.materialize import materialize

    home, root = tmp_path / "home", tmp_path / "finance"
    home.mkdir()
    manifest = load_manifest("US-2b.1")
    paths = materialize(manifest, str(root))
    second = _second_photo(root=root)
    _precreate_rotation_and_crop_metadata(
        yaml.safe_load(Path(paths["config"]).read_text())
    )
    answers = to_answers(manifest=manifest, config_path=paths["config"])
    shop = manifest.script["shop"]["name"]
    env_bin = Path(sys.executable).parent
    command = (
        f"env HOME={home} PATH={env_bin}{os.pathsep}{os.environ['PATH']}"
        " MPLBACKEND=Agg HLEDGER_PREPROCESSOR_HEADLESS=1"
        " TUI_LABELLER_FOCUS_MARKERS=1"
        f" bash -c 'cd {root} && hledger_preprocessor --config"
        f" {paths['config']} --tui-label-receipts --skip-ai'"
    )
    nav = TuiNavigator(
        command,
        dimensions=(50, 120),
        timeout=60,
        log_to_stdout=False,
        show_keys=False,
    )
    nav.spawn()
    child = nav.child
    # Everything the TUI writes also goes to a terminal emulator, so the
    # screen can be read whatever the driver's expects consumed.
    import pyte

    screen = pyte.Screen(120, 50)
    stream = pyte.Stream(screen)

    class _Screen:
        def write(self, data: str) -> None:
            stream.feed(data)

        def flush(self) -> None:
            pass

    child.logfile_read = _Screen()
    try:
        # Receipt A: tag it, then answer everything.
        child.expect("Can you see", timeout=60)
        nav.press_enter()
        driver = FocusDriver(nav=nav, answers=answers, timeout=30)
        first_focus = driver.wait_focus(timeout=60)
        child.send(ALT_T)
        child.expect("Tags of this receipt", timeout=20)
        child.send("workbench")
        child.send("\r")
        child.expect(r"Tags \(Alt\+t\): workbench", timeout=20)
        driver.run(first_focus=first_focus)
        child.expect("Saved manual label", timeout=60)

        # Receipt B: the shop of A is in the address list; then skip.
        child.expect("Can you see", timeout=60)
        nav.press_enter()
        driver_b = FocusDriver(
            nav=nav,
            answers={
                key: value
                for key, value in answers.items()
                if key != "address_selector"
            },
            timeout=30,
        )
        focus = driver_b.wait_focus(timeout=60)
        while focus != "address_selector":
            assert focus in answers, f"unexpected question {focus!r}"
            driver_b.key_in(question_id=focus, answer=answers[focus])
            focus = driver_b.wait_focus()
        nav.pause(1.5)
        listed = "\n".join(screen.display)
        assert f"{shop}: " in listed, listed
        child.send(ALT_S)
        child.expect("Are you sure", timeout=20)
        child.send("y")
        child.expect("Skipped receipt", timeout=30)
        child.expect(pexpect.EOF, timeout=60)
    finally:
        child.close(force=True)

    labels = [
        json.loads(path.read_text())
        for path in (root / "receipt_labels").glob(
            "*/receipt_image_to_obj_label.json"
        )
    ]
    assert len(labels) == 1, "the skipped receipt must get no label"
    (label,) = labels
    assert label["tags"] == ["workbench"]
    assert label["shop_identifier"]["name"] == shop
    assert not any(second in path for path in label["raw_img_filepaths"])
