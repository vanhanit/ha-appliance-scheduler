# Changelog

## 0.1.1

- Programs that ran only once, more than a week ago, are hidden unless they have a name.
- *Program* has the attribute `programs`: how often and when each one ran.
- An appliance that does not run is woken and started again after 90 seconds instead of four minutes.

## 0.1.0

- First version: learns the programs of an appliance from its measured power, finds the start inside a time window that costs least, and starts it.
