"""Sorts the free text on a lead into the box it belongs in: what the document says (document remarks), what people wrote (notes),
the merge trail and the reader's comments on legibility (system notes), and address lines that were left in the notes."""
from __future__ import annotations

import re

CUES = re.compile(r"\b(form|card|badge|handwrit\w*|unclear|uncertain|legible|illegible|appears?|visible|stapled|printed|logo|transcribed|ticked|blank|looks? like|read as|written|obscured|partially|scribbled|crossed)\b", re.I)
ALIASES = {"SIA": r"\bS\.?I\.?A\b|science\s*in\s*action", "TiQer": r"\bti[ck]?q[eu]?r\b", "PlayLab": r"play\s*-?lab", "Math Max": r"math[s]?\s*-?\s*max", "Xperimentor": r"\bxperimentor\b"}
STREET = re.compile(r"\b(floor|road|rd|street|nagar|layout|main|cross|block|sector|colony|apartment|house|building|plot|stage|extn|lane|market|complex|bhavan|phase|shop|survey|h\.?no)\b", re.I)
ADDRESS_LABEL = re.compile(r"^(address|location line)\s*:\s*", re.I)
REMARKS_LABEL = re.compile(r"^Remarks\b[^:]{0,30}:\s*", re.I)
NOT_REMARKS = re.compile(r"(Visitor category|Event)\b")


def parts(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"; |\n", text or "") if part.strip()]


def kind(part: str) -> str:
    """trail (merge history), doc (what the document says), drop (a comment on legibility or on what the document looks like), or people (what someone typed)."""
    if re.match(r"(Also on #|Split from #)", part):
        return "trail"
    if REMARKS_LABEL.match(part) or re.match(r"(Other phone|Other products|Visitor category)\s*:", part):
        return "doc"
    return "drop" if CUES.search(part) else "people"


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def address_line(part: str, address: str) -> str:
    """'dup' when the address already holds this line, 'move' when the part is a bare address line, else ''."""
    line = ADDRESS_LABEL.sub("", part).strip(" ,.")
    if len(squash(line)) >= 6 and squash(line) in squash(address):
        return "dup"
    if "@" in part or CUES.search(part):
        return ""
    return "move" if ADDRESS_LABEL.match(part) or (re.match(r"[#\d]", part) and STREET.search(part) and len(part) < 120) else ""


def join(*texts: str) -> str:
    seen: list[str] = []
    for text in texts:
        seen += [part for part in parts(text) if part not in seen]
    return "; ".join(seen)


def split(notes: str, address: str = "", typed: bool = True) -> dict[str, str]:
    """Where each piece of `notes` goes. typed=False is for the reader's own notes, where nothing is a person's words."""
    out: dict[str, list[str]] = {"notes": [], "document_remarks": [], "system_notes": []}
    for part in parts(notes):
        found = address_line(part, address)
        if found == "dup":
            continue
        if found == "move":
            line = ADDRESS_LABEL.sub("", part).strip(" ,.")
            if address:
                out["document_remarks"].append(f"Other address: {line}")
            else:
                address = line
            continue
        what = kind(part)
        box = "system_notes" if what in ("trail", "drop") else "document_remarks" if what == "doc" or (what == "people" and not typed) else "notes"
        out[box].append(REMARKS_LABEL.sub("", part) if box == "document_remarks" else part)
    return {**{name: "; ".join(dict.fromkeys(texts)) for name, texts in out.items()}, "address": address}


def products_in(text: str, labels: list[str]) -> list[str]:
    """The listed products a piece of text names ("Science in Action" is SIA, "Play Lab" is PlayLab)."""
    return [label for label in labels if re.search(ALIASES.get(label, rf"\b{re.escape(label)}\b"), text, re.I)]


def products_from(texts: list[str], labels: list[str]) -> list[str]:
    """Products named in the remarks and notes. A description of the form ("Xperimentor contact form") does not count, so only remarks lines can name Xperimentor."""
    found: list[str] = []
    for text in texts:
        for part in parts(text):
            if NOT_REMARKS.match(part):
                continue
            for name in products_in(part, labels):
                if (name != "Xperimentor" or REMARKS_LABEL.match(part) or kind(part) == "people") and name not in found:
                    found.append(name)
    return found
