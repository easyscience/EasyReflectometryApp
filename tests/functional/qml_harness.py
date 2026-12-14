"""Shared by the QML harness tests, which run the real QML in a subprocess.

`harness_environment` is for the test that starts the subprocess; `settle` is imported by the
harness script inside it (this folder is on its PYTHONPATH).
"""

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

#: How often `settle` looks at the window.
POLL_MS = 50
#: How long an observation must stay unchanged to count as settled. Longer than any deferred
#: work of the charts (their 75 ms axis fit, Qt.callLater), with a margin for slow machines.
QUIET_MS = 250
#: Give up waiting after this long and go on with the last observation; the test's assertions
#: then report whatever is wrong.
LIMIT_MS = 15_000


def harness_environment() -> dict:
    """The environment for a harness subprocess: offscreen, software rendering, `settle` importable."""
    environment = dict(os.environ)
    environment.setdefault('QT_QPA_PLATFORM', 'offscreen')
    environment.setdefault('QT_QUICK_BACKEND', 'software')
    environment['PYTHONPATH'] = os.pathsep.join(filter(None, [str(HERE), environment.get('PYTHONPATH')]))
    return environment


def settle(observe, then, *, quiet_ms: int = QUIET_MS, limit_ms: int = LIMIT_MS) -> None:
    """Call `then(observation)` once `observe()` has returned the same for `quiet_ms`.

    Waits on the window, not on the clock: after an action, the event loop keeps running
    (deferred work, redraws) while `observe` is polled, and the harness goes on as soon as
    nothing changes any more. `observe` must have no lasting side effects.
    """
    from PySide6.QtCore import QTimer

    start = time.monotonic()
    last = {'key': None, 'since': start}

    def poll():
        observation = observe()
        key = json.dumps(observation, sort_keys=True, default=repr)
        now = time.monotonic()
        if key != last['key']:
            last['key'], last['since'] = key, now
        if (now - last['since']) * 1000 >= quiet_ms:
            then(observation)
        elif (now - start) * 1000 >= limit_ms:
            print(f'HARNESS: not settled after {limit_ms} ms', file=sys.stderr, flush=True)
            then(observation)
        else:
            QTimer.singleShot(POLL_MS, poll)

    QTimer.singleShot(POLL_MS, poll)
