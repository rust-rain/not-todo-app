"""iCalendar feed so due dates and scheduled slots show up in any calendar (subscribe by URL)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    # RFC 5545: lines longer than 75 octets are folded
    out, raw = [], line.encode()
    while len(raw) > 75:
        cut = 75
        while (raw[cut] & 0xC0) == 0x80:  # don't split a UTF-8 sequence
            cut -= 1
        out.append(raw[:cut].decode())
        raw = b" " + raw[cut:]
    out.append(raw.decode())
    return out


def _dt(value: str) -> str:
    """With an offset: the exact instant, in UTC. Without one: a floating local time."""
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        return dt.strftime("%Y%m%dT%H%M%S")
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def build_calendar(tasks: list[dict], name: str = "Not-To-Do") -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//nottodo//not-todo-app//EN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_esc(name)}",
    ]
    for t in tasks:
        base_desc = "\n".join(
            x
            for x in [
                f"{t['key']} · status {t['status']} · decision {t['decision']} · score {t['score']}",
                t.get("description") or "",
                f"Outcome: {t['outcome']}" if t.get("outcome") else "",
                f"Why: {t['decision_rationale']}" if t.get("decision_rationale") else "",
            ]
            if x
        )
        if t.get("scheduled_start"):
            start = t["scheduled_start"]
            end = (
                t.get("scheduled_end")
                or (datetime.fromisoformat(start) + timedelta(minutes=t.get("estimate_minutes") or 30)).isoformat()
            )
            lines += [
                "BEGIN:VEVENT",
                f"UID:nottodo-{t['id']}-slot@nottodo",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_dt(start)}",
                f"DTEND:{_dt(end)}",
                f"SUMMARY:{_esc(t['title'])}",
                f"DESCRIPTION:{_esc(base_desc)}",
                "END:VEVENT",
            ]
        if t.get("due_date"):
            d = date.fromisoformat(t["due_date"])
            prefix = "⚠ DUE" if t.get("hard_deadline") else "Due"
            lines += [
                "BEGIN:VEVENT",
                f"UID:nottodo-{t['id']}-due@nottodo",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
                f"SUMMARY:{_esc(prefix + ': ' + t['title'])}",
                f"DESCRIPTION:{_esc(base_desc)}",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
