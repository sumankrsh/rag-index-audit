"""The optional rag-audit.yaml configuration."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .meta import parse_date
from .model import RULES, Severity

CONFIG_NAME = "rag-audit.yaml"


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    as_of: dt.date | None = None
    required_metadata: list[str] = field(default_factory=lambda: ["owner", "source"])
    owners: list[str] = field(default_factory=list)
    max_age_days: int = 730
    chunk_words: int = 180
    near_duplicate_threshold: float = 0.8
    min_duplicate_words: int = 12
    unused_days: int = 90
    pii_allow: list[str] = field(default_factory=list)
    ignore: list[str] = field(default_factory=list)
    disable: list[str] = field(default_factory=list)
    severity: dict[str, Severity] = field(default_factory=dict)
    path: Path | None = None

    def allowed(self, text: str) -> bool:
        return any(re.search(p, text, re.IGNORECASE) for p in self.pii_allow)


_KNOWN = {
    "as_of",
    "required_metadata",
    "owners",
    "max_age_days",
    "chunk_words",
    "near_duplicate_threshold",
    "min_duplicate_words",
    "unused_days",
    "pii_allow",
    "ignore",
    "disable",
    "severity",
    "version",
}


def load_config(path: Path | None) -> Config:
    if path is None:
        return Config()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"could not read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: expected a mapping at the top level")
    unknown = sorted(set(raw) - _KNOWN)
    if unknown:
        raise ConfigError(f"{path}: unknown setting(s): {', '.join(unknown)}")

    cfg = Config(path=path)
    if "as_of" in raw:
        cfg.as_of = parse_date(raw["as_of"])
        if cfg.as_of is None:
            raise ConfigError(f"{path}: as_of must be a date like 2026-12-01")
    for key in ("required_metadata", "owners", "pii_allow", "ignore", "disable"):
        if key in raw:
            value = raw[key] or []
            if not isinstance(value, list):
                raise ConfigError(f"{path}: {key} must be a list")
            setattr(cfg, key, [str(v) for v in value])
    for key in ("max_age_days", "chunk_words", "min_duplicate_words", "unused_days"):
        if key in raw:
            value = raw[key]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ConfigError(f"{path}: {key} must be a positive whole number")
            setattr(cfg, key, value)
    if "near_duplicate_threshold" in raw:
        value = raw["near_duplicate_threshold"]
        if not isinstance(value, int | float) or not 0.3 <= float(value) <= 1.0:
            raise ConfigError(f"{path}: near_duplicate_threshold must be between 0.3 and 1.0")
        cfg.near_duplicate_threshold = float(value)
    for pattern in cfg.pii_allow:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ConfigError(f"{path}: bad pii_allow pattern {pattern!r}: {exc}") from exc
    for rule_id in cfg.disable:
        if rule_id not in RULES:
            raise ConfigError(f"{path}: unknown rule in disable: {rule_id}")
    for rule_id, level in (raw.get("severity") or {}).items():
        if rule_id not in RULES:
            raise ConfigError(f"{path}: unknown rule in severity: {rule_id}")
        try:
            cfg.severity[rule_id] = Severity.parse(str(level))
        except ValueError as exc:
            raise ConfigError(f"{path}: {exc}") from exc
    return cfg


def find_config(target: Path) -> Path | None:
    folder = target if target.is_dir() else target.parent
    candidate = folder / CONFIG_NAME
    return candidate if candidate.is_file() else None
