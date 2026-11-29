"""``--tag-backlog``: the screen's own process.

It starts from the list as it was read last time (tag_backlog_snapshot)
and, when something the list was read from has changed, has it read again
by another process (tag_backlog_runner.refresh) whose result it takes over
while the screen is in use.  So nothing slow is imported here: no receipt
classes, no config classes, no rules.

A receipt's tags are written into its label: only the label's "tags" key
changes.  A bank row without a receipt keeps its tags in
transaction_tags.yaml (finance root).
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Callable, Optional

from hledger_core.tag_backlog import (
    KIND_BANK,
    BacklogItem,
    Save,
    TagBacklogSession,
    tags_with_traceability,
)
from hledger_core.tagging import (
    TagDefinition,
    append_tag_definition,
    load_tag_definitions,
    remove_tag_definition,
    tags_file_path,
)
from hledger_core.transaction_tags import (
    ROW_PREFIX,
    RowTags,
    TransactionTagStore,
    transaction_tags_file_path,
)
from typeguard import typechecked

from hledger_preprocessor.categorisation.tag_backlog_category import (
    CategoryChanger,
)
from hledger_preprocessor.categorisation.tag_backlog_snapshot import (
    Snapshot,
    is_stale,
    read_snapshot,
    refresh_tags,
    snapshot_path,
    stat_of,
    write_label_tags,
    write_snapshot,
)
from hledger_preprocessor.categorisation.tag_backlog_start import (
    PAGE_FILENAME,
)

TRACEABILITY_FILENAME = "traceability.yaml"
# How the screen looked last time (column widths, the line it was on).
VIEW_FILENAME = ".tag_backlog_view.json"
# What the reading process said, when it failed.
LOG_FILENAME = ".tag_backlog_refresh.log"
READING = "Reading the receipts and bank rows…"
READING_AGAIN = "Reading the list again…"
# (the list read again or None, nothing more to come, a message)
Update = tuple[Optional[list[BacklogItem]], bool, str]


class ReceiptWindow:
    """Enter in the backlog: the receipt's photo in the labeller's preview
    window (the cropped photo, else the photo as taken); Esc, in the window
    or in the list, closes it.  Nothing opens in a headless run
    (HLEDGER_PREPROCESSOR_HEADLESS)."""

    def __init__(self) -> None:
        self._figure: Any = None

    @typechecked
    def photo_of(self, *, item: BacklogItem) -> str | None:
        source = item.source if isinstance(item.source, dict) else {}
        for path in source.get("photos") or []:
            if path and os.path.isfile(path):
                return path
        return None

    def show(self, item: BacklogItem) -> tuple[bool, str]:
        path = self.photo_of(item=item)
        if path is None:
            return False, "The photo of this receipt is not found."
        if os.environ.get("HLEDGER_PREPROCESSOR_HEADLESS"):
            return False, "No receipt window in a headless run."
        try:
            from hledger_receipt_processing.receipts_to_objects.receipt_preview import (  # noqa: E501
                show_receipt_preview,
            )

            figure, _axes = show_receipt_preview(
                image_path=path,
                title=f"{item.day.isoformat()}  {item.title}",
            )
            if figure is not self._figure:
                figure.canvas.mpl_connect("key_press_event", self._key)
            # Painted now: nothing else runs the window's event loop.
            figure.canvas.draw()
            figure.canvas.flush_events()
        except Exception as error:  # no display, no GUI backend
            return (
                False,
                f"Cannot show the receipt: {type(error).__name__}: {error}",
            )
        self._figure = figure
        return (
            True,
            (
                f"Showing the receipt of {item.day.isoformat()}"
                f" ({os.path.basename(path)}) in its window."
            ),
        )

    def _key(self, event: Any) -> None:
        """Esc typed in the window itself."""
        if getattr(event, "key", None) == "escape":
            self.close()

    def pump(self) -> bool:
        """Handle the window's events; False once it is closed."""
        if self._figure is None:
            return False
        from matplotlib import pyplot as plt

        if not plt.fignum_exists(self._figure.number):
            self._figure = None
            return False
        self._figure.canvas.flush_events()
        return True

    def close(self) -> None:
        if self._figure is None:
            return
        from hledger_receipt_processing.receipts_to_objects.receipt_preview import (  # noqa: E501
            close_receipt_preview,
        )

        self._figure = None
        close_receipt_preview()


@typechecked
def make_saver(
    *, store: TransactionTagStore, snapshot_of: Callable[[], Snapshot | None]
) -> Save:
    """Write an item's tags where they belong: a bank row's in the store
    (the session saves it), a receipt's in its label.  *snapshot_of* gives
    the list in use, which notes how the label looks after the write (so
    the label is not taken for changed by someone else)."""

    def save(item: BacklogItem, tags: list[str], traceable: bool | None):
        if item.kind == KIND_BANK:
            store.set_row(
                row=RowTags(
                    row_id=item.item_id[len(ROW_PREFIX) :],
                    tags=list(tags),
                    traceable=traceable,
                    day=item.day,
                    amount=item.amount,
                    text=item.title,
                )
            )
            return
        source = item.source if isinstance(item.source, dict) else {}
        label = source.get("label")
        snapshot = snapshot_of()
        if not label or snapshot is None:
            raise FileNotFoundError("no label found for this receipt")
        words = tags_with_traceability(tags=tags, traceable=traceable)
        write_label_tags(
            label_filepath=label, tags=words, encoding=snapshot.encoding
        )
        source["label_tags"] = words
        snapshot.labels[label] = stat_of(label)
        # The receipt holds its bank rows' tags now.
        for other in item.other_ids:
            store.set_row(row=RowTags(row_id=other[len(ROW_PREFIX) :]))

    return save


class Reader:
    """The other process that reads the list again, and what the screen
    takes from it: ``poll`` gives the new list when the snapshot file has
    changed."""

    @typechecked
    def __init__(
        self,
        *,
        config_path: str,
        root: str,
        store: TransactionTagStore,
        snapshot: Snapshot | None,
    ) -> None:
        self._config_path = config_path
        self._root = root
        self._store = store
        self._path = snapshot_path(root=root)
        self.snapshot = snapshot
        self._seen = stat_of(self._path)
        self._process: Any = None
        self._again = False  # asked for while it was reading: once more
        self._log_path = os.path.join(root, LOG_FILENAME)

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        """Read the list again, out of the screen's way."""
        if self.running:
            self._again = True
            return
        with open(self._log_path, "w", encoding="utf-8") as log:
            self._process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "hledger_preprocessor.categorisation.tag_backlog_runner",
                    self._config_path,
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=os.getcwd(),
            )

    def poll(self) -> Update | None:
        """None while there is nothing new."""
        if self._process is None:
            return None
        finished = self._process.poll() is not None
        now = stat_of(self._path)
        if now != self._seen:
            self._seen = now
            fresh = read_snapshot(path=self._path)
            if fresh is not None:
                refresh_tags(snapshot=fresh, store=self._store)
                self.snapshot = fresh
                return (fresh.items, finished and fresh.complete, "")
        if not finished:
            return None
        code = self._process.returncode
        self._process = None
        if code == 0 and self._again:
            self._again = False
            self.start()
            return None
        if code == 0:
            return (None, True, "")
        return (
            None,
            True,
            f"The list could not be read again: see {self._log_path}",
        )


@typechecked
def edit_receipt_command(*, config_path: str, photo: str) -> list[str]:
    """The whole program, asked to edit the receipt of *photo*."""
    command = os.path.join(
        os.path.dirname(sys.executable), "hledger_preprocessor"
    )
    start = (
        [command]
        if os.path.isfile(command)
        else [sys.executable, "-m", "hledger_preprocessor"]
    )
    return start + ["--config", config_path, "--edit-receipt", photo]


@typechecked
def run_tag_backlog_tui(
    *,
    config_path: str,
    root: str,
    before_screen: Callable[[], None] | None = None,
) -> int:
    """The screen, from the list as it was read last time; read again
    meanwhile when it is not up to date.  *before_screen* is called when
    the screen is about to take the terminal."""
    from tui_labeller.tuis.urwid.transactions.tag_backlog_app import (
        TagBacklogApp,
    )

    try:
        definitions = load_tag_definitions(
            path=tags_file_path(root_finance_path=root)
        )
        store = TransactionTagStore.load(
            path=transaction_tags_file_path(root_finance_path=root)
        )
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    snapshot = read_snapshot(path=snapshot_path(root=root))
    if snapshot is not None:
        refresh_tags(snapshot=snapshot, store=store)
    reader = Reader(
        config_path=config_path, root=root, store=store, snapshot=snapshot
    )
    if snapshot is None or is_stale(snapshot=snapshot):
        reader.start()
    tags_path = tags_file_path(root_finance_path=root)

    def save_definition(definition: TagDefinition) -> None:
        append_tag_definition(path=tags_path, definition=definition)

    def remove_definition(name: str) -> None:
        remove_tag_definition(path=tags_path, name=name)

    # Named first: the category changer and the receipt editor below
    # refer to them.
    session: TagBacklogSession
    app: Any
    session = TagBacklogSession(
        items=snapshot.items if snapshot is not None else [],
        store=store,
        save=make_saver(store=store, snapshot_of=lambda: reader.snapshot),
        definitions=definitions,
        save_definition=save_definition,
        remove_definition=remove_definition,
        categoriser=CategoryChanger(
            snapshot_of=lambda: reader.snapshot,
            items_of=lambda: session.items,
        ),
    )
    note = ""
    if os.path.isfile(os.path.join(root, TRACEABILITY_FILENAME)):
        note = (
            f"{TRACEABILITY_FILENAME} has account rules: on the dashboard they"
            " can change the default traceability shown here."
        )
    window = ReceiptWindow()

    def edit_receipt(item: BacklogItem) -> str:
        """r: the receipt's own editor (the labeller, filled in as the
        receipt is), in this terminal; then the list is read again."""
        source = item.source if isinstance(item.source, dict) else {}
        photo = source.get("raw")
        if not photo:
            return "The photo this receipt is known by is not found."
        window.close()
        print(
            f"Opening the editor of the receipt of {item.day.isoformat()}"
            f" ({item.title})…",
            flush=True,
        )
        try:
            code = subprocess.run(
                edit_receipt_command(config_path=config_path, photo=photo),
                check=False,
            ).returncode
        except KeyboardInterrupt:
            # Ctrl+C in the editor reaches this process too: it only ends
            # the editor.
            code = 130
        reader.start()
        app.watch(background=reader.poll, notice=READING_AGAIN)
        if code == 130:
            return (
                "The receipt editor was stopped: nothing it had not saved is"
                " kept."
            )
        if code != 0:
            return "The receipt editor stopped with an error."
        return ""

    app = TagBacklogApp(
        session=session,
        note=note,
        edit_receipt=edit_receipt,
        notice=READING if snapshot is None else "",
        background=reader.poll if reader.running else None,
        show_receipt=window.show,
        pump=window.pump,
        close_receipt=window.close,
        view_path=os.path.join(root, VIEW_FILENAME),
        page_path=os.path.join(root, PAGE_FILENAME),
    )
    if before_screen is not None:
        before_screen()
    try:
        app.run()
    finally:
        window.close()
    # The labels this run wrote are known as they are now: the next start
    # need not read the list again for them.  A reader still at work writes
    # the list itself.
    if reader.snapshot is not None and not reader.running:
        reader.snapshot.items = session.items
        try:
            write_snapshot(
                path=snapshot_path(root=root), snapshot=reader.snapshot
            )
        except OSError:
            pass  # the next start reads the list again
    print(session.summary())
    if session.changed_this_run:
        print(
            "Run the pipeline to see the tags in the journal and on the"
            " dashboard: hledger_preprocessor --run-pipeline --config"
            " config.yaml"
        )
    return 0
