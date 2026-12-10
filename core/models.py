"""Action / Result data models (stdlib dataclasses, koi external dependency nahi)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Risk(str, Enum):
    SAFE = "safe"            # read, list
    MEDIUM = "medium"        # write file, start process
    DANGEROUS = "dangerous"  # delete, deploy, git push, installs


@dataclass
class Action:
    """Brain ka faisla: kaunsa tool, kaunse arguments."""
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Result:
    ok: bool
    output: str = ""
    error: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, output: str = "", **data: Any) -> "Result":
        return cls(True, output=output, data=data)

    @classmethod
    def failure(cls, error: str, output: str = "", **data: Any) -> "Result":
        return cls(False, output=output, error=error, data=data)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
