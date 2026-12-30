"""Sends email in the background, one at a time, so no page ever waits for a mail server.

    outbox.put(make, CODE)

`make` runs in the background and returns the message, or None if there's
nothing to send. Looking up an account in there means that how long a page
takes can't depend on whether the account exists.

If sending fails, the same message is tried again: a code for up to 5 minutes, a
notice for up to a day. Then it's given up, and `failed` is called with the
reason. Waiting emails are only in memory, never in the database, because they
can hold codes. So stopping the site drops them. It never waits for them: the
thread is a daemon, which ends with the process even in the middle of sending.

What an email says, and who it's for, is never logged.
"""

import heapq
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage

from . import email_sender

logger = logging.getLogger("security_hub.email")

# Seconds to wait before each new try.
CODE = (15, 60, 180)
NOTICE = (60, 5 * 60, 30 * 60, 2 * 3600, 6 * 3600, 12 * 3600)
MOST = 200  # waiting at once


@dataclass(order=True)
class _Job:
    due: float
    number: int
    make: Callable[[], EmailMessage | None] = field(compare=False, repr=False)
    waits: tuple[float, ...] = field(compare=False)
    failed: Callable[[str], None] | None = field(compare=False, repr=False)
    message: EmailMessage | None = field(default=None, compare=False, repr=False)


class Outbox:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._jobs: list[_Job] = []
        self._count = 0
        self._busy = False
        self._thread: threading.Thread | None = None

    def put(self, make: Callable[[], EmailMessage | None], waits: tuple[float, ...] = NOTICE,
            failed: Callable[[str], None] | None = None) -> bool:
        """Never waits. False if too many are waiting already, and then it's dropped."""
        with self._changed:
            if len(self._jobs) >= MOST:
                logger.error("An email was dropped: %s are waiting to be sent already.", MOST)
                return False
            self._count += 1
            heapq.heappush(self._jobs, _Job(time.monotonic(), self._count, make, waits, failed))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="security-hub-email", daemon=True)
                self._thread.start()
            self._changed.notify_all()
            return True

    def stop(self) -> None:
        """Drop what's waiting, and let the thread end. Doesn't wait for it."""
        with self._changed:
            left = len(self._jobs) + self._busy
            self._jobs.clear()
            self._thread, self._busy = None, False
            self._changed.notify_all()
        if left:
            logger.warning("Stopped before %s email%s could be sent.", left, "" if left == 1 else "s")

    def wait_until_idle(self, seconds: float) -> bool:
        """For tests: whether everything that's due now has been dealt with in time."""
        ends = time.monotonic() + seconds
        with self._changed:
            while self._busy or (self._jobs and self._jobs[0].due <= time.monotonic()):
                if (left := ends - time.monotonic()) <= 0:
                    return False
                self._changed.wait(min(left, 0.05))
            return True

    def _next(self) -> _Job | None:
        """Wait for the next job that's due. None once stopped."""
        with self._changed:
            while self._thread is threading.current_thread():
                wait = self._jobs[0].due - time.monotonic() if self._jobs else None
                if wait is not None and wait <= 0:
                    self._busy = True
                    return heapq.heappop(self._jobs)
                self._changed.wait(wait)
            return None

    def _run(self) -> None:
        while job := self._next():
            again = False
            try:
                again = self._try(job)
            except Exception as error:  # nothing may end this thread
                logger.error("Sending an email went wrong (%s).", type(error).__name__)
            with self._changed:
                if self._thread is threading.current_thread():
                    self._busy = False
                    if again:
                        job.due, job.waits = time.monotonic() + job.waits[0], job.waits[1:]
                        heapq.heappush(self._jobs, job)
                self._changed.notify_all()

    def _try(self, job: _Job) -> bool:
        """Whether to try again later."""
        try:
            if job.message is None:
                job.message = job.make()
            if job.message is None:
                return False
            _settings, sender = email_sender.current_sender()
            sender.send(job.message)
            return False
        except email_sender.SendFailed as error:
            problem, final = str(error), error.final
        except email_sender.EmailNotConfigured as error:
            problem, final = str(error), True
        except Exception as error:
            # Only the kind of error: its message could hold what the email says.
            problem, final = f"Something went wrong ({type(error).__name__}).", True
        if job.waits and not final:
            return True
        logger.warning("An email couldn't be sent, and won't be tried again. %s", problem)
        if job.failed:
            job.failed(problem)
        return False


outbox = Outbox()
