"""Parsing, filtering and summarizing plain-text application logs.

Input format (one event per line):
YYYY-MM-DD HH:MM:SS | LEVEL | service | message
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LEVEL_ORDER = ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG")
_TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_SERVICE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,39}$")


@dataclass(frozen=True)
class Event:
    """One validated event from the log file."""

    timestamp: datetime
    level: str
    service: str
    message: str
    line_number: int


@dataclass(frozen=True)
class LoadResult:
    """Parsed events and a list of rejected nonempty line numbers."""

    events: tuple[Event, ...]
    invalid_lines: tuple[int, ...]


@dataclass(frozen=True)
class Report:
    """Aggregate data produced from a sequence of filtered events."""

    total: int
    by_level: Counter[str]
    by_service: Counter[str]
    by_day: Counter[str]
    top_errors: tuple[tuple[str, int], ...]
    first_time: datetime | None
    last_time: datetime | None


def parse_line(line: str, line_number: int) -> Event | None:
    """Read one line; return None when the event does not match the format."""

    fields = [field.strip() for field in line.split("|", 3)]
    if len(fields) != 4 or not all(fields):
        return None

    stamp, level, service, message = fields
    if not _TIMESTAMP_PATTERN.fullmatch(stamp):
        return None
    if level not in LEVELS or not _SERVICE_PATTERN.fullmatch(service):
        return None

    try:
        timestamp = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None

    return Event(timestamp, level, service, message, line_number)


def read_log(file_path: str | Path) -> LoadResult:
    """Load events from UTF-8 text; skip empty lines and report invalid ones."""

    events: list[Event] = []
    invalid_lines: list[int] = []

    with Path(file_path).open("r", encoding="utf-8-sig") as source:
        for number, raw_line in enumerate(source, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            event = parse_line(line, number)
            if event is None:
                invalid_lines.append(number)
            else:
                events.append(event)

    return LoadResult(tuple(events), tuple(invalid_lines))


def filter_events(
    events: Iterable[Event],
    *,
    levels: set[str] | None = None,
    service: str | None = None,
    since: date | None = None,
    until: date | None = None,
    phrase: str | None = None,
) -> list[Event]:
    """Select events by severity, service, calendar dates, and text."""

    matches: list[Event] = []
    for event in events:
        if levels is not None and event.level not in levels:
            continue
        if service is not None and event.service.casefold() != service.casefold():
            continue
        if since is not None and event.timestamp.date() < since:
            continue
        if until is not None and event.timestamp.date() > until:
            continue
        if phrase is not None and phrase.casefold() not in event.message.casefold():
            continue
        matches.append(event)
    return matches


def build_report(events: Iterable[Event]) -> Report:
    """Count events and locate the most common error messages."""

    data = list(events)
    error_messages = Counter(
        f"{event.service}: {event.message}"
        for event in data
        if event.level in {"ERROR", "CRITICAL"}
    )
    errors_sorted = tuple(sorted(error_messages.items(), key=lambda row: (-row[1], row[0])))
    stamps = [event.timestamp for event in data]

    return Report(
        total=len(data),
        by_level=Counter(event.level for event in data),
        by_service=Counter(event.service for event in data),
        by_day=Counter(event.timestamp.date().isoformat() for event in data),
        top_errors=errors_sorted,
        first_time=min(stamps) if stamps else None,
        last_time=max(stamps) if stamps else None,
    )


def render_report(report: Report, invalid_lines: Iterable[int] = ()) -> str:
    """Build a Russian-language terminal report with stable output ordering."""

    invalid = list(invalid_lines)
    lines = [
        "LOGSCOPE — ОТЧЁТ ПО ЛОГАМ",
        "=" * 38,
        f"Событий после фильтрации: {report.total}",
        f"Некорректных строк в исходном файле: {len(invalid)}",
    ]
    if invalid:
        lines.append("Номера некорректных строк: " + ", ".join(map(str, invalid)))
    if report.total == 0:
        lines.append("По выбранным условиям событий не найдено.")
        return "\n".join(lines)

    errors = report.by_level["ERROR"] + report.by_level["CRITICAL"]
    lines.extend([
        f"Ошибки (ERROR + CRITICAL): {errors} ({errors / report.total:.1%})",
        f"Период: {report.first_time:%Y-%m-%d %H:%M:%S} — "
        f"{report.last_time:%Y-%m-%d %H:%M:%S}",
        "",
        "ПО УРОВНЯМ:",
    ])
    for level in _LEVEL_ORDER:
        if report.by_level[level]:
            lines.append(f"  {level:<8} {report.by_level[level]}")

    lines.extend(["", "ПО СЕРВИСАМ:"])
    for service, count in sorted(report.by_service.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"  {service:<16} {count}")

    lines.extend(["", "ПО ДНЯМ:"])
    for day, count in sorted(report.by_day.items()):
        lines.append(f"  {day}  {count}")

    lines.extend(["", "ЧАСТЫЕ ОШИБКИ (ТОП-5):"])
    if report.top_errors:
        for message, count in report.top_errors[:5]:
            lines.append(f"  {count} × {message}")
    else:
        lines.append("  Ошибок не найдено.")

    return "\n".join(lines)


def save_csv(events: Iterable[Event], output: str | Path) -> int:
    """Export selected events to CSV readable by Excel; return row count."""

    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(("timestamp", "level", "service", "message", "line_number"))
        for event in events:
            writer.writerow((event.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                             event.level, event.service, event.message, event.line_number))
            count += 1
    return count
