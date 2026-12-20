"""Data-only team rules. Never evaluate model-derived Python expressions."""
import re
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2] / "config" / "rules"


def read(name):
    path = ROOT / (name + ".yaml")
    if not path.is_file():
        return []
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    return doc if isinstance(doc, list) else doc.get("rules", [])


def missing(text):
    compact = re.sub(r"\s+", "", text).casefold()
    return list(dict.fromkeys(field for row in read("clarify") if re.search(row["match"], text, re.I)
                              for field in row["fields"] if field.replace(" ", "").casefold() not in compact))


def evaluate(kind, state):
    for domain in ("common", "safety", kind):
        for rule in read(domain):
            key = rule.get("condition")
            if rule.get("status") == "confirmed" and isinstance(key, str) and key in state and state[key] != rule["check"]:
                yield rule
