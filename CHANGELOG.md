# Changelog

## 0.2.1

- An appliance that is only switched on no longer counts as running. The short peak in power when it wakes up blocked the scheduling with "already running", and could pass for a successful start. The power now has to be above 20 W for 20 seconds within two minutes.
- The time an appliance waits with a lit display before it starts is no longer learned as a part of the program.

## 0.2.0

- Every run is logged with what it cost, also those in the history.
- New sensors: cost of the last run and of this month, what could have been saved by moving the runs a few hours, the mean ideal move, and what the schedule has saved.
- *Move runs at most* sets how far the runs may be moved in that calculation.
- New setting *Takes over from*, for a dryer: the washing machine it takes the laundry from.
- New actions: `get_runs` and `fill_log`.

## 0.1.1

- Programs that ran only once, more than a week ago, are hidden unless they have a name.
- *Program* has the attribute `programs`: how often and when each one ran.
- An appliance that does not run is woken and started again after 90 seconds instead of four minutes.

## 0.1.0

- First version: learns the programs of an appliance from its measured power, finds the start inside a time window that costs least, and starts it.
