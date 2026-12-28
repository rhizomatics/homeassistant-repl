"""Build the event and domain catalogues together, from one scan of each source
tree, so both describe the same Home Assistant release and dev commit.

    python -I dev/catalogues.py SOURCE --version 2026.11.0 [--dev DEV --dev-ref SHA]

SOURCE is the `homeassistant` package directory, from a source checkout or a
release tarball. Writes dev/events/events.json and dev/domains/domains.json.
Standard library only, so the weekly job needs nothing installed. See
dev/events/scan.py and dev/domains/scan.py for how each is made.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
# Run with -I, Python doesn't look for modules beside the script
sys.path.insert(0, str(HERE.parent))

from dev.domains import scan as domains
from dev.events import scan as events


def _overrides(folder: Path) -> dict[str, Any]:
    path = folder / "overrides.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _unchanged(path: Path, result: dict[str, Any], same: Any) -> bool:
    return path.exists() and same(json.loads(path.read_text(encoding="utf-8")), result)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path, help="the homeassistant package directory")
    parser.add_argument("--version", required=True, help="the Home Assistant release, e.g. 2026.11.0")
    parser.add_argument("--dev", type=Path, help="the homeassistant package directory at the dev branch")
    parser.add_argument("--dev-ref", help="the dev branch's commit, for its links")
    parser.add_argument("--out", type=Path, default=HERE, help="where events/ and domains/ are")
    parser.add_argument(
        "--keep-if-same",
        action="store_true",
        help="leave a catalogue as it is if only the release, dev commit or line numbers changed",
    )
    args = parser.parse_args(argv)

    release = events.Scan(args.source)
    dev = events.Scan(args.dev) if args.dev else None
    found_events = events.catalogue(release, args.version, _overrides(args.out / "events"), dev, args.dev_ref)
    found_domains = domains.catalogue(
        release, args.version, _overrides(args.out / "domains"), found_events["events"], dev, args.dev_ref
    )

    said = []
    for name, result, module, text, counts in (
        ("events", found_events, events, events.dumps(found_events), found_events["counts"]),
        (
            "domains",
            found_domains,
            domains,
            domains.dumps(found_domains),
            {k: v for k, v in found_domains["counts"].items() if k != "types"},
        ),
    ):
        path = args.out / name / f"{name}.json"
        if args.keep_if_same and _unchanged(path, result, module.same):
            said.append(f"{name} unchanged")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        counts = {**counts, **result.get("dev_counts", {})}
        said.append(f"{name} ({', '.join(f'{n} {k}' for k, n in counts.items())})")
    print("; ".join(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
