"""Terminal village log (M1 UI). Consumes events; nothing in the core imports this module.

All text is plain ASCII so it prints correctly on any Windows console code page.
"""

from __future__ import annotations

import sys
from typing import Any

from aiquarium.sim.events import Event


def _store_text(store: dict[str, int]) -> str:
    return ", ".join(f"{name} {amount}" for name, amount in store.items())


_NIGHT_HEALTH_WORDS = {
    "starvation": "is starving",
    "hunger": "is weakened by hunger",
    "cold": "is suffering from the cold",
    "rested": "recovers",
}


_TURKISH_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇâîû", "iIsSgGuUoOcCaiu")


def print_safe(stream: Any, text: str = "") -> None:
    """Print text that may contain Turkish characters.

    Falls back to an ASCII transliteration when the stream cannot encode the text (e.g. a cp1252
    console) and on non-UTF-8 pipes/redirects (e.g. Git Bash on a cp1254 Windows box, where the
    reader expects UTF-8). A real console keeps its own encoding and shows Turkish properly.
    """
    encoding = getattr(stream, "encoding", None) or "utf-8"
    fold = False
    try:
        text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        fold = True
    if not fold:
        is_tty = bool(getattr(stream, "isatty", lambda: False)())
        normalized = encoding.lower().replace("_", "-")
        if not is_tty and normalized not in ("utf-8", "utf8"):
            fold = True
    if fold:
        text = text.translate(_TURKISH_FOLD)
    print(text, file=stream)


class TerminalUI:
    def __init__(self, out: Any = None, quiet: bool = False) -> None:
        self.out = out if out is not None else sys.stdout
        self.quiet = quiet
        self._names: dict[str, str] = {}
        self._prof: dict[str, str] = {}

    # ------------------------------------------------------------------ helpers

    def _p(self, line: str = "") -> None:
        print(line, file=self.out)

    def day_summary(self, text: str) -> None:
        """Called by the engine after each day (D-029): show the chronicle summary.

        Printed in quiet mode too: the summary is the compact day view. Falls back to ASCII
        when the console encoding cannot show Turkish characters.
        """
        self._p("")
        print_safe(self.out, text.rstrip("\n"))

    def _who(self, villager_id: str) -> str:
        name = self._names.get(villager_id, villager_id)
        prof = self._prof.get(villager_id)
        return f"{name} ({prof})" if prof else name

    def _acted_line(self, p: dict[str, Any]) -> str:
        out = p["outcome"]
        kind = out["kind"]
        who = self._who(p["villager"])
        action = p["action"]
        if not out.get("ok", True):
            return f"{who} tries {action} but fails: {out.get('reason', 'cannot')}"
        if kind == "produce":
            if out.get("amount", 0) == 0:
                return f"{who} {action} -> nothing produced"
            tool = " (tool used)" if out.get("tool_used") else ""
            return f"{who} {action} -> +{out['amount']} {out['resource']}{tool}"
        if kind == "craft_tool":
            return f"{who} {action} -> crafted a tool (uses: {out['tool_durability']}); tools in stock: {out['tools']}"
        if kind == "heal":
            return f"{who} {action} -> heals {out['target_name']} (+{out['healed']} health -> {out['health']})"
        if kind == "rest":
            if out.get("healed"):
                return f"{who} rests (+{out['healed']} health -> {out['health']})"
            return f"{who} rests"
        if kind == "talk":
            return ""  # the speech event prints the line
        if kind == "idle":
            return f"{who} idles"
        return f"{who} {action}"

    # ------------------------------------------------------------------ event handling

    def handle(self, event: Event) -> None:
        t = event.type
        p = event.payload

        if t == "world_created":
            for v in p["villagers"]:
                self._names[v["id"]] = v["name"]
                self._prof[v["id"]] = v["professions"][0] if v["professions"] else ""
            if not self.quiet:
                self._p("Villagers: " + ", ".join(f"{v['name']} ({', '.join(v['professions'])})" for v in p["villagers"]))
                self._p(f"Store: {_store_text(p['store'])} | tools: {len(p['tools'])}")

        elif t == "day_started":
            if not self.quiet:
                self._p("")
                self._p(f"--- Day {p['day']} ---")

        elif t == "turn_started":
            if not self.quiet:
                self._p(f"[{p['name']}]")

        elif t == "villager_acted":
            if not self.quiet:
                line = self._acted_line(p)
                if line:
                    self._p("  " + line)

        elif t == "speech":
            if not self.quiet:
                if p.get("public"):
                    self._p(f'  {p["from_name"]}: "{p["text"]}"')
                else:
                    self._p(f'  {p["from_name"]} -> {p["to_name"]}: "{p["text"]}"')

        elif t == "action_invalid":
            if not self.quiet:
                self._p(f"  ! {p['name']}: invalid reply ({p['error']}); asking again")

        elif t == "safe_default":
            if not self.quiet:
                self._p(f"  ! {p['name']} hesitates and rests (safe default)")

        elif t == "tool_broken":
            if not self.quiet:
                self._p(f"  ! {self._who(event.actor or '')}'s tool breaks. Tools left: {p['tools_left']}")

        elif t == "injured":
            if not self.quiet:
                self._p(f"  ! {p['name']} is hurt (-{p['damage']} health -> {p['health']})")

        elif t == "health_changed":
            # Day-time health changes are already part of the action line; print night ones only.
            if event.turn == -1 and not self.quiet:
                word = _NIGHT_HEALTH_WORDS.get(p.get("reason"), "is unwell")
                self._p(f"  {p['name']} {word} ({p['delta']:+d} health -> {p['health']})")

        elif t == "night_resolved":
            if not self.quiet:
                self._p("")
                self._p(f"--- Night {p['day']} ---")
                fed_n, unfed_n = len(p["fed"]), len(p["unfed"])
                tail = "everyone is fed." if unfed_n == 0 else f"{fed_n} fed, {unfed_n} unfed."
                self._p(f"  The village eats {p['food_used']}/{p['need']} food; {tail}")
                if unfed_n:
                    self._p("  Unfed: " + ", ".join(self._names.get(v, v) for v in p["unfed"]))

        elif t == "villager_died":
            self._p(f"  {p['name']} has died of {p['cause']}.")

        elif t == "villager_left":
            self._p(f"  {p['name']} has left the village ({p['reason']}).")

        elif t == "day_ended":
            self._p(
                f"  End of day {p['day']}: {len(p['alive'])} alive | {_store_text(p['store'])} | tools {p['tools']}"
            )

        # Other event types (run_started, store_changed, tool_crafted, run_ended...) carry no
        # terminal line of their own; the CLI prints the header, result and usage report.


def format_usage_report(report: dict[str, Any]) -> str:
    """Human-readable usage report block (printed at the end of every run)."""
    b = report["budget"]
    est = " (estimated token counts)" if report.get("estimated") else ""
    lines = ["", "--- Usage report ---"]
    lines.append(f"provider: {report['provider']} | model: {report['model']}")
    lines.append(
        f"requests: {report['requests']} | schema retries: {report['retries_schema']} | "
        f"transport retries: {report['retries_transport']} | safe defaults: {report['safe_defaults']}"
    )
    lines.append(
        f"tokens: prompt {report['prompt_tokens']} + completion {report['completion_tokens']} = "
        f"{report['total_tokens']}{est}"
    )
    for purpose, bucket in report.get("by_purpose", {}).items():
        lines.append(
            f"  {purpose}: {bucket['requests']} requests, {bucket['prompt_tokens']}+{bucket['completion_tokens']} tokens"
        )
    lines.append(
        f"budget caps: requests {b['max_requests']}, tokens {b['max_total_tokens']} | "
        f"exhausted: {'YES' if b['exhausted'] else 'no'}"
    )
    return "\n".join(lines)
