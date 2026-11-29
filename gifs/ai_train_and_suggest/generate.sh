#!/usr/bin/env bash
# Thin wrapper: this demo is recorded by gifs/scripts/record_session.sh from
# scenarios/sessions/train_and_suggest.yaml — the invented books, the commands
# typed in the real shell, the captions and the DAG markers all live there.
# Extra arguments (e.g. a config path passed by build_userstories.sh) are
# ignored: the session builds its own books.
#
# The run that is recorded becomes the golden run record, so the diagram
# texts and the tests follow the recording (the manifest's `expect:` still
# has to hold, or nothing is written).  UPDATE_GOLDEN=0 only compares.
export UPDATE_GOLDEN="${UPDATE_GOLDEN:-1}"
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../scripts/record_session.sh" train_and_suggest
