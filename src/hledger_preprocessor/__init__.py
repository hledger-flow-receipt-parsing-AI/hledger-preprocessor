"""hledger-preprocessor: CLI pipeline orchestrator."""

__version__ = "0.1.0"

import os as _os
import sys as _sys

from hledger_preprocessor.categorisation.tag_backlog_start import (
    config_path_of as _tag_backlog_only,
)

# The console command asking for the tag backlog and nothing else starts
# that screen without the rest of the program, which takes seconds to
# import (tag_backlog_start).  Everything else gets the whole program, as
# before: importing this package still loads it.
if (
    _os.path.basename(_sys.argv[0]) == "hledger_preprocessor"
    and _tag_backlog_only(_sys.argv[1:]) is not None
):
    from hledger_preprocessor.categorisation.tag_backlog_start import main
else:
    from hledger_preprocessor.__main__ import main

_ = main  # Prevents linter warnings without executing `main`.
