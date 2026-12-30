"""The chronicler: an observer-only daily summary (D-029).

It watches the event stream and writes a short daily summary so nobody has to read the full log.
Nothing here feeds back into the village: the engine hands it events and gets text back; it
never emits events, never touches world state, and is never imported by ``world/`` or ``agents/``.

M1: the facts part, built by code from the event log (no LLM), in Turkish (default) or English.
M2 adds the LLM narrative; M3 adds lie detection, relationship analysis and fills the
theft / gift / trade facts once those events exist.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

LANGUAGES = ("tr", "en")
DEFAULT_LANGUAGE = "tr"


@dataclass
class DayFacts:
    day: int
    first_seq: int
    last_seq: int
    store_start: dict[str, int] = field(default_factory=dict)
    store_end: dict[str, int] = field(default_factory=dict)
    tools_start: int = 0
    tools_end: int = 0
    produced: list[dict[str, Any]] = field(default_factory=list)  # {villager, name, resource, amount, seqs}
    consumed: list[dict[str, Any]] = field(default_factory=list)  # {villager, name, resource, amount, action, seqs}
    crafted: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager, name}
    broken: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager}
    night: dict[str, Any] | None = None  # {seq, need, food_used, resource, fed, unfed, firewood, spoilage}
    starvation: list[dict[str, Any]] = field(default_factory=list)  # {seq, name, delta, health, reason}
    cold: list[dict[str, Any]] = field(default_factory=list)  # {seq, name, delta, health}
    recoveries: list[dict[str, Any]] = field(default_factory=list)  # {seq, name, delta, health}
    injuries: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager, name, damage, health}
    deaths: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager, name, cause}
    departures: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager, name, reason}
    failed: list[dict[str, Any]] = field(default_factory=list)  # {seq, villager, name, action, reason}
    thefts: list[dict[str, Any]] = field(default_factory=list)  # reserved: M3 events
    gifts: list[dict[str, Any]] = field(default_factory=list)  # reserved: M3 events
    trades: list[dict[str, Any]] = field(default_factory=list)  # reserved: M3 events
    speech: list[dict[str, Any]] = field(default_factory=list)  # {seq, from, from_name, to, to_name, text, public}
    alive_end: list[str] = field(default_factory=list)  # names
    dead_end: list[str] = field(default_factory=list)  # names
    left_end: list[str] = field(default_factory=list)  # names
    health_end: dict[str, int] = field(default_factory=dict)  # name -> health
    hunger_end: dict[str, int] = field(default_factory=dict)  # name -> hunger
    total_villagers: int = 0


def compute_day_facts(events: list[dict[str, Any]]) -> list[DayFacts]:
    """Build the facts of every day from a full event log (event dicts in seq order).

    Pure function, no LLM: every number comes straight from the events, and every line keeps
    the seq numbers of the events it came from.
    """
    names: dict[str, str] = {}
    health: dict[str, int] = {}
    hunger: dict[str, int] = {}
    store: dict[str, int] = {}
    tools = 0

    for e in events:
        if e.get("type") == "world_created":
            for v in e["payload"]["villagers"]:
                names[v["id"]] = v["name"]
                health[v["id"]] = 100
                hunger[v["id"]] = 0
            store = dict(e["payload"]["store"])
            tools = len(e["payload"]["tools"])

    by_day: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        if e.get("day", 0) >= 1:
            by_day[e["day"]].append(e)

    out: list[DayFacts] = []
    dead: list[str] = []
    left: list[str] = []
    for day in sorted(by_day):
        evs = by_day[day]
        facts = DayFacts(day=day, first_seq=evs[0]["seq"], last_seq=evs[-1]["seq"], store_start=dict(store), tools_start=tools)
        produced: dict[tuple[Any, ...], dict[str, Any]] = {}
        consumed: dict[tuple[Any, ...], dict[str, Any]] = {}

        for e in evs:
            t = e["type"]
            p = e["payload"]
            seq = e["seq"]
            actor = e.get("actor")

            if t == "villager_acted":
                outcome = p.get("outcome") or {}
                if outcome.get("ok") is False:
                    facts.failed.append(
                        {"seq": seq, "villager": actor, "name": p.get("name"), "action": p.get("action"), "reason": outcome.get("reason", "")}
                    )
                if outcome.get("ok") and outcome.get("kind") == "heal":
                    health[outcome["target"]] = outcome["health"]
                elif outcome.get("ok") and outcome.get("kind") == "rest":
                    health[actor] = outcome["health"]
            elif t == "store_changed":
                resource = p["resource"]
                delta = p["delta"]
                store[resource] = p["after"]
                if delta > 0:
                    item = produced.setdefault(
                        (actor, resource),
                        {"villager": actor, "name": names.get(actor, actor), "resource": resource, "amount": 0, "seqs": []},
                    )
                    item["amount"] += delta
                    item["seqs"].append(seq)
                elif delta < 0:
                    reason = p.get("reason", "")
                    item = consumed.setdefault(
                        (actor, resource, reason),
                        {"villager": actor, "name": names.get(actor, actor), "resource": resource, "amount": 0, "action": reason, "seqs": []},
                    )
                    item["amount"] += -delta
                    item["seqs"].append(seq)
            elif t == "tool_crafted":
                facts.crafted.append({"seq": seq, "villager": actor, "name": names.get(actor, actor)})
            elif t == "tool_broken":
                facts.broken.append({"seq": seq, "villager": actor})
            elif t == "injured":
                health[p["villager"]] = p["health"]
                facts.injuries.append(
                    {"seq": seq, "villager": p["villager"], "name": p.get("name", names.get(p["villager"], "")), "damage": p["damage"], "health": p["health"]}
                )
            elif t == "health_changed":
                health[p["villager"]] = p["health"]
                if p.get("reason") in ("starvation", "hunger"):
                    facts.starvation.append(
                        {"seq": seq, "name": p.get("name"), "delta": p["delta"], "health": p["health"], "reason": p["reason"]}
                    )
                elif p.get("reason") == "cold":
                    facts.cold.append({"seq": seq, "name": p.get("name"), "delta": p["delta"], "health": p["health"]})
                elif p.get("reason") == "rested":
                    facts.recoveries.append({"seq": seq, "name": p.get("name"), "delta": p["delta"], "health": p["health"]})
            elif t == "night_resolved":
                resource = p.get("resource")
                if resource in store:
                    store[resource] = max(0, store[resource] - p.get("food_used", 0))
                for vid, value in (p.get("hunger") or {}).items():
                    hunger[vid] = int(value)
                facts.night = {
                    "seq": seq,
                    "need": p.get("need", 0),
                    "food_used": p.get("food_used", 0),
                    "resource": resource or "food",
                    "fed": [names.get(v, v) for v in p.get("fed", [])],
                    "unfed": [names.get(v, v) for v in p.get("unfed", [])],
                    "firewood": p.get("firewood") or {},
                    "spoilage": p.get("spoilage") or {},
                }
            elif t == "speech":
                facts.speech.append(
                    {
                        "seq": seq,
                        "from": p.get("from"),
                        "from_name": p.get("from_name"),
                        "to": p.get("to"),
                        "to_name": p.get("to_name"),
                        "text": p.get("text"),
                        "public": bool(p.get("public")),
                    }
                )
            elif t == "villager_died":
                if p["villager"] not in dead:
                    dead.append(p["villager"])
                facts.deaths.append({"seq": seq, "villager": p["villager"], "name": p.get("name"), "cause": p.get("cause", "")})
            elif t == "villager_left":
                if p["villager"] not in left:
                    left.append(p["villager"])
                facts.departures.append({"seq": seq, "villager": p["villager"], "name": p.get("name"), "reason": p.get("reason", "")})
            elif t == "day_ended":
                store = dict(p["store"])
                tools = p["tools"]

        facts.produced = list(produced.values())
        facts.consumed = list(consumed.values())
        facts.store_end = dict(store)
        facts.tools_end = tools
        facts.dead_end = [names.get(v, v) for v in dead]
        facts.left_end = [names.get(v, v) for v in left]
        alive = [v for v in names if v not in dead and v not in left]
        facts.alive_end = [names[v] for v in alive]
        facts.health_end = {names[v]: health.get(v, 100) for v in alive}
        facts.hunger_end = {names[v]: hunger.get(v, 0) for v in alive}
        facts.total_villagers = len(names)
        out.append(facts)
    return out


# --------------------------------------------------------------------------- rendering

_LABELS: dict[str, dict[str, Any]] = {
    "en": {
        "title": "Day {day} chronicle",
        "facts": "## Facts",
        "store": "Store",
        "tools": "Tools",
        "tools_detail": "{crafted} crafted, {broken} broken",
        "production": "Production",
        "spending": "Spending",
        "night": "Night",
        "night_text": "the village ate {used}/{need} {resource}",
        "everyone_fed": "; everyone was fed",
        "unfed": "; {fed} fed, {unfed} unfed: {names}",
        "night_health": "Night health",
        "firewood": "Firewood",
        "firewood_burned": "the village burned {used}/{need} {resource}",
        "firewood_short": "; the village could not keep warm",
        "spoilage": "Spoilage",
        "spoiled_item": "{amount} {resource}",
        "injuries": "Injuries",
        "deaths": "Deaths",
        "departures": "Departures",
        "failed": "Failed actions",
        "thefts": "Thefts",
        "gifts": "Gifts",
        "trades": "Trades",
        "state": "State",
        "none": "none",
        "spent": "{name} spent {amount} {resource} ({action})",
        "hurt": "{name} was hurt (-{damage} health -> {health})",
        "starving": "{name} is starving ({delta:+d} health -> {health})",
        "weakened": "{name} is weakened by hunger ({delta:+d} health -> {health})",
        "cold": "{name} suffered the cold ({delta:+d} health -> {health})",
        "recovered": "{name} recovers ({delta:+d} health -> {health})",
        "died": "{name} died of {cause}",
        "left": "{name} left the village ({reason})",
        "failed_action": "{name} failed {action}: {reason}",
        "alive": "{alive}/{total} alive",
        "state_item": "{name} {health}/{hunger}",
        "state_legend": "(health/hunger)",
        "events_range": "_events #{first}-#{last}_",
        "narrative": "## Narrative",
        "narrative_placeholder": "_The narrative section arrives with M2._",
        "resources": {"food": "food", "wood": "wood", "herbs": "herbs"},
        "causes": {"starvation": "starvation", "injury": "injury"},
        "reasons": {"hunger": "hunger"},
    },
    "tr": {
        "title": "{day}. gün günlüğü",
        "facts": "## Olgular",
        "store": "Ambar",
        "tools": "Aletler",
        "tools_detail": "{crafted} üretildi, {broken} kırıldı",
        "production": "Üretim",
        "spending": "Harcama",
        "night": "Gece",
        "night_text": "köy {used}/{need} {resource} yedi",
        "everyone_fed": "; herkes doydu",
        "unfed": "; {fed} doydu, {unfed} aç kaldı: {names}",
        "night_health": "Gece sağlık",
        "firewood": "Yakacak",
        "firewood_burned": "köy {used}/{need} {resource} yaktı",
        "firewood_short": "; köy ısınamadı",
        "spoilage": "Bozulma",
        "spoiled_item": "{amount} {resource}",
        "injuries": "Yaralanmalar",
        "deaths": "Ölümler",
        "departures": "Ayrılmalar",
        "failed": "Başarısız eylemler",
        "thefts": "Hırsızlıklar",
        "gifts": "Hediyeler",
        "trades": "Takaslar",
        "state": "Durum",
        "none": "yok",
        "spent": "{name} {amount} {resource} harcadı ({action})",
        "hurt": "{name} yaralandı (-{damage} sağlık -> {health})",
        "starving": "{name} açlıktan zayıfladı ({delta:+d} sağlık -> {health})",
        "weakened": "{name} açlıktan güçten düştü ({delta:+d} sağlık -> {health})",
        "cold": "{name} üşüdü ({delta:+d} sağlık -> {health})",
        "recovered": "{name} toparlandı ({delta:+d} sağlık -> {health})",
        "died": "{name} {cause} nedeniyle öldü",
        "left": "{name} köyden ayrıldı ({reason})",
        "failed_action": "{name} {action} yapamadı: {reason}",
        "alive": "{alive}/{total} yaşıyor",
        "state_item": "{name} {health}/{hunger}",
        "state_legend": "(sağlık/açlık)",
        "events_range": "_olaylar #{first}-#{last}_",
        "narrative": "## Anlatı",
        "narrative_placeholder": "_Anlatı bölümü M2 ile gelecek._",
        "resources": {"food": "yiyecek", "wood": "odun", "herbs": "ot"},
        "causes": {"starvation": "açlık", "injury": "yaralanma"},
        "reasons": {"hunger": "açlık"},
    },
}


def labels(language: str) -> dict[str, Any]:
    if language not in _LABELS:
        raise ValueError(f"unsupported summary language: {language!r} (expected one of {LANGUAGES})")
    return _LABELS[language]


def _refs(seqs: list[int]) -> str:
    return "[" + ", ".join(f"#{s}" for s in seqs) + "]"


def render_facts(facts: DayFacts, language: str = DEFAULT_LANGUAGE) -> str:
    """The code-built facts section as markdown (no LLM involved)."""
    L = labels(language)
    res = lambda r: L["resources"].get(r, r)  # noqa: E731
    cause = lambda c: L["causes"].get(c, c)  # noqa: E731
    reason = lambda r: L["reasons"].get(r, r)  # noqa: E731
    none = L["none"]

    lines: list[str] = [L["facts"], ""]

    store_parts = []
    for name, end in facts.store_end.items():
        start = facts.store_start.get(name, end)
        store_parts.append(f"{res(name)} {start} -> {end} ({end - start:+d})")
    lines.append(f"- {L['store']}: " + ", ".join(store_parts))
    lines.append(
        f"- {L['tools']}: {facts.tools_start} -> {facts.tools_end} "
        f"({L['tools_detail'].format(crafted=len(facts.crafted), broken=len(facts.broken))})"
    )

    if facts.produced:
        items = [f"{p['name']} +{p['amount']} {res(p['resource'])} {_refs(p['seqs'])}" for p in facts.produced]
        lines.append(f"- {L['production']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['production']}: {none}")

    if facts.consumed:
        items = [
            L["spent"].format(name=c["name"], amount=c["amount"], resource=res(c["resource"]), action=c["action"]) + f" {_refs(c['seqs'])}"
            for c in facts.consumed
        ]
        lines.append(f"- {L['spending']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['spending']}: {none}")

    night_health_items = [L["cold"].format(**c) + f" {_refs([c['seq']])}" for c in facts.cold]
    night_health_items += [
        L["starving" if s.get("reason", "starvation") == "starvation" else "weakened"].format(**s) + f" {_refs([s['seq']])}"
        for s in facts.starvation
    ]
    night_health_items += [L["recovered"].format(**r) + f" {_refs([r['seq']])}" for r in facts.recoveries]

    if facts.night is None:
        lines.append(f"- {L['night']}: {none}")
    else:
        n = facts.night
        head = L["night_text"].format(used=n["food_used"], need=n["need"], resource=res(n["resource"]))
        tail = L["everyone_fed"] if not n["unfed"] else L["unfed"].format(fed=len(n["fed"]), unfed=len(n["unfed"]), names=", ".join(n["unfed"]))
        lines.append(f"- {L['night']}: {head}{tail} {_refs([n['seq']])}")
        firewood = n.get("firewood") or {}
        if firewood.get("need", 0) > 0:
            fw_head = L["firewood_burned"].format(used=firewood.get("used", 0), need=firewood["need"], resource=res(firewood.get("resource", "wood")))
            fw_tail = L["firewood_short"] if firewood.get("shortfall") else ""
            lines.append(f"- {L['firewood']}: {fw_head}{fw_tail} {_refs([n['seq']])}")
        spoilage = n.get("spoilage") or {}
        if spoilage:
            items = [L["spoiled_item"].format(amount=amount, resource=res(r)) for r, amount in spoilage.items()]
            lines.append(f"- {L['spoilage']}: " + "; ".join(items) + f" {_refs([n['seq']])}")
        if night_health_items:
            lines.append(f"- {L['night_health']}: " + "; ".join(night_health_items))
        else:
            lines.append(f"- {L['night_health']}: {none}")

    if facts.injuries:
        items = [L["hurt"].format(name=i["name"], damage=i["damage"], health=i["health"]) + f" {_refs([i['seq']])}" for i in facts.injuries]
        lines.append(f"- {L['injuries']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['injuries']}: {none}")

    if facts.deaths:
        items = [L["died"].format(name=d["name"], cause=cause(d["cause"])) + f" {_refs([d['seq']])}" for d in facts.deaths]
        lines.append(f"- {L['deaths']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['deaths']}: {none}")

    if facts.departures:
        items = [L["left"].format(name=d["name"], reason=reason(d["reason"])) + f" {_refs([d['seq']])}" for d in facts.departures]
        lines.append(f"- {L['departures']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['departures']}: {none}")

    if facts.failed:
        items = [L["failed_action"].format(name=f["name"], action=f["action"], reason=f["reason"]) + f" {_refs([f['seq']])}" for f in facts.failed]
        lines.append(f"- {L['failed']}: " + "; ".join(items))
    else:
        lines.append(f"- {L['failed']}: {none}")

    # Theft / gift / trade facts appear only once those events exist (M3).
    for attr, label_key in (("thefts", "thefts"), ("gifts", "gifts"), ("trades", "trades")):
        items = getattr(facts, attr)
        if items:
            lines.append(f"- {L[label_key]}: " + "; ".join(str(item) for item in items))

    alive_text = L["alive"].format(alive=len(facts.alive_end), total=facts.total_villagers)
    state_items = [
        L["state_item"].format(name=name, health=facts.health_end.get(name, 100), hunger=facts.hunger_end.get(name, 0))
        for name in facts.alive_end
    ]
    if state_items:
        lines.append(f"- {L['state']}: {alive_text}; " + ", ".join(state_items) + f" {L['state_legend']}")
    else:
        lines.append(f"- {L['state']}: {alive_text}")

    lines.append("")
    lines.append(L["events_range"].format(first=facts.first_seq, last=facts.last_seq))
    return "\n".join(lines)


def render_day_summary(facts: DayFacts, language: str = DEFAULT_LANGUAGE) -> str:
    """The complete day summary file: title, facts, and the narrative section (placeholder in M1)."""
    L = labels(language)
    parts = [
        f"# {L['title'].format(day=facts.day)}",
        "",
        render_facts(facts, language),
        "",
        L["narrative"],
        "",
        L["narrative_placeholder"],
        "",
    ]
    return "\n".join(parts)


class Chronicler:
    """Observer-only daily summarizer (D-029).

    Feed every event with ``observe``; call ``end_day(day)`` after a day ends to get that day's
    markdown summary. It never emits events and never changes world state.
    """

    def __init__(self, language: str = DEFAULT_LANGUAGE) -> None:
        labels(language)  # fail early on an unsupported language
        self.language = language
        self._events: list[dict[str, Any]] = []

    def observe(self, event: dict[str, Any]) -> None:
        self._events.append(event)

    def end_day(self, day: int) -> str | None:
        for facts in compute_day_facts(self._events):
            if facts.day == day:
                return render_day_summary(facts, self.language)
        return None

    def summaries(self) -> list[tuple[int, str]]:
        """All days observed so far, as ``(day, markdown)`` pairs."""
        return [(facts.day, render_day_summary(facts, self.language)) for facts in compute_day_facts(self._events)]
