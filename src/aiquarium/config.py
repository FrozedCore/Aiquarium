"""Runtime configuration for Aiquarium.

``config.toml`` holds infrastructure settings only (provider, endpoint, pacing, retries, budget caps).
The game setup lives in ``presets/<name>.toml`` (see ``aiquarium.presets``).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

PROVIDERS = ("mock", "evren")
REASONING_EFFORTS = ("", "low", "medium", "high")
AWARENESS_MODES = ("unaware", "aware")  # D-028: "unaware" keeps prompts fully in-world


class ConfigError(ValueError):
    """Raised when a config file is missing, malformed or carries invalid values."""


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "mock"
    base_url: str = "https://evren-llmapi.ssyz.org.tr/v1"
    model: str = "deepseek-v4.1-flash"
    temperature: float = 0.7
    max_tokens: int = 300
    reasoning_effort: str = "low"
    request_delay_s: float = 5.0
    request_timeout_s: float = 30.0
    max_transport_retries: int = 3
    schema_retries: int = 1
    awareness: str = "unaware"  # "unaware" | "aware" (D-028)


@dataclass(frozen=True)
class BudgetConfig:
    """Per-run safety caps. ``None`` means "auto": generous, scales with the run (D-023)."""

    max_requests: int | None = None
    max_total_tokens: int | None = None


@dataclass(frozen=True)
class ChroniclerConfig:
    """Observer-only daily summary settings (D-029)."""

    enabled: bool = True
    language: str = "tr"  # "tr" (Turkce, default) | "en"
    model: str = ""  # narrative model (M2); empty = use [llm].model


@dataclass(frozen=True)
class Config:
    llm: LLMConfig = field(default_factory=LLMConfig)
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    chronicler: ChroniclerConfig = field(default_factory=ChroniclerConfig)
    preset: str = "default"
    runs_dir: str = "runs"
    path: str | None = None  # file it was loaded from; None = built-in defaults


_TOP_KEYS = {"run", "llm", "budget", "chronicler"}
_RUN_KEYS = {"preset", "runs_dir"}
_CHRONICLER_KEYS = {"enabled", "language", "model"}
_LLM_KEYS = {
    "provider",
    "base_url",
    "model",
    "temperature",
    "max_tokens",
    "reasoning_effort",
    "request_delay_s",
    "request_timeout_s",
    "max_transport_retries",
    "schema_retries",
    "awareness",
}
_BUDGET_KEYS = {"max_requests", "max_total_tokens"}


def _check_keys(table: Any, allowed: set[str], where: str) -> dict[str, Any]:
    if not isinstance(table, dict):
        raise ConfigError(f"{where}: expected a table")
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    return table


def _num(value: Any, where: str, *, integer: bool = False) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where}: expected a number, got {value!r}")
    if integer:
        if not isinstance(value, int):
            raise ConfigError(f"{where}: expected an integer, got {value!r}")
        return value
    return float(value)


def _cap(value: Any, where: str) -> int | None:
    if value == "auto":
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f'{where}: expected "auto" or a positive integer, got {value!r}')
    return value


def validate_config(cfg: Config) -> Config:
    llm = cfg.llm
    if llm.provider not in PROVIDERS:
        raise ConfigError(f"llm.provider: expected one of {PROVIDERS}, got {llm.provider!r}")
    if not (0.0 <= llm.temperature <= 2.0):
        raise ConfigError(f"llm.temperature: must be within 0..2, got {llm.temperature!r}")
    if llm.max_tokens < 1:
        raise ConfigError(f"llm.max_tokens: must be >= 1, got {llm.max_tokens!r}")
    if llm.reasoning_effort not in REASONING_EFFORTS:
        raise ConfigError(f"llm.reasoning_effort: expected one of {REASONING_EFFORTS}, got {llm.reasoning_effort!r}")
    if llm.awareness not in AWARENESS_MODES:
        raise ConfigError(f"llm.awareness: expected one of {AWARENESS_MODES}, got {llm.awareness!r}")
    if llm.request_delay_s < 0:
        raise ConfigError(f"llm.request_delay_s: must be >= 0, got {llm.request_delay_s!r}")
    if llm.request_timeout_s <= 0:
        raise ConfigError(f"llm.request_timeout_s: must be > 0, got {llm.request_timeout_s!r}")
    if llm.max_transport_retries < 0 or llm.schema_retries < 0:
        raise ConfigError("llm retry counts must be >= 0")
    if not llm.base_url.strip():
        raise ConfigError("llm.base_url must not be empty")
    if not llm.model.strip():
        raise ConfigError("llm.model must not be empty")
    if not cfg.preset.strip():
        raise ConfigError("run.preset must not be empty")
    if not cfg.runs_dir.strip():
        raise ConfigError("run.runs_dir must not be empty")
    if not isinstance(cfg.chronicler.enabled, bool):
        raise ConfigError(f"chronicler.enabled: expected true/false, got {cfg.chronicler.enabled!r}")
    if cfg.chronicler.language not in ("tr", "en"):
        raise ConfigError(f'chronicler.language: expected "tr" or "en", got {cfg.chronicler.language!r}')
    if not isinstance(cfg.chronicler.model, str):
        raise ConfigError(f"chronicler.model: expected a string, got {cfg.chronicler.model!r}")
    return cfg


def load_config(path: str | Path | None = None) -> Config:
    """Load ``config.toml``.

    With ``path=None`` the file ``config.toml`` is used if it exists, otherwise built-in defaults.
    An explicit path that does not exist is an error.
    """
    p = Path(path) if path is not None else Path("config.toml")
    if not p.is_file():
        if path is None:
            return Config()
        raise ConfigError(f"config file not found: {p}")

    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{p}: invalid TOML: {exc}") from exc
    _check_keys(data, _TOP_KEYS, str(p))

    run_t = _check_keys(data.get("run", {}), _RUN_KEYS, f"{p} [run]")
    llm_t = _check_keys(data.get("llm", {}), _LLM_KEYS, f"{p} [llm]")
    budget_t = _check_keys(data.get("budget", {}), _BUDGET_KEYS, f"{p} [budget]")
    chronicler_t = _check_keys(data.get("chronicler", {}), _CHRONICLER_KEYS, f"{p} [chronicler]")

    llm_defaults = LLMConfig()
    llm_kwargs: dict[str, Any] = {}
    for key in ("provider", "base_url", "model", "reasoning_effort", "awareness"):
        if key in llm_t:
            value = llm_t[key]
            if not isinstance(value, str):
                raise ConfigError(f"llm.{key}: expected a string, got {value!r}")
            llm_kwargs[key] = value
    for key in ("temperature", "request_delay_s", "request_timeout_s"):
        if key in llm_t:
            llm_kwargs[key] = _num(llm_t[key], f"llm.{key}")
    for key in ("max_tokens", "max_transport_retries", "schema_retries"):
        if key in llm_t:
            llm_kwargs[key] = int(_num(llm_t[key], f"llm.{key}", integer=True))
    llm = replace(llm_defaults, **llm_kwargs)

    budget = BudgetConfig(
        max_requests=_cap(budget_t["max_requests"], "budget.max_requests") if "max_requests" in budget_t else None,
        max_total_tokens=(
            _cap(budget_t["max_total_tokens"], "budget.max_total_tokens") if "max_total_tokens" in budget_t else None
        ),
    )

    chronicler_defaults = ChroniclerConfig()
    chronicler = ChroniclerConfig(
        enabled=chronicler_t.get("enabled", chronicler_defaults.enabled),
        language=chronicler_t.get("language", chronicler_defaults.language),
        model=chronicler_t.get("model", chronicler_defaults.model),
    )

    return validate_config(
        Config(
            llm=llm,
            budget=budget,
            chronicler=chronicler,
            preset=str(run_t.get("preset", "default")),
            runs_dir=str(run_t.get("runs_dir", "runs")),
            path=str(p),
        )
    )


def resolve_budget(budget: BudgetConfig, population: int, turns_per_day: int, days: int) -> tuple[int, int]:
    """Resolve the per-run caps (D-023).

    ``calls = population * days * (turns_per_day + 1)`` (one action call per villager per turn
    plus a memory-summary allowance per villager per day).
    ``auto`` -> ``max_requests = 3 * calls + 50``, ``max_total_tokens = 6000 * calls``.
    """
    calls = population * days * (turns_per_day + 1)
    max_requests = budget.max_requests if budget.max_requests is not None else 3 * calls + 50
    max_tokens = budget.max_total_tokens if budget.max_total_tokens is not None else 6000 * calls
    return max_requests, max_tokens
