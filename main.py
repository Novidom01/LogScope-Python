"""LogScope command-line entry point.

Basic use: python main.py
Other use: python main.py --file examples/demo.log --level ERROR
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from core import LEVELS, build_report, filter_events, read_log, render_report, save_csv
DEMO_LOG = Path(__file__).resolve().parent / "examples" / "demo.log"


def valid_day(value: str) -> date:
    """Convert an ISO date option to a date or show an argparse error."""

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("дата должна быть в формате ГГГГ-ММ-ДД") from exc
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("дата должна быть в формате ГГГГ-ММ-ДД")
    return parsed


def make_parser() -> argparse.ArgumentParser:
    """Configure a friendly command-line interface."""

    parser = argparse.ArgumentParser(
        description="LogScope: статистика, фильтры и выгрузка логов приложений."
    )
    parser.add_argument("--file", type=Path, default=DEMO_LOG,
                        help="путь к лог-файлу; по умолчанию встроенный пример")
    parser.add_argument("--level", choices=LEVELS, action="append",
                        help="уровень; параметр можно повторять")
    parser.add_argument("--service", help="точное имя сервиса, без учёта регистра")
    parser.add_argument("--since", type=valid_day, help="начало периода: ГГГГ-ММ-ДД")
    parser.add_argument("--until", type=valid_day, help="конец периода: ГГГГ-ММ-ДД")
    parser.add_argument("--contains", help="слово или фраза в сообщении")
    parser.add_argument("--csv", type=Path, help="сохранить отфильтрованные события в CSV")
    parser.add_argument("--show-events", action="store_true",
                        help="вывести найденные события после отчёта")
    return parser


def run(arguments: list[str] | None = None) -> int:
    """Read, analyze and optionally export a log; return a process exit code."""

    parser = make_parser()
    args = parser.parse_args(arguments)
    if args.since and args.until and args.since > args.until:
        parser.error("--since не может быть позже --until")

    try:
        loaded = read_log(args.file)
    except (OSError, UnicodeError) as exc:
        print(f"Не удалось прочитать файл '{args.file}': {exc}", file=sys.stderr)
        return 1

    selected = filter_events(
        loaded.events,
        levels=set(args.level) if args.level else None,
        service=args.service,
        since=args.since,
        until=args.until,
        phrase=args.contains,
    )
    print(render_report(build_report(selected), loaded.invalid_lines))

    if args.show_events:
        print("\nНАЙДЕННЫЕ СОБЫТИЯ:")
        for event in selected:
            print(f"  {event.timestamp:%Y-%m-%d %H:%M:%S} | {event.level} | "
                  f"{event.service} | {event.message}")

    if args.csv:
        try:
            count = save_csv(selected, args.csv)
        except OSError as exc:
            print(f"Не удалось сохранить CSV '{args.csv}': {exc}", file=sys.stderr)
            return 1
        print(f"\nCSV сохранён: {args.csv} ({count} строк данных)")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
