"""Reads the free-text demo answer ("Online - 1st week Dec", "At School Dec 4th") into a mode and a week, so demo requests can be counted and filtered."""
from __future__ import annotations

import re
import calendar
from datetime import date, datetime, timedelta

from didac_app.remarks import NOT_REMARKS, REMARKS_LABEL, kind, parts

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(?<![a-z])(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])"
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": 4}
WEEK = re.compile(r"(?:(\d)\s*(?:st|nd|rd|th)?|(first|second|third|fourth|last))\s*week|week\s*(\d)", re.I)


def week_of(day: int) -> int:
    return min((day - 1) // 7 + 1, 4)  # W1 is days 1-7, W2 8-14, W3 15-21, W4 the rest


def mode_of(text: str) -> str:
    found = [name for name, pattern in (("At school", r"at\s*school|school demo|in school"), ("Online", r"online|virtual"), ("Office visit", r"office|cent(?:er|re) visit|xpzone")) if re.search(pattern, text, re.I)]
    return " + ".join(found) or ("Yes, mode not given" if re.search(r"\byes\b|interested|demo", text, re.I) else "")


def when_of(text: str, captured: date) -> tuple[str, str]:
    """(bucket like '2026-12 W1', 'ok' or why it needs a look). The bucket is empty when no date is written."""
    week = WEEK.search(text)
    rest = WEEK.sub(" ", text)
    months = list(dict.fromkeys(m.group(1)[:3].lower() for m in re.finditer(MONTH, rest, re.I) if m.group(1).lower() != "may" or re.search(r"\d\s*$|^\s*\d", rest[max(0, m.start() - 3):m.start()] + "|" + rest[m.end():m.end() + 3])))  # "may" the verb is not May
    if re.search(r"next\s*week", text, re.I) and not months:
        due = captured + timedelta(days=7)
        return f"{due.year}-{due.month:02d} W{week_of(due.day)}", "next week counted from the day it was captured"
    if not months:
        return "", "a week with no month" if week else ""
    month = MONTHS.index(months[0]) + 1
    year = captured.year + (1 if month < captured.month else 0)
    name = re.escape(rest and re.search(MONTH, rest, re.I).group(1))
    day = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s*[/\-]?\s*(?:of\s+)?{name}(?![a-z])|(?<![a-z]){name}(?![a-z])\s*[/\-]?\s*(\d{{1,2}})(?!\d|\s*(?:am|pm|:))", rest, re.I)
    number = int(next(g for g in (day.groups() if day else ()) if g)) if day and any(day.groups()) else 0
    if number and not 1 <= number <= 31:
        number = 0
    if number:
        label, why = f"{year}-{month:02d} W{week_of(number)}", "ok"
    elif week:
        label, why = f"{year}-{month:02d} W{int(next(g for g in week.groups() if g)) if week.group(1) or week.group(3) else ORDINALS[week.group(2).lower()]}", "ok"
    else:
        label, why = f"{year}-{month:02d}", "month only, no week written"
    if len(months) > 1:
        why = f"more than one month written ({', '.join(months)})"
    elif re.search(r"after|before", rest, re.I):
        why = "says after/before a date"
    return label, why


def readable(bucket: str) -> str:
    """'2026-12 W1' -> 'Dec 1st week'; other years keep the year; '' when there is no date."""
    m = re.match(r"(\d{4})-(\d\d)(?: W(\d))?", bucket or "")
    if not m:
        return ""
    year, month, week = m.groups()
    name = MONTHS[int(month) - 1].title() + ("" if int(year) == date.today().year else f" {year}")
    return f"{name} {['', '1st', '2nd', '3rd', '4th'][int(week)]} week" if week else f"{name} (week not given)"


def span(bucket: str) -> tuple[date, date] | None:
    """The first and last day a bucket stands for: W1 is days 1-7 and W4 runs to the end of the month; a month with no week is the whole month."""
    m = re.match(r"(\d{4})-(\d\d)(?: W(\d))?", bucket or "")
    if not m:
        return None
    year, month, week = int(m[1]), int(m[2]), int(m[3] or 0)
    last = calendar.monthrange(year, month)[1]
    return (date(year, month, 1 + 7 * (week - 1)), date(year, month, 7 * week if week < 4 else last)) if week else (date(year, month, 1), date(year, month, last))


def demo_of(lead) -> tuple[str, str, str]:
    """(mode, bucket, what to check) for a lead, read from its demo answer and then from the remarks and notes. bucket is '' when no date is written."""
    captured = datetime.fromisoformat(lead.created_at).date()
    texts = [("answer", lead.demo_interest or "")] + [("remarks", REMARKS_LABEL.sub("", part)) for part in parts(f"{lead.document_remarks}; {lead.notes}") if kind(part) in ("doc", "people") and not NOT_REMARKS.match(part)]
    found = [(src, *when_of(text, captured)) for src, text in texts if text and when_of(text, captured)[0]]
    if not found:
        return mode_of(lead.demo_interest or ""), "", ""
    src, bucket, why = found[0]
    if len({f[1] for f in found}) > 1:
        why = f"the demo answer and the remarks disagree ({' vs '.join(sorted({f[1] for f in found}))})"
    elif src == "remarks" and not when_of(lead.demo_interest or "", captured)[0]:
        why = "the date is only in the remarks" + ("" if why == "ok" else f" ({why})")
    return mode_of(lead.demo_interest or ""), bucket, "" if why == "ok" else why
