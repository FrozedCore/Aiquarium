"""Run artifacts under ``runs/<run_id>/``: meta.json, events.jsonl, llm.jsonl, usage.json (D-019).

JSONL files are UTF-8 with LF line endings regardless of platform, because replay compares
recorded content exactly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiquarium.sim.events import Event


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def make_run_id(seed: int, provider: str, runs_dir: str | Path, now: datetime | None = None) -> str:
    """``YYYYMMDD-HHMMSS-<seed>-<provider>``; appends ``-2``, ``-3``… if that directory exists."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}-{seed}-{provider}"
    candidate = base
    n = 2
    while (Path(runs_dir) / candidate).exists():
        candidate = f"{base}-{n}"
        n += 1
    return candidate


class RunLog:
    """Writer for one run directory."""

    def __init__(self, run_dir: str | Path, meta: dict[str, Any]) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.meta = meta
        with open(self.run_dir / "meta.json", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        self._events = open(self.run_dir / "events.jsonl", "w", encoding="utf-8", newline="\n")
        self._llm = open(self.run_dir / "llm.jsonl", "w", encoding="utf-8", newline="\n")
        self._closed = False

    def event(self, ev: Event) -> None:
        self._events.write(_dumps(ev.to_dict()) + "\n")
        self._events.flush()

    def llm(self, record: dict[str, Any]) -> None:
        self._llm.write(_dumps(record) + "\n")
        self._llm.flush()

    def write_usage(self, report: dict[str, Any]) -> None:
        with open(self.run_dir / "usage.json", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    def close(self) -> None:
        if not self._closed:
            self._events.close()
            self._llm.close()
            self._closed = True

    def __enter__(self) -> RunLog:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@dataclass
class LoadedRun:
    run_dir: Path
    meta: dict[str, Any]
    events: list[dict[str, Any]]
    llm_records: list[dict[str, Any]]
    usage: dict[str, Any] | None


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        return []
    out: list[dict[str, Any]] = []
    with open(p, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_run(run_dir: str | Path) -> LoadedRun:
    d = Path(run_dir)
    meta_path = d / "meta.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"not a run directory (no meta.json): {d}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    usage_path = d / "usage.json"
    usage = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.is_file() else None
    return LoadedRun(
        run_dir=d,
        meta=meta,
        events=read_jsonl(d / "events.jsonl"),
        llm_records=read_jsonl(d / "llm.jsonl"),
        usage=usage,
    )


def resolve_run_dir(arg: str, runs_dir: str | Path = "runs") -> Path:
    """Accept a run directory path or a run id looked up under ``runs_dir``."""
    p = Path(arg)
    if p.is_dir():
        return p
    q = Path(runs_dir) / arg
    if q.is_dir():
        return q
    raise FileNotFoundError(f"run not found: {arg!r} (looked at {p} and {q})")
