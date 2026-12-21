#!/usr/bin/env python3
"""cronlens - read a cron expression, see when it fires, in any timezone.

Standard library only. Run `python3 cronlens.py --help` for the commands.
"""

import argparse
import calendar
import json
import sys
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HORIZON_DAYS = 366 * 8
MONTHS = {n: i for i, n in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
WEEKDAYS = {n: i for i, n in enumerate("sun mon tue wed thu fri sat".split())}
WEEKDAY_NAMES = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()
MONTH_NAMES = "January February March April May June July August September October November December".split()
MACROS = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *",
          "@weekly": "0 0 * * 0", "@daily": "0 0 * * *", "@midnight": "0 0 * * *",
          "@hourly": "0 * * * *"}
ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def number(text, names):
    text = text.strip().lower()
    if text.isdigit():
        return int(text)
    if names and text[:3] in names:
        return names[text[:3]]
    raise ValueError(f"not a number: {text!r}")


def parse_field(text, low, high, names):
    picked = set()
    for item in text.split(","):
        item = item.strip()
        if not item:
            raise ValueError(f"empty item in {text!r}")
        span, step, stepped = item, 1, False
        if "/" in item:
            span, _, raw = item.partition("/")
            if not raw.isdigit() or int(raw) == 0:
                raise ValueError(f"bad step in {item!r}")
            step, span, stepped = int(raw), span or "*", True
        if span == "*":
            first, last = low, high
        elif "-" in span:
            head, _, tail = span.partition("-")
            first, last = number(head, names), number(tail, names)
        else:
            first = last = number(span, names)
            if stepped:
                last = high
        if first < low or last > high or first > last:
            raise ValueError(f"{item!r} is outside {low}-{high}")
        picked.update(range(first, last + 1, step))
    return picked


def parse(expression):
    text = MACROS.get(expression.strip().lower(), expression.strip())
    parts = text.split()
    if len(parts) != 5:
        raise ValueError(f"expected 5 fields, got {len(parts)}: {expression!r}")
    spec = {"minute": parse_field(parts[0], 0, 59, None),
            "hour": parse_field(parts[1], 0, 23, None),
            "month": parse_field(parts[3], 1, 12, MONTHS)}
    spec["last_day"] = "l" in parts[2].lower()
    rest = [item for item in parts[2].split(",") if item.strip().lower() != "l"]
    spec["day"] = parse_field(",".join(rest), 1, 31, None) if rest else set()
    spec["day_star"] = parts[2] == "*"
    spec["nth"], plain = {}, []
    for item in parts[4].split(","):
        if "#" not in item:
            plain.append(item)
            continue
        which, _, nth = item.partition("#")
        if not nth.isdigit() or not 1 <= int(nth) <= 5:
            raise ValueError(f"bad nth weekday in {item!r}")
        spec["nth"][int(nth)] = number(which, WEEKDAYS) % 7
    spec["weekday"] = parse_field(",".join(plain), 0, 7, WEEKDAYS) if plain else set()
    if 7 in spec["weekday"]:
        spec["weekday"].discard(7)
        spec["weekday"].add(0)
    spec["weekday_star"] = parts[4] == "*" and not spec["nth"]
    return spec


def matches(day, spec):
    if day.month not in spec["month"]:
        return False
    last = calendar.monthrange(day.year, day.month)[1]
    by_day = day.day in spec["day"] or (spec["last_day"] and day.day == last)
    by_weekday = (day.weekday() + 1) % 7 in spec["weekday"] or nth_matches(day, spec)
    if spec["day_star"] or spec["weekday_star"]:
        return by_day and by_weekday
    return by_day or by_weekday


def nth_matches(day, spec):
    weekday, occurrence = (day.weekday() + 1) % 7, (day.day - 1) // 7 + 1
    return any(w == weekday and n == occurrence for n, w in spec["nth"].items())


def instants(naive, zone):
    found = []
    for fold in (0, 1):
        aware = naive.replace(tzinfo=zone, fold=fold)
        if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == naive:
            if all(aware.astimezone(timezone.utc) != seen.astimezone(timezone.utc) for seen in found):
                found.append(aware)
    return found


def day_fires(day, spec, zone):
    fires = []
    for hour in sorted(spec["hour"]):
        for minute in sorted(spec["minute"]):
            fires.extend(instants(datetime.combine(day, time(hour, minute)), zone))
    return sorted(fires)


def once_per_wall(times):
    seen, kept = set(), []
    for moment in times:
        key = (moment.hour, moment.minute)
        if key not in seen:
            seen.add(key)
            kept.append(moment)
    return kept


def upcoming(spec, start, zone, count, both=False):
    found, day = [], start.date()
    last = day + timedelta(days=HORIZON_DAYS)
    while day <= last and len(found) < count:
        if matches(day, spec):
            fires = day_fires(day, spec, zone)
            found.extend(t for t in (fires if both else once_per_wall(fires)) if t > start)
        day += timedelta(days=1)
    return found[:count]


def window(spec, start, end, zone, both=False):
    found, day = [], start.date()
    while day <= end.date():
        if matches(day, spec):
            fires = day_fires(day, spec, zone)
            found.extend(t for t in (fires if both else once_per_wall(fires)) if start <= t < end)
        day += timedelta(days=1)
    return found


def listing(items, cap=8):
    if len(items) > cap:
        return f"{items[0]} to {items[-1]} ({len(items)} values)"
    if len(items) == 1:
        return str(items[0])
    return ", ".join(str(i) for i in items[:-1]) + " and " + str(items[-1])


def when(spec):
    minutes, hours = sorted(spec["minute"]), sorted(spec["hour"])
    if len(minutes) == 60 and len(hours) == 24:
        return "every minute"
    if len(hours) == 24:
        return f"every hour at minute {listing(minutes)}"
    if len(minutes) == 60:
        return f"every minute of hours {listing(hours)}"
    if len(hours) * len(minutes) <= 6:
        return "at " + ", ".join(f"{h:02d}:{m:02d}" for h in hours for m in minutes)
    return f"at minutes {listing(minutes)} past hours {listing(hours)}"


def days(spec):
    on = []
    if not spec["weekday_star"]:
        names = [WEEKDAY_NAMES[i] for i in sorted(spec["weekday"])]
        names += [f"the {ORDINALS[n]} {WEEKDAY_NAMES[w]}" for n, w in sorted(spec["nth"].items())]
        if names:
            on.append("on " + listing(names))
    if spec["last_day"]:
        on.append("on the last day of the month")
    if spec["day"] and not spec["day_star"]:
        on.append("on day " + listing(sorted(spec["day"])))
    if not on:
        return "every day"
    both = len(on) > 1 and not spec["day_star"] and not spec["weekday_star"]
    return (" or " if both else " and ").join(on)


def months(spec):
    if len(spec["month"]) == 12:
        return ""
    return " in " + listing([MONTH_NAMES[i - 1] for i in sorted(spec["month"])])


def explain(spec):
    return f"{when(spec)} {days(spec)}{months(spec)}."


def moment(text, zone):
    if text is None or text.strip().lower() == "now":
        return datetime.now(timezone.utc)
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"not an ISO date or time: {text!r}")
    return value.replace(tzinfo=zone) if value.tzinfo is None else value


def report(fires, both, as_json):
    if as_json:
        print(json.dumps([{"local": t.isoformat(), "utc": t.astimezone(timezone.utc).isoformat()} for t in fires], indent=2))
        return
    seen = set()
    for moment_ in fires:
        key = (moment_.isoformat(), moment_.hour, moment_.minute)
        repeat = both and (moment_.date(), moment_.hour, moment_.minute) in seen
        seen.add((moment_.date(), moment_.hour, moment_.minute))
        print(moment_.strftime("%Y-%m-%d %H:%M %Z") + (" (repeated hour)" if repeat else ""))


def build_parser():
    parser = argparse.ArgumentParser(prog="cronlens", description="Read a cron expression and see when it fires, in any timezone.")
    sub = parser.add_subparsers(dest="command", required=True)
    nxt = sub.add_parser("next", help="the next fire times after a moment")
    nxt.add_argument("expression")
    nxt.add_argument("-n", "--count", type=int, default=5)
    nxt.add_argument("--from", dest="start")
    nxt.add_argument("--tz", default="UTC")
    nxt.add_argument("--both", action="store_true", help="list both passes through a repeated hour")
    nxt.add_argument("--json", action="store_true")
    due = sub.add_parser("due", help="every fire time in a window")
    due.add_argument("expression")
    due.add_argument("--from", dest="start")
    due.add_argument("--to", dest="end", required=True)
    due.add_argument("--tz", default="UTC")
    due.add_argument("--both", action="store_true")
    due.add_argument("--json", action="store_true")
    why = sub.add_parser("explain", help="describe an expression in English")
    why.add_argument("expression")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        spec = parse(args.expression)
        if args.command == "explain":
            print(explain(spec))
            return 0
        zone = ZoneInfo(args.tz)
        start = moment(args.start, zone)
        if args.command == "next":
            if args.count < 1:
                raise ValueError("--count must be at least 1")
            fires = upcoming(spec, start, zone, args.count, args.both)
        else:
            fires = window(spec, start, moment(args.end, zone), zone, args.both)
    except (ValueError, ZoneInfoNotFoundError) as error:
        print(f"cronlens: {error}", file=sys.stderr)
        return 2
    if not fires:
        print("cronlens: no fire times in range (does this expression ever match?)", file=sys.stderr)
        return 1
    report(fires, args.both, getattr(args, "json", False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
