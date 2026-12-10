from collections.abc import Callable
from math import ceil
from threading import Lock
from time import monotonic


class LoginThrottle:
    def __init__(
        self, max_attempts: int, lockout_seconds: float, clock: Callable[[], float] = monotonic
    ) -> None:
        self._max_attempts = max_attempts
        self._lockout_seconds = lockout_seconds
        self._clock = clock
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = Lock()

    @staticmethod
    def key_for(email: str) -> str:
        return email.strip().lower()

    def retry_after(self, key: str) -> int:
        with self._lock:
            remaining = self._locked_until.get(key, 0.0) - self._clock()
            if remaining <= 0:
                self._locked_until.pop(key, None)
                return 0
            return max(1, ceil(remaining))

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            window_start = now - self._lockout_seconds
            attempts = [moment for moment in self._failures.get(key, []) if moment > window_start]
            attempts.append(now)
            if len(attempts) >= self._max_attempts:
                self._locked_until[key] = now + self._lockout_seconds
                attempts = []
            self._failures[key] = attempts

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
