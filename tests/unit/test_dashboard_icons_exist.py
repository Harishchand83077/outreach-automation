"""Every `Icons.name` the dashboard uses must exist in `ui.jsx` (ADR-087 follow-up).

`Icons.opportunities` did not exist. `<undefined />` throws at render, the dashboard has no error
boundary above the nav, and the whole app went blank on every route -- not just the new screen.
Neither Vite nor esbuild reports a property that is missing from an object.
"""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def test_every_icon_used_is_defined() -> None:
    ui = (SRC / "ui.jsx").read_text(encoding="utf-8")
    block = ui[ui.index("export const Icons") :]
    defined = set(re.findall(r"^  (\w+): \(", block, flags=re.M))
    assert len(defined) > 10

    used: dict[str, set[str]] = {}
    for path in SRC.glob("*.jsx"):
        for name in re.findall(r"\bIcons\.(\w+)", path.read_text(encoding="utf-8")):
            used.setdefault(name, set()).add(path.name)

    missing = {name: sorted(files) for name, files in used.items() if name not in defined}
    assert missing == {}
