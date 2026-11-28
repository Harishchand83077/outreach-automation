"""No React hook may be called after an early `return` in the same component.

`searchWorkspace` was a `useCallback` declared after `if (!me) return ...`. The first render (no
`me` yet) ran fewer hooks than the second, React threw error #310, and the dashboard went blank on
every route. Vite and esbuild do not check hook order and the dashboard suite renders nothing.

Checked on `Dashboard` in `App.jsx`, the component with several early exits: within it, the
last hook call must come before the first `if (...) return`.
"""

from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.jsx"


def test_dashboard_calls_every_hook_before_its_first_early_return() -> None:
    source = APP.read_text(encoding="utf-8")
    start = source.index("function Dashboard(")
    body = source[start:]
    # The first early exit of the signed-in component: a one-line `if (...) return` or a block
    # whose first statement is `return`.
    early = re.search(r"^  if \([^\n]*\) (?:return\b|\{\s*\n\s*return\b)", body, flags=re.M)
    assert early is not None, "Dashboard no longer has an early return; update this guard"

    late = [
        match.group(0)
        for match in re.finditer(r"\buse(?:Callback|Memo|Effect|State|Ref|Match|Route)\(", body)
        if match.start() > early.start()
    ]
    # Hooks inside nested helper components below the main component are their own functions.
    # `App` ends where the next top-level declaration begins.
    end = re.search(r"^(?:function|const|export) ", body[early.start() + 1 :], flags=re.M)
    scope = body[early.start() : early.start() + 1 + end.start()] if end else body[early.start() :]
    late = re.findall(r"\buse(?:Callback|Memo|Effect|State|Ref|Match|Route)\(", scope)

    assert late == [], f"hooks after an early return in Dashboard: {late}"
