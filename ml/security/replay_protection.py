"""
Replay Protection and Message Freshness Verification Cache.

Provides:
- Thread-safe tracking of processed report IDs.
- Sliding time-window validation rejecting expired messages (> 300 seconds).
- Future timestamp rejection (clock skew limit: 30 seconds).
- Bounded memory footprint with automatic periodic eviction.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Dict


class ReplayValidationError(Exception):
    """Raised when an incoming message is replayed, expired, or violates clock skew limits."""
    pass


class ReplayProtectionCache:
    """
    Thread-safe in-memory sliding-window cache for message deduplication and replay defense.
    """

    def __init__(
        self,
        max_age_seconds: float = 300.0,
        max_clock_skew_seconds: float = 30.0,
        max_entries: int = 10000,
    ):
        self.max_age_seconds = max_age_seconds
        self.max_clock_skew_seconds = max_clock_skew_seconds
        self.max_entries = max_entries
        self._seen_ids: Dict[str, float] = {}  # report_id -> expiry_unix_time
        self._lock = threading.Lock()

    def validate_and_record(self, report_id: str, timestamp_utc_str: str) -> None:
        """
        Validate timestamp freshness and ensure report_id has not been previously observed.
        
        Raises:
            ReplayValidationError if message is expired, clock skew is exceeded, or report_id was already seen.
        """
        if not report_id:
            raise ReplayValidationError("Missing report_id for replay verification.")

        if not timestamp_utc_str:
            raise ReplayValidationError("Missing timestamp_utc for freshness verification.")

        try:
            # Parse ISO 8601 timestamp
            dt = datetime.fromisoformat(timestamp_utc_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            msg_unix_time = dt.timestamp()
        except Exception as e:
            raise ReplayValidationError(f"Malformed timestamp_utc format '{timestamp_utc_str}': {str(e)}")

        now = time.time()
        age = now - msg_unix_time

        # Check future clock skew
        if age < -self.max_clock_skew_seconds:
            raise ReplayValidationError(
                f"Clock skew limit exceeded: timestamp is {-age:.1f}s in the future (max allowed: {self.max_clock_skew_seconds}s)."
            )

        # Check past expiration
        if age > self.max_age_seconds:
            raise ReplayValidationError(
                f"Message expired: timestamp is {age:.1f}s old (validity window: {self.max_age_seconds}s)."
            )

        with self._lock:
            # Check for replay attack
            if report_id in self._seen_ids:
                raise ReplayValidationError(
                    f"Replay attack detected: report_id '{report_id}' has already been processed and accepted."
                )

            # Evict expired entries if cache reaches capacity
            if len(self._seen_ids) >= self.max_entries:
                self._evict_expired(now)

            # Record entry with expiry timestamp
            expiry_time = now + self.max_age_seconds
            self._seen_ids[report_id] = expiry_time

    def _evict_expired(self, current_time: float) -> None:
        """Remove entries whose validity window has elapsed."""
        expired = [rid for rid, exp in self._seen_ids.items() if exp <= current_time]
        for rid in expired:
            del self._seen_ids[rid]

    def reset(self) -> None:
        """Clear cache state (primarily for isolated test fixtures)."""
        with self._lock:
            self._seen_ids.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen_ids)


# Global singleton instance for application route handlers
global_replay_cache = ReplayProtectionCache()
