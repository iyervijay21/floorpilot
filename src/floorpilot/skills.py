"""Skills: one folder per task, with a SKILL.md that says when to use it,
which tools to call, and how to write the answer.

Adding a capability means adding a folder; no Python changes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).parent / "skills"


@dataclass
class Skill:
    name: str
    description: str
    triggers: list[str]
    tools: list[dict]
    instructions: str
    default_window: str = "last shift"
    default_zone: str | None = None
    output: str = "markdown"
    extra: dict = field(default_factory=dict)

    def score(self, question: str) -> int:
        q = question.lower()
        return sum(len(t.split()) for t in self.triggers if re.search(rf"\b{re.escape(t)}\b", q))


def load_skill(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not match:
        raise ValueError(f"{path}: missing YAML frontmatter")
    meta = yaml.safe_load(match.group(1))
    known = {"name", "description", "triggers", "tools", "default_window", "default_zone", "output"}
    return Skill(instructions=match.group(2).strip(), extra={k: v for k, v in meta.items() if k not in known},
                 **{k: v for k, v in meta.items() if k in known})


def load_skills(directory: Path | str = SKILLS_DIR) -> dict[str, Skill]:
    skills = [load_skill(p) for p in sorted(Path(directory).glob("*/SKILL.md"))]
    return {s.name: s for s in skills}
