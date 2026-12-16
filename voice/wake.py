"""Voice tuning core (Phase 14.2): wake aliases, fuzzy match, confidence thresholds, hit stats.

Config `voice` key:
  wake_aliases: ["buddy", "badi", "body", "buddi"]   -- inhe wake word mana jata hai
  wake_threshold: 0.55        -- confidence is se upar = wake
  confirm_below_threshold: 0.35 -- is se upar magar wake_threshold se neeche = "did you mean?" confirm
  spoken_confirm: false       -- dangerous action par bol kar "haan/nahi" poocho (timeout = deny)
  push_to_talk: false         -- hotkey dabao, wake word ke bagair bolo
  push_to_talk_hotkey: "ctrl+alt+space"
"""
from __future__ import annotations

import json
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.config import ROOT, cfg

VOICE_DEFAULTS: dict[str, Any] = {
    "wake_aliases": ["buddy", "badi", "body", "buddi"],
    "wake_threshold": 0.55,
    "confirm_below_threshold": 0.35,
    "spoken_confirm": False,
    "push_to_talk": False,
    "push_to_talk_hotkey": "ctrl+alt+space",
    "stats_file": "memory/voice_stats.json",
    "tuning_file": "memory/mic_tuning.json",
    "phrase_log_size": 20,
    "confirm_timeout": 8.0,
}
_LEAD = ("hey", "ok", "okay", "oye")
_PUNCT = re.compile(r"[^a-z0-9\s]+")
FUZZY_MIN = 0.75


def voice_config() -> dict[str, Any]:
    """DEFAULTS + config.json ka `voice` dict (galat types ignore)."""
    out = dict(VOICE_DEFAULTS)
    raw = cfg.get("voice")
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in out and v is not None:
                out[k] = v
    try:
        out["wake_threshold"] = min(0.99, max(0.05, float(out["wake_threshold"])))
        out["confirm_below_threshold"] = min(out["wake_threshold"], max(0.0, float(out["confirm_below_threshold"])))
        out["phrase_log_size"] = max(1, min(200, int(out["phrase_log_size"])))
        out["confirm_timeout"] = max(1.0, min(60.0, float(out["confirm_timeout"])))
    except (TypeError, ValueError):
        out["wake_threshold"], out["confirm_below_threshold"] = 0.55, 0.35
    aliases = out.get("wake_aliases")
    if isinstance(aliases, str):
        aliases = [x.strip() for x in aliases.split(",")]
    if not isinstance(aliases, (list, tuple)):
        aliases = []
    out["wake_aliases"] = [str(a).strip() for a in aliases if str(a).strip()] or ["buddy"]
    return out


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", (text or "").lower())).strip()


def _ratio(a: str, b: str) -> float:
    from core.apps import ratio

    return ratio(a, b)


@dataclass
class WakeResult:
    kind: str            # wake | confirm | ignore
    alias: str = ""
    score: float = 0.0
    rest: str = ""
    text: str = ""
    conf: float = -1.0
    message: str = ""


class WakeMatcher:
    """Heard text + confidence -> wake / confirm ('did you mean?') / ignore."""

    def __init__(self, aliases: list[str] | None = None, wake_threshold: float = 0.55,
                 confirm_below: float = 0.35) -> None:
        self.aliases = [normalize(a) for a in (aliases or ["buddy"]) if normalize(a)]
        self.wake_threshold = float(wake_threshold)
        self.confirm_below = float(confirm_below)

    @classmethod
    def from_config(cls) -> "WakeMatcher":
        v = voice_config()
        return cls(v["wake_aliases"], v["wake_threshold"], v["confirm_below_threshold"])

    def match(self, text: str) -> tuple[str, float, str]:
        """(alias, score, rest) — best alias jo text ke shuru mein (ya 'hey/ok' ke baad) mile."""
        words = normalize(text).split()
        if not words:
            return "", 0.0, ""
        best = ("", 0.0, "")
        for alias in self.aliases:
            at = alias.split()
            k = len(at)
            for start in (0, 1):
                if start == 1 and words[0] not in _LEAD:
                    continue
                if start >= len(words):
                    continue
                win = words[start:start + k]
                if not win:
                    continue
                cand = " ".join(win)
                if win == at:
                    return alias, 1.0, " ".join(words[start + k:])
                # fuzzy: itne hi tokens ya ek kam/zyada
                sc = _ratio(cand, alias)
                if sc >= FUZZY_MIN and sc > best[1]:
                    rest_from = start + k if len(win) == k else start + len(win)
                    best = (alias, round(sc, 3), " ".join(words[rest_from:]))
        return best

    def judge(self, text: str, conf: float = -1.0) -> WakeResult:
        alias, score, rest = self.match(text)
        eff = 1.0 if conf is None or conf < 0 else float(conf)
        if not alias:
            return WakeResult("ignore", text=text, conf=conf)
        if eff >= self.wake_threshold:
            return WakeResult("wake", alias=alias, score=score, rest=rest, text=text, conf=conf)
        if eff >= self.confirm_below:
            return WakeResult("confirm", alias=alias, score=score, rest=rest, text=text, conf=conf,
                              message=f"Shak: \"{text}\" ({eff:.2f}) — \"{alias}\" samjha jaye? Haan/nahi bolo.")
        return WakeResult("ignore", alias=alias, score=score, rest=rest, text=text, conf=conf)

    @staticmethod
    def to_gate_text(res: WakeResult, wake: str = "buddy") -> str:
        """Alias ('badi'/'body') ko BuddyGate ke wake word ('buddy') mein badlo."""
        return wake + (" " + res.rest if res.rest else "")


def _stats_path(path: str | Path | None = None) -> Path:
    raw = str(path or voice_config().get("stats_file") or "memory/voice_stats.json")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


class VoiceStats:
    """Per-alias hit counts + last N phrases (redacted) — memory/voice_stats.json."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = _stats_path(path)

    def _empty(self) -> dict[str, Any]:
        return {"version": 1, "heard": 0, "wake": 0, "confirm": 0, "ignored": 0,
                "aliases": {}, "phrases": []}

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return self._empty()
        if not isinstance(d, dict):
            return self._empty()
        base = self._empty()
        base.update({k: d.get(k, base[k]) for k in base})
        if not isinstance(base["aliases"], dict):
            base["aliases"] = {}
        if not isinstance(base["phrases"], list):
            base["phrases"] = []
        return base

    def save(self, data: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="buddy_voice_", suffix=".json", dir=str(self.path.parent))
        try:
            with open(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            Path(tmp).replace(self.path)
        except Exception:
            try:
                Path(tmp).unlink()
            except OSError:
                pass
            raise
        return self.path

    def record(self, text: str, conf: float, kind: str, alias: str = "", now: float | None = None) -> dict[str, Any]:
        d = self.load()
        d["heard"] = int(d.get("heard", 0)) + 1
        if kind in ("wake", "confirm", "ignored"):
            d[kind] = int(d.get(kind, 0)) + 1
        if kind == "wake" and alias:
            d["aliases"][alias] = int(d["aliases"].get(alias, 0)) + 1
        try:
            from core.redact import redact

            shown = redact(text or "")
        except Exception:
            shown = text or ""
        entry = {"text": shown[:80], "conf": round(float(conf), 2) if conf is not None else -1,
                 "kind": kind, "alias": alias, "at": int(now if now is not None else time.time())}
        d["phrases"] = [*d["phrases"], entry][-int(voice_config().get("phrase_log_size") or 20):]
        self.save(d)
        return d

    def recent(self, n: int = 5) -> list[dict[str, Any]]:
        return list(self.load().get("phrases", []))[-max(0, int(n)):]

    def hits(self) -> dict[str, int]:
        return {str(k): int(v) for k, v in self.load().get("aliases", {}).items()}

    def totals(self) -> dict[str, int]:
        d = self.load()
        return {k: int(d.get(k, 0)) for k in ("heard", "wake", "confirm", "ignored")}

    def reset(self) -> None:
        self.save(self._empty())
