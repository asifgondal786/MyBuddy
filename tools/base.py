"""Tool base class. Naya tool = ek class + @register."""
from __future__ import annotations

from typing import Any

from core.models import Result, Risk


def arg(type: str = "str", desc: str = "", required: bool = False, default: Any = None) -> dict:
    """Argument schema helper. type: str | int | float | bool | list"""
    return {"type": type, "desc": desc, "required": required, "default": default}


def _coerce(name: str, value: Any, typ: str) -> Any:
    try:
        if typ == "str":
            return str(value)
        if typ == "int":
            return int(value)
        if typ == "float":
            return float(value)
        if typ == "bool":
            if isinstance(value, bool):
                return value
            s = str(value).strip().lower()
            if s in ("1", "true", "yes", "y", "on", "haan", "han"):
                return True
            if s in ("0", "false", "no", "n", "off", "nahi", "nahin"):
                return False
            raise ValueError(value)
        if typ == "list":
            if isinstance(value, (list, tuple)):
                return list(value)
            return [x.strip() for x in str(value).split(",") if x.strip()]
    except (ValueError, TypeError):
        raise ValueError(f"Argument '{name}' ki value '{value}' {typ} nahi hai") from None
    return value


class Tool:
    name: str = ""
    description: str = ""
    risk_level: Risk = Risk.SAFE
    args_schema: dict[str, dict] = {}
    # Safety layer in names se pata karta hai ke kya check karna hai:
    write_paths: tuple[str, ...] = ()    # un args ke paths allowed folders ke andar hone chahiyen
    command_args: tuple[str, ...] = ()   # un args mein shell command hai (blocklist check)
    rest_arg: str | None = None          # CLI mein baqi poori line is arg mein jati hai

    def sandbox_exempt(self, args: dict[str, Any]) -> bool:
        """Override karo agar kuch args allowed folders ke bahar bhi theek hain (wajah tool ke andar)."""
        return False

    def validate(self, args: dict[str, Any]) -> dict[str, Any]:
        unknown = set(args) - set(self.args_schema)
        if unknown:
            raise ValueError(f"Unknown argument(s): {', '.join(sorted(unknown))}")
        out: dict[str, Any] = {}
        for key, spec in self.args_schema.items():
            if key in args and args[key] is not None:
                out[key] = _coerce(key, args[key], spec.get("type", "str"))
            elif spec.get("required"):
                raise ValueError(f"Missing required argument: {key}")
            else:
                out[key] = spec.get("default")
        return out

    def risk_for(self, args: dict[str, Any]) -> Risk:
        """Args ke hisab se risk badal sakte ho (override karo)."""
        return self.risk_level

    def run(self, **args: Any) -> Result:  # pragma: no cover
        raise NotImplementedError

    def usage(self) -> str:
        lines = [f"{self.name}  [{self.risk_level.value}]", f"  {self.description}"]
        for k, s in self.args_schema.items():
            req = "required" if s.get("required") else f"default={s.get('default')!r}"
            lines.append(f"    {k} ({s.get('type', 'str')}, {req}): {s.get('desc', '')}")
        return "\n".join(lines)
