import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from math import ceil
from statistics import median
from threading import Barrier, BrokenBarrierError
from time import monotonic
from uuid import uuid4

from django.db import OperationalError, connection, connections
from django.utils import timezone

from apps.bookings.errors import BookingError
from apps.bookings.models import HOLD_DURATION, Booking, Hold, IdempotencyRecord
from apps.bookings.reservations import cancel_booking, confirm_booking
from apps.bookings.selectors import active_bookings, active_holds
from apps.bookings.services import create_hold
from apps.resources.models import Resource

from .fixtures import create_fixture, remove_fixture

logger = logging.getLogger(__name__)
SCENARIOS = ("last_slot", "double_confirmation", "expiration", "cancellation")
MAX_WORKERS = 8
RUN_SECONDS = 15
LAB_LOCK = 284_719_505
TIMEOUT_STATES = {"55P03", "57014", "25P03"}
BUSINESS_CODES = {"SLOT_UNAVAILABLE", "HOLD_EXPIRED"}


class LabDeadline(TimeoutError):
    pass


def is_db_timeout(exc):
    return (
        isinstance(exc, OperationalError)
        and getattr(exc.__cause__, "sqlstate", "") in TIMEOUT_STATES
    )


@contextmanager
def query_limits():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_setting('statement_timeout'), current_setting('lock_timeout')"
        )
        old_statement, old_lock = cursor.fetchone()
        cursor.execute(
            "SELECT set_config('statement_timeout', '2500ms', false),"
            " set_config('lock_timeout', '1500ms', false)"
        )
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, false),"
                " set_config('lock_timeout', %s, false)",
                [old_statement, old_lock],
            )


@contextmanager
def exclusive_run():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LAB_LOCK])
        if not cursor.fetchone()[0]:
            raise BookingError("LAB_BUSY", "Une exécution est déjà en cours.", 409)
    try:
        yield
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LAB_LOCK])
        except OperationalError:
            connection.close()
            raise


def clean_abandoned_fixtures():
    with query_limits(), exclusive_run():
        run_ids = list(
            Resource.objects.filter(lab_run_id__isnull=False).values_list("lab_run_id", flat=True)
        )
        for run_id in run_ids:
            remove_fixture(run_id)
        return len(run_ids)


@dataclass
class Attempt:
    participant: int
    operation: str
    outcome: str
    code: str
    start: float | None = None
    end: float | None = None

    def data(self, origin):
        return {
            "participant": self.participant,
            "operation": self.operation,
            "outcome": self.outcome,
            "code": self.code,
            "started_ms": None if self.start is None else round((self.start - origin) * 1000, 2),
            "duration_ms": None if self.end is None else round((self.end - self.start) * 1000, 2),
        }


def peak_overlap(attempts):
    edges = []
    for attempt in attempts:
        if attempt.end is not None and attempt.end > attempt.start:
            edges.extend(((attempt.start, 1), (attempt.end, -1)))
    active = peak = 0
    for _, delta in sorted(edges):
        active += delta
        peak = max(peak, active)
    return peak


def hold_slot(principal, slot_id):
    result = create_hold(principal, slot_id)
    return ("HOLD_CREATED" if result.created else "HOLD_REPLAYED"), result.hold


def confirm(principal, hold_id, key):
    booking, created = confirm_booking(principal, hold_id, key)
    return ("BOOKING_CREATED" if created else "BOOKING_REPLAYED"), booking


def cancel(principal, booking_id):
    return "BOOKING_CANCELLED", cancel_booking(principal, booking_id)


class Run:
    def __init__(self, run_id, scenario, participants):
        self.id = run_id
        self.scenario = scenario
        self.participants = participants
        self.origin = monotonic()
        self.deadline = self.origin + RUN_SECONDS
        self.attempts = []
        self.checks = []
        self.peak_workers = 0

    def measure(self, participant, operation, action):
        start = monotonic()
        if start >= self.deadline:
            return Attempt(participant, operation, "error", "LAB_TIMEOUT"), None

        def enforce_deadline(execute, sql, params, many, context):
            if monotonic() >= self.deadline:
                raise LabDeadline()
            return execute(sql, params, many, context)

        result = None
        try:
            with connection.execute_wrapper(enforce_deadline):
                code, result = action()
            outcome = "success"
        except BookingError as exc:
            code = exc.data["code"]
            outcome = "conflict" if code in BUSINESS_CODES else "error"
        except Exception as exc:
            code = (
                "LAB_TIMEOUT" if isinstance(exc, LabDeadline) or is_db_timeout(exc) else "LAB_ERROR"
            )
            outcome = "error"
            logger.warning("Lab %s attempt failed (%s)", self.id, type(exc).__name__)
        return Attempt(participant, operation, outcome, code, start, monotonic()), result

    def call(self, participant, operation, action):
        attempt, result = self.measure(participant, operation, action)
        self.attempts.append(attempt)
        return result

    def parallel(self, operation, actions):
        def worker(participant, action, barrier):
            try:
                with query_limits():
                    barrier.wait(timeout=max(0, self.deadline - monotonic()))
                    return self.measure(participant, operation, action)
            except Exception as exc:
                barrier.abort()
                timed_out = monotonic() >= self.deadline or is_db_timeout(exc)
                if not isinstance(exc, BrokenBarrierError):
                    logger.warning("Lab %s worker failed (%s)", self.id, type(exc).__name__)
                return Attempt(
                    participant, operation, "error", "LAB_TIMEOUT" if timed_out else "LAB_ERROR"
                ), None
            finally:
                connections.close_all()

        results = []
        with ThreadPoolExecutor(
            max_workers=MAX_WORKERS, thread_name_prefix="bookengine-lab"
        ) as executor:
            for offset in range(0, len(actions), MAX_WORKERS):
                if monotonic() >= self.deadline or any(
                    attempt.code == "LAB_TIMEOUT" for attempt in self.attempts
                ):
                    break
                wave = actions[offset : offset + MAX_WORKERS]
                # Stop waiting on an unready worker early enough to collect the partial trace.
                barrier = Barrier(len(wave))
                futures = [
                    executor.submit(worker, offset + index, action, barrier)
                    for index, action in enumerate(wave, start=1)
                ]
                observations = [future.result() for future in futures]
                rows = [attempt for attempt, _ in observations]
                ready = sum(attempt.start is not None for attempt in rows)
                self.peak_workers = max(self.peak_workers, ready)
                self.attempts.extend(rows)
                results.extend(
                    (attempt.participant, result)
                    for attempt, result in observations
                    if result is not None
                )
        return results

    def check(self, code, expected, measured):
        self.checks.append(
            {
                "code": code,
                "expected": expected,
                "measured": measured,
                "passed": expected == measured,
            }
        )

    def count_code(self, code):
        return sum(attempt.code == code for attempt in self.attempts)

    def last_slot(self, slot_id, principals):
        winners = self.parallel("hold", [lambda p=p: hold_slot(p, slot_id) for p in principals])
        if len(winners) == 1 and not self.timed_out:
            participant, hold = winners[0]
            self.call(
                participant,
                "confirm",
                lambda: confirm(principals[participant - 1], hold.pk, "winner"),
            )
        self.check("holds_created", 1, self.count_code("HOLD_CREATED"))
        self.check("slot_conflicts", self.participants - 1, self.count_code("SLOT_UNAVAILABLE"))

    def double_confirmation(self, slot_id, principal):
        hold = self.call(1, "hold", lambda: hold_slot(principal, slot_id))
        confirmations = []
        if hold is not None:

            def confirm_same_hold():
                return confirm(principal, hold.pk, "same-key")

            confirmations = self.parallel("confirm", [confirm_same_hold] * self.participants)
        self.check(
            "confirmation_replays", self.participants - 1, self.count_code("BOOKING_REPLAYED")
        )
        self.check(
            "distinct_references", 1, len({booking.reference for _, booking in confirmations})
        )
        keys = IdempotencyRecord.objects.filter(booking__slot_id=slot_id).count()
        self.check("idempotency_records", 1, keys)

    def expiration(self, slot_id, principals):
        first, second = principals
        old = self.call(1, "hold", lambda: hold_slot(first, slot_id))
        if old is not None and not self.timed_out:
            # Rebase just this fixture, preserving the five-minute database constraint.
            deadline = timezone.now()
            Hold.objects.filter(pk=old.pk, slot_id=slot_id).update(
                created_at=deadline - HOLD_DURATION, expires_at=deadline
            )
            replacement = self.call(2, "hold", lambda: hold_slot(second, slot_id))
            self.call(1, "confirm", lambda: confirm(first, old.pk, "expired"))
            if replacement is not None:
                self.call(2, "confirm", lambda: confirm(second, replacement.pk, "replacement"))
        self.check("holds_created", 2, self.count_code("HOLD_CREATED"))
        self.check("expired_confirmation_rejections", 1, self.count_code("HOLD_EXPIRED"))
        self.check(
            "expired_holds",
            1,
            Hold.objects.filter(slot_id=slot_id, status=Hold.Status.EXPIRED).count(),
        )

    def cancellation(self, slot_id, principals):
        first, second = principals
        old = self.call(1, "hold", lambda: hold_slot(first, slot_id))
        if old is not None:
            original = self.call(1, "confirm", lambda: confirm(first, old.pk, "original"))
            if original is not None:
                cancelled = self.call(1, "cancel", lambda: cancel(first, original.pk))
                if cancelled is not None:
                    replacement = self.call(2, "hold", lambda: hold_slot(second, slot_id))
                    if replacement is not None:
                        self.call(
                            2, "confirm", lambda: confirm(second, replacement.pk, "replacement")
                        )
        self.check("booking_history", 2, Booking.objects.filter(slot_id=slot_id).count())
        self.check(
            "cancelled_bookings",
            1,
            Booking.objects.filter(slot_id=slot_id, status=Booking.Status.CANCELLED).count(),
        )

    @property
    def timed_out(self):
        return monotonic() >= self.deadline or any(
            row.code == "LAB_TIMEOUT" for row in self.attempts
        )

    def report(self, slot_id):
        bookings = active_bookings().filter(slot_id=slot_id).count()
        holds = active_holds(timezone.now()).filter(slot_id=slot_id).count()
        created = 2 if self.scenario == "cancellation" else 1
        self.check("bookings_created", created, self.count_code("BOOKING_CREATED"))
        self.check("active_bookings", 1, bookings)
        self.check("active_holds", 0, holds)
        timed_out = self.timed_out
        attempts = sorted(
            self.attempts, key=lambda row: row.start if row.start is not None else float("inf")
        )
        durations = sorted((row.end - row.start) * 1000 for row in attempts if row.end is not None)
        counts = {
            outcome: sum(row.outcome == outcome for row in attempts)
            for outcome in ("success", "conflict", "error")
        }
        completed = {
            "last_slot": self.participants + 1,
            "double_confirmation": self.participants + 1,
            "expiration": 4,
            "cancellation": 5,
        }[self.scenario]
        self.check("requests", completed, len(durations))
        return {
            "id": self.id,
            "scenario": self.scenario,
            "status": "timeout"
            if timed_out
            else (
                "passed"
                if not counts["error"] and all(check["passed"] for check in self.checks)
                else "failed"
            ),
            "participants": self.participants,
            "request_count": len(durations),
            "peak_concurrency": peak_overlap(attempts),
            "max_wave_size": max(self.peak_workers, int(bool(durations))),
            "active_allocations": bookings + holds,
            "elapsed_ms": round((monotonic() - self.origin) * 1000, 2),
            "p50_ms": round(median(durations), 2) if durations else None,
            "p95_ms": round(durations[ceil(0.95 * len(durations)) - 1], 2) if durations else None,
            "counts": counts,
            "checks": self.checks,
            "attempts": [row.data(self.origin) for row in attempts],
        }


def run_scenario(scenario, participants):
    with query_limits(), exclusive_run():
        run_id = uuid4()
        identities = {
            "last_slot": participants,
            "double_confirmation": 1,
            "expiration": 2,
            "cancellation": 2,
        }
        slot_id, principals = create_fixture(run_id, identities[scenario])
        run = Run(
            run_id,
            scenario,
            participants if scenario in {"last_slot", "double_confirmation"} else 2,
        )
        try:
            if scenario == "last_slot":
                run.last_slot(slot_id, principals)
            elif scenario == "double_confirmation":
                run.double_confirmation(slot_id, principals[0])
            elif scenario == "expiration":
                run.expiration(slot_id, principals)
            else:
                run.cancellation(slot_id, principals)
            return run.report(slot_id)
        finally:
            remove_fixture(run_id)
