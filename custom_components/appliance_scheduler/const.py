"""Names and defaults."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "appliance_scheduler"
STORAGE_VERSION: Final = 1

CONF_NAME: Final = "name"
CONF_POWER: Final = "power"
CONF_PRICE: Final = "price"
CONF_START: Final = "start"
CONF_REMOTE: Final = "remote"
CONF_START_OPTION: Final = "start_option"
CONF_WAKE_OPTION: Final = "wake_option"
CONF_NOTIFY: Final = "notify"

DEFAULT_START_OPTION: Final = "start"
DEFAULT_WAKE_OPTION: Final = "wake_up"

UPDATE_INTERVAL: Final = timedelta(minutes=1)
HISTORY: Final = timedelta(days=90)  # read the first time
START_WAIT_S: Final = 90  # for the power to rise after a start
WAKE_WAIT_S: Final = 20
LEARN_DELAY_S: Final = 30  # after a run, for the recorder to write
RARE_AFTER: Final = timedelta(days=7)  # a program run only once is then hidden
DEFAULT_FINISH_HOUR: Final = 7

STATUS_LEARNING: Final = "learning"
STATUS_READY: Final = "ready"
STATUS_REMOTE_OFF: Final = "remote_off"
STATUS_NO_PLAN: Final = "no_plan"
STATUS_SCHEDULED: Final = "scheduled"
STATUS_STARTING: Final = "starting"
STATUS_RUNNING: Final = "running"
STATUS_FAILED: Final = "failed"
STATUSES: Final = [
    STATUS_LEARNING,
    STATUS_READY,
    STATUS_REMOTE_OFF,
    STATUS_NO_PLAN,
    STATUS_SCHEDULED,
    STATUS_STARTING,
    STATUS_RUNNING,
    STATUS_FAILED,
]
