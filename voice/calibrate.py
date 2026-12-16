"""Mic calibration (Phase 14.2): bol kar ambient/loud/recognition measure karo -> proposal file.

Kabhi config khud nahi badalta: `memory/mic_tuning.json` (proposal) + exact config lines deta hai.
User chahe to lines copy karke config.json ke `voice` section mein daale (T16).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from core.config import ROOT
from voice import audio
from voice.local_ear import split_heard
from voice.wake import WakeMatcher, VoiceStats, normalize, voice_config


def tuning_path(path: str | Path | None = None) -> Path:
    raw = str(path or voice_config().get("tuning_file") or "memory/mic_tuning.json")
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def _frame(res: dict) -> dict | None:
    if not res or not res.get("ok"):
        return None
    st = res.get("stats") or {}
    if not st.get("samples"):
        return None
    return {"dbfs": st["dbfs"], "clip_ratio": st.get("clip_ratio", 0.0), "samples": st["samples"]}


def suggest_threshold(analysis: dict, confs: list[float]) -> float:
    """Quiet room -> observed confidence ke hisab se; noisy room -> noise protection barqarar."""
    base = float(analysis.get("recommended_threshold", 0.55))
    if not confs:
        return round(base, 2)
    adj = max(0.3, min(0.8, round(min(confs) - 0.12, 2)))
    thr = max(base, adj) if base > 0.55 else min(base, adj)
    return round(min(0.8, max(0.3, thr)), 2)


def build_proposal(analysis: dict, heard: list[dict], configured_aliases: list[str]) -> dict[str, Any]:
    # Sirf successful wake hits ki confidence dekhte hain: "confirm" wale pehle se hi threshold se neeche hain,
    # unhe shamil karo to threshold hamesha neeche kheencha jayega.
    confs = [float(h["conf"]) for h in heard if h.get("conf", -1) >= 0 and h.get("kind") == "wake"]
    thr = suggest_threshold(analysis, confs)
    detected = []
    for h in heard:
        alias = normalize(str(h.get("alias") or ""))
        if alias and alias not in detected:
            detected.append(alias)
    aliases = (detected or [normalize(a) for a in configured_aliases])[:6] or ["buddy"]
    suggested = {"wake_aliases": aliases, "wake_threshold": thr,
                 "confirm_below_threshold": round(max(0.15, thr - 0.2), 2), "spoken_confirm": True}
    hits: dict[str, int] = {}
    for h in heard:
        if h.get("kind") == "wake" and h.get("alias"):
            hits[h["alias"]] = hits.get(h["alias"], 0) + 1
    return {"version": 1, "generated": int(time.time()), "ambient_db": analysis.get("ambient_db"),
            "peak_db": analysis.get("peak_db"), "clipping": bool(analysis.get("clipping")),
            "clip_ratio": analysis.get("clip_ratio", 0.0), "advice": analysis.get("advice", []),
            "heard": heard, "hits": hits, "suggested": suggested,
            "config_lines": {"voice": suggested}}


def config_text(proposal: dict[str, Any]) -> str:
    return json.dumps(proposal.get("config_lines") or {"voice": proposal.get("suggested", {})},
                      indent=2, ensure_ascii=False)


def run_calibration(ear, measure_fn: Callable[[float], dict], say: Callable[[str], None] = print,
                    record: Callable[[str, float, str, str], Any] | None = None,
                    write: bool = True, path: str | Path | None = None, timeout: float = 20.0,
                    wake_cmd: str = "WAKE") -> dict[str, Any]:
    """Calibration flow. ear: LocalEar jaisa `.command(cmd, timeout)`; measure_fn(seconds) -> audio.measure dict."""
    vc = voice_config()
    matcher = WakeMatcher(vc["wake_aliases"], vc["wake_threshold"], vc["confirm_below_threshold"])
    say("Mic calibration — 3 chhote steps. Shuru karne ke liye taiyar raho.\n")

    say("1) Chup raho — ambient noise measure (2 sec)...")
    amb = _frame(measure_fn(2.0))
    say("2) Ab ZOR SE 'buddy' bolo — peak / clipping check (2 sec)...")
    loud = _frame(measure_fn(2.0))
    frames = [f for f in (amb, loud) if f]
    if frames:
        analysis = audio.analyze(frames)
    else:
        analysis = {"ok": False, "ambient_db": None, "peak_db": None, "clipping": False, "clip_ratio": 0.0,
                    "recommended_threshold": float(vc["wake_threshold"]), "advice": ["level measure nahi hua"]}
    if amb:
        say(f"   ambient: {analysis['ambient_db']} dBFS  {audio.meter_line(analysis['ambient_db'])}")
    if loud:
        say(f"   loud:    {analysis['peak_db']} dBFS  {audio.meter_line(analysis['peak_db'])}"
            + ("  [CLIPPING]" if analysis["clipping"] else ""))
    for line in analysis.get("advice", []):
        say(f"   [!] {line}")

    say("\n3) Ab 3 dafa saaf awaaz mein 'buddy' bolo (wake word)...")
    heard: list[dict[str, Any]] = []
    for i in range(1, 4):
        say(f"   [{i}/3] sun raha hoon...")
        payload = ear.command(wake_cmd, timeout=timeout)
        if payload == "TIMEOUT":
            heard.append({"text": "", "conf": -1.0, "kind": "timeout", "alias": ""})
            say("        kuch sunai nahi diya (timeout).")
            continue
        if payload.startswith("ERR"):
            heard.append({"text": "", "conf": -1.0, "kind": "error", "alias": payload[4:].strip()})
            say(f"        mic/engine error: {payload[4:].strip()}")
            break
        conf, text = split_heard(payload)
        res = matcher.judge(text, conf)
        kind = "wake" if res.kind == "wake" else ("confirm" if res.kind == "confirm" else "ignored")
        heard.append({"text": text, "conf": round(float(conf), 2), "kind": kind, "alias": res.alias})
        if record:
            record(text, conf, kind, res.alias)
        tag = {"wake": f"wake ({res.alias})", "confirm": f"shak ({res.alias})", "ignored": "wake nahi mila"}[kind]
        say(f"        suna: \"{text}\"  conf {conf:.2f}  -> {tag}")

    proposal = build_proposal(analysis, heard, vc["wake_aliases"])
    if write:
        p = tuning_path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        proposal["written_to"] = str(p)
    say("\nProposal (config.json mein KHUD apply nahi hua — aap copy karo):")
    say(config_text(proposal))
    sug = proposal["suggested"]
    say(f"\nSuggestion: aliases {sug['wake_aliases']} | wake_threshold {sug['wake_threshold']} | "
        f"confirm_below {sug['confirm_below_threshold']}")
    if write:
        say(f"File: {proposal['written_to']}")
    return proposal


def record_to_stats(text: str, conf: float, kind: str, alias: str, stats: VoiceStats | None = None) -> None:
    try:
        (stats or VoiceStats()).record(text, conf, kind, alias)
    except Exception:
        pass
