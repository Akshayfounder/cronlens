# cronlens

Read a cron expression and see when it actually fires, in any timezone.

One file, no dependencies. Python 3.9 or newer, because it uses the standard
library's `zoneinfo` for real timezone rules rather than a fixed offset.

**Discipline: Sprint** (300 lines, standard library only), Code Olympics Winter
Championship 2026. A 33-second demo, recorded from real runs: https://vimeo.com/1256935446

## Why this exists

Ask any cron tool when `30 2 * * *` runs in New York on 14 March 2027. Most will
tell you 02:30. That time does not exist: the clock goes from 01:59:59 straight
to 03:00, and in practice the job either does not run or runs at a time nobody
predicted. The other half of the problem is 1 November, when 01:30 happens
twice, and the question is whether the job ran once, twice, or not at all.

cronlens answers with wall-clock times you can check against your own clock,
and it says out loud when a time is skipped or repeated instead of quietly
shifting it.

## Use

```
python3 cronlens.py next '30 9 * * 1-5' --tz Asia/Kolkata
python3 cronlens.py next '30 2 * * *' --tz America/New_York --from 2027-03-12T00:00 -n 3
python3 cronlens.py due '0 */6 * * *' --from 2026-12-21T00:00 --to 2026-12-22T00:00 --tz UTC
python3 cronlens.py explain '0 9 L * *'
```

No install, no configuration, no network. `--from` takes an ISO date or date
and time; a time without an offset is read in the zone you gave with `--tz`, and
`now` means now. `--json` prints the same times as local and UTC ISO strings.

What it prints, and what it refuses to print:

```
$ python3 cronlens.py next '30 2 * * *' --tz America/New_York --from 2027-03-12T00:00 -n 3
2027-03-12 02:30 EST
2027-03-13 02:30 EST
2027-03-15 02:30 EDT        <- the 14th is missing, because 02:30 never happened

$ python3 cronlens.py next '30 1 * * *' --tz America/New_York --from 2026-10-31T12:00 -n 3 --both
2026-11-01 01:30 EDT
2026-11-01 01:30 EST (repeated hour)
2026-11-02 01:30 EST

$ python3 cronlens.py explain '0 9 * * 5#3'
at 09:00 on the third Friday.

$ python3 cronlens.py next '0 0 30 2 *' --from 2026-01-01
cronlens: no fire times in range (does this expression ever match?)
```

## What it understands

| Field | Range | Notes |
| --- | --- | --- |
| minute | 0-59 | |
| hour | 0-23 | |
| day of month | 1-31 | `L` for the last day of the month |
| month | 1-12 | `jan` to `dec` |
| day of week | 0-7 | `sun` to `sat`, 0 and 7 are both Sunday, `5#3` for the third Friday |

Lists (`1,15`), ranges (`9-17`), steps (`*/15`, `5/20`) and names work in every
field, plus `@hourly`, `@daily`, `@midnight`, `@weekly`, `@monthly`, `@yearly`
and `@annually`. `5/20` means "from 5, every 20", so 5, 25 and 45.

## The decisions behind it

**A time that does not exist is skipped, never shifted.** Shifting 02:30 to 03:30
keeps the job running but silently changes the interval and hides the fact that
the schedule does not hold on that day. Skipping is the honest answer, and it is
what the operating system's own cron does.

**A time that happens twice runs once, unless you ask for both.** One run matches
the "every day at 01:30" promise. `--both` shows both passes through the
repeated hour, marked, so you can see the ambiguity rather than guess at it.

**Day of month and day of week are ORed when both are restricted.** This is the
rule Vixie cron and every clone of it use, and it surprises people: `0 0 1 * 1`
runs on the first of the month *and* on every Monday, not only on Mondays that
are the first. When one of the two is `*`, the other alone decides.

**`L` and `#` are extensions.** They come from Quartz rather than from Vixie cron,
and they are here because "the last day of the month" and "the third Friday" are
the two schedules people actually write by hand and get wrong. The README says
so, because a tool that quietly accepts a syntax its user's cron daemon will
reject is a trap.

**`next` looks eight years ahead and then stops.** Eight years is far enough for
a leap-day schedule (`0 0 29 2 *`) to prove itself and short enough to answer
instantly. An expression that can never match, like 30 February, exits 1 with a
message instead of searching forever.

**Bad input fails loudly.** A malformed expression exits 2 with one line saying
what is wrong and where: `'61' is outside 0-59`. The same for an unknown zone and
an unparseable `--from`. Nothing is guessed, and nothing is silently repaired.

**Time zone data is the host's.** `zoneinfo` reads the system tzdata, so the
tool inherits whatever the operating system knows about rule changes. Vendoring
a copy would make the repository stale the moment a government changes a rule.

## What it does not do

- No seconds field, no `@reboot`, no cronie `RANDOM_DELAY`: this reads schedules,
  it does not run them.
- No `W` (nearest weekday). It is the one common extension left out, because its
  behaviour when the month starts on a Saturday is disputed between
  implementations, and a wrong answer is worse than no answer.
- No "did my job actually run" checking. That needs the machine's own logs.

## Tests

```
python3 -m unittest discover -s tests
```

43 tests, no framework beyond `unittest`. They cover the parse surface (steps,
ranges, names, macros, `L`, `#`, every way an expression can be malformed), the
day-of-month/day-of-week rule, leap days, an impossible date, the half-open
window, and the two daylight-saving cases in both directions: the hour that does
not exist is skipped, the hour that repeats runs once by default and twice with
`--both`. The command-line tests check exit codes and the JSON shape, not just
the happy path.

Edge cases that are handled and named above: missing hour, repeated hour, leap
day, month-end with `L`, a fifth weekday that some months do not have, and an
expression that can never fire. The one known gap is `W`.

## Line budget

```
$ python3 sprint_count.py
   228  cronlens.py   (+2 for lines over 120 characters)
   228  TOTAL of 300: inside the limit
        1 test file(s) not counted
```

The tests, this README, the licence and the organiser's counter are not counted
by the rules. Every line of `cronlens.py` does work: there is no data file, no
generated table and nothing vendored.

## How AI tools were used

The code was written by an AI coding assistant (Instinct) working from a spec and
reviewing its own output against tests I asked for. Every decision in "The
decisions behind it" was made deliberately, not by default: the assistant
proposed shifting nonexistent times, that was rejected, and skipping was chosen
with a test to hold it. The tests were written before the `L` and `#` extensions
were added, and the extensions were built until those tests passed. The line
count above is the organiser's own counter, run in the repository, not an
estimate.

## Licence

MIT. See LICENSE.
