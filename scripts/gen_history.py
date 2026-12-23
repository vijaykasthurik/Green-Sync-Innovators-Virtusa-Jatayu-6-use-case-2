"""Generate the committed decision history and its manifest.

python -m scripts.gen_history           write data/history/
python -m scripts.gen_history --check   regenerate in memory and compare; writes nothing
"""

from __future__ import annotations

import argparse

from src.mockbank import history as h


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    rows = list(h.generate_rows())
    raw = h.serialise(rows)
    packed = h.compress(raw)
    manifest = h.render_manifest(h.summarise(rows, raw))

    if args.check:
        same = (
            h.HISTORY_PATH.read_bytes() == packed
            and h.MANIFEST_PATH.read_text(encoding="utf-8") == manifest
        )
        print("identical" if same else "DIFFERENT from the committed history")
        return 0 if same else 1

    h.HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    h.HISTORY_PATH.write_bytes(packed)
    h.MANIFEST_PATH.write_text(manifest, encoding="utf-8", newline="\n")
    print(f"{len(rows):,} rows, {len(packed):,} bytes -> {h.HISTORY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
