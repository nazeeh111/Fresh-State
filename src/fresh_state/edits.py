"""Single-use authorization for delivered edit requests."""
from __future__ import annotations

import secrets

from .engine import Engine
from .files import Conflict, Unsafe
from .storage import Store


def submit(workspace, *, tokens, changes):
    """Claim a batch under the same project lock used to validate and write.

    Only the session's receipt identity changes. Binding versions and object
    identities remain valid. A lost response therefore requires a new receipt,
    even if a different writer has subsequently restored the original bytes.
    """
    if not isinstance(tokens, dict) or not tokens or not isinstance(changes, dict) or not changes:
        raise Unsafe("a nonempty token map and at least one change are required")
    for path, change in changes.items():
        if not isinstance(change, dict) or set(change) != {"before", "text"}:
            raise Unsafe("supply before and text for every change")
        if not isinstance(change["text"], str):
            raise Unsafe("replacement text must be a string")
    with Store(workspace.files).locked() as db:
        state = db.load(workspace.session)
        if state is None:
            raise Conflict("no saved session")
        checked = Engine(workspace.files, state)
        checked.guard(tokens)
        # Commit the claim *before* any source edit. This also covers process
        # loss after the rename and before the caller sees an acknowledgement.
        db.save(workspace.session, dict(state, id=secrets.token_hex(16)))
        # The private engine still holds the claimed identity. It rechecks
        # content, membership, target hashes and revisions under this same lock.
        return checked.edit(tokens, changes)
