# Appliance Scheduler

A Home Assistant integration that starts a **washing machine or tumble dryer**
at the minute when its program costs least, inside a time window you choose.

A washing machine uses most of its electricity in the 10 to 30 minutes when it
heats the water. With prices per 15 minutes it matters which quarters those
are, not only which hour it starts. This integration learns how much power each
program uses minute by minute and tries every start in the window against the
prices.

## What you need

- The appliance's **power** as a sensor, from a socket with a power meter.
- An **electricity price** sensor with the coming prices in the attributes
  `raw_today` and `raw_tomorrow` (Nord Pool style: `start`, `end`, `value`), and
  optionally `forecast`. Use the full price, with transfer and tax.
  [Electricity Cost](https://github.com/vanhanit/ha-electricity-cost) has one.
- Something that **starts** the appliance: a select, button, switch or script.
  With the LG ThinQ integration it is the select *Operation*.
- Optional: a binary sensor that is on when **remote start** is allowed, and a
  notify entity for the times when it could not start.

## Installation

HACS: add this repository as a custom repository (type *Integration*),
download it and restart. Then **Settings → Devices & services → Add integration
→ Appliance Scheduler**, once for each appliance.

## Daily use

1. Fill the machine, choose the program on it and switch on remote start.
2. Choose the same program in *Program*, and the window in *Earliest start* and
   *Finished by*. The planned start, its cost and what you save by waiting are
   shown at once.
3. Switch on *Start at the cheapest time*.

The switch goes off by itself when the machine has started. A window that has
passed moves to the next day.

## How it works

### Programs

Appliances rarely tell which program runs, so the programs are learned from the
power. The first time, 90 days of history are read; after that every run is
added when it has finished. Runs with similar length, energy and shape are one
program, and its profile is the mean of its newest eight runs.

- Name the chosen program with *Program name*. The attribute `programs` of
  *Program* tells how often and when each one ran.
- A program without a name that ran only once is hidden after a week.
- Programs that adapt to the load (LG's AI programs, for example) can show up as
  more than one. **Give them the same name and they are merged.**
- A run the scheduler started counts for the program you had chosen, unless it
  looks nothing like it.

### The plan

Every whole minute in the window is tried, and the cheapest is planned. It is
planned again when new prices come, until the machine starts. Where prices are
not published yet, the sensor's forecast is used if it has one; the attribute
`forecast` of *Planned start* tells. If all prices are missing, the machine
starts at the last moment that lets it finish in time.

### The start

The start counts as done when the power has been above 20 W for 20 seconds
within two minutes. A machine that is only switched on draws that much for a
moment, and does not count. If it has not started within 90 seconds, a select with the option `wake_up` gets that first and then a
second start. If that does not help either, the switch goes off, *Status* says
so and you are notified. You are also told if remote start goes off while a
start is planned, for example because somebody opened the door.

After a restart of Home Assistant the plan goes on. If there is no longer time
to finish inside the window, the machine is not started and you are notified.

### What the runs cost

Every finished run is logged for a year, with its measured power. Its cost is
worked out minute by minute from the prices of that time. If the price sensor
is from [Electricity Cost Tracker](https://github.com/vanhanit/ha-electricity-cost)
every quarter's full price is known, also from before the installation.
Otherwise the recorded mean price of each hour is used.

*Could have been saved* tells how much less the runs would have cost if each
had been moved at most the hours in *Move runs at most*, earlier or later:

- All runs are moved together, so it is a schedule you could have followed. Two
  runs of an appliance never overlap and keep their order, with 5 minutes in
  between to empty and fill it (less if there was less).
- With *Takes over from* set for the dryer, it never starts before the wash that
  ended last before it, and that wash never moves past it.
- One run can get a dearer time to make room for another. Its own figure is then
  negative, but the total is what counts.
- It is the best with all prices known afterwards. Prices of the next day come
  in the afternoon, so nobody could have reached it every time.
- With two appliances, one is improved at a time. The result is always possible,
  but a slightly better one may exist.

*Saved by the schedule* counts only the runs that the scheduler started. It
compares with the same run started when you turned the switch on, or at
*Earliest start* if that was later.

| Sensor | Attributes (not recorded) |
|---|---|
| Cost of the last run | `runs`: the newest 100, with cost, `extra`, `offset`, `saved` |
| Cost this month | `months`: the totals of each month |
| Could have been saved | `by_hours`: the totals for ± 1, 2, 3, 4, 6, 8 and 12 hours |
| Mean ideal move | `distance`: the mean without the sign (state: earlier is negative) |
| Saved by the schedule | `scheduled`: how many runs |

The action `appliance_scheduler.get_runs` returns all runs, and
`appliance_scheduler.fill_log` reads them again from the history, from a day you
choose. The first time, the last 90 days are read. A run with more than two
minutes of missing readings is not logged.

## Chart

*Planned start* has the attribute `timeline`: the price and the planned mean
power (W) for each price period in the window. It is not recorded.

## Development

```bash
pip install -r requirements_test.txt
ruff format --check . && ruff check . && mypy custom_components && pytest
```

`domain/` has no Home Assistant code: `runs.py` finds runs in power readings,
`programs.py` groups them, `planner.py` finds the start, `shifts.py` and
`report.py` work out what the runs could have cost.
