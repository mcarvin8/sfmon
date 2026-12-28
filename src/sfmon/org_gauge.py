"""OrgAwareGauge: drop-in Prometheus-compatible gauge that auto-injects an 'org' label.

Each OrgAwareGauge keeps its current series in an in-process dict of
{label-key: value}. That dict is exactly what .labels(...).set()/.inc() write
into and what .clear() empties (for the current org only). One
prometheus_client collector, registered on the default REGISTRY that
metrics_server.py serves on /metrics, reads every gauge's dict on each scrape,
so a scrape shows exactly the series the gauges hold now: a series a
collector cleared is gone, and nothing about past label values is kept.

Atomic job runs: collectors clear() a gauge and then set() its new series.
If a scrape landed between the two it would see the org with no series. So
the scheduler wraps each job run in gauge_transaction(): inside it, clear(),
set(), inc() and replace_org() write to a per-run staging area, and when the
run ends each gauge applies its staged changes under the same lock a scrape
reads with. A scrape sees the org's old series or its new ones, never a
half-updated set. Outside a transaction (tests, direct calls) writes go
straight to the gauge as before.

The org value comes from a per-job contextvar (set by the scheduler via
set_current_org() before each job runs), falling back to the ORG_NAME
environment variable when no contextvar has been set (e.g. single-org mode,
or direct calls outside the scheduler such as tests).

Series cap: a gauge keeps at most MAX_SERIES_PER_GAUGE series per org
(default 10,000; 0 turns the cap off). A write that would add a series past
the cap is dropped and logged, so a label that unexpectedly holds unbounded
values can't flood Prometheus. Updates to series the gauge already holds are
never dropped.
"""

import math
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar

from prometheus_client import REGISTRY
from prometheus_client.metrics_core import GaugeMetricFamily

from .logger import logger

DEFAULT_MAX_SERIES_PER_GAUGE = 10_000

_current_org: ContextVar = ContextVar("current_org", default=None)

# {gauge: _Staged} for the job run in this context; None outside a run.
_transaction: ContextVar = ContextVar("gauge_transaction", default=None)

# Every OrgAwareGauge created in this process, in creation order.
_gauges = []
_gauges_lock = threading.Lock()


class _GaugeCollector:
    """Serves every OrgAwareGauge's current series to prometheus_client."""

    def describe(self):
        # Nothing to check at registration; names are checked by the tests.
        return []

    def collect(self):
        with _gauges_lock:
            gauges = list(_gauges)
        for gauge in gauges:
            series = gauge._snapshot()
            # A gauge with no series isn't listed at all, and a NaN or infinite
            # value is left out, as /metrics has always done.
            series = [(key, value) for key, value in series if math.isfinite(value)]
            if not series:
                continue
            family = GaugeMetricFamily(gauge.name, gauge.documentation)
            for key, value in series:
                family.add_sample(gauge.name, dict(key), value)
            yield family


REGISTRY.register(_GaugeCollector())


def set_current_org(org_name):
    """Set the org label used by every OrgAwareGauge for the current job run.

    Called once per job invocation by the scheduler before it calls into a
    collector, so collectors themselves never need to know which org they're
    running against.
    """
    _current_org.set(org_name)


def get_current_org():
    """Return the org for the current job run (contextvar, falling back to
    ORG_NAME) — same lookup OrgAwareGauge uses to label metrics, exposed for
    non-gauge call sites like slack_notify that need to key/tag by org too."""
    org = _current_org.get()
    return org if org is not None else os.getenv("ORG_NAME", "")


class _Staged:
    """One gauge's pending changes for one job run."""

    __slots__ = ("cleared_orgs", "values")

    def __init__(self):
        self.cleared_orgs = set()
        self.values = {}


@contextmanager
def gauge_transaction():
    """Stage every gauge write made in this context, then apply each gauge's
    changes atomically when the block exits.

    Changes are applied even if the block raises, matching the behavior
    without a transaction, where writes made before an exception stay.
    Nested calls join the outer transaction.
    """
    if _transaction.get() is not None:
        yield
        return
    staged = {}
    token = _transaction.set(staged)
    try:
        yield
    finally:
        _transaction.reset(token)
        for gauge, changes in staged.items():
            gauge._apply(changes)


def _org_of(key):
    return dict(key).get("org")


def max_series_per_gauge():
    """Series one gauge may hold per org (MAX_SERIES_PER_GAUGE), or None for no cap."""
    raw = os.getenv("MAX_SERIES_PER_GAUGE", "").strip()
    if not raw:
        return DEFAULT_MAX_SERIES_PER_GAUGE
    try:
        cap = int(raw)
    except ValueError:
        logger.warning(
            "MAX_SERIES_PER_GAUGE must be a whole number; using %d", DEFAULT_MAX_SERIES_PER_GAUGE
        )
        return DEFAULT_MAX_SERIES_PER_GAUGE
    return cap if cap > 0 else None


def _log_dropped(gauge, dropped, cap):
    for org, count in sorted(dropped.items()):
        logger.error(
            "Gauge %s reached %d series for org '%s' and dropped %d new series. One of its "
            "labels probably holds unbounded values (an ID, timestamp, count or free text). "
            "Set MAX_SERIES_PER_GAUGE to change the limit.",
            gauge.name,
            cap,
            org,
            count,
        )


class _Child:
    """Bound label-values handle returned by OrgAwareGauge.labels(...)."""

    __slots__ = ("_gauge", "_key")

    def __init__(self, gauge, key):
        self._gauge = gauge
        self._key = key

    def set(self, value):
        staged = self._gauge._staged()
        if staged is not None:
            staged.values[self._key] = float(value)
            return
        self._gauge._write_direct(self._key, lambda current: float(value))

    def inc(self, amount=1):
        staged = self._gauge._staged()
        if staged is not None:
            if self._key in staged.values:
                current = staged.values[self._key]
            elif _org_of(self._key) in staged.cleared_orgs:
                current = 0.0
            else:
                with self._gauge._lock:
                    current = self._gauge._values.get(self._key, 0.0)
            staged.values[self._key] = current + amount
            return
        self._gauge._write_direct(self._key, lambda current: current + amount)


class OrgAwareGauge:
    """Gauge with an 'org' label auto-appended and auto-injected.

    Usage is identical to prometheus_client.Gauge — the 'org' label is
    appended automatically to the label list and injected on every .labels()
    call. For gauges that previously had no labels, .set() is forwarded
    through .labels(org=...).set() so existing call sites need no changes.
    """

    def __init__(self, name, documentation, labelnames=None):
        self.name = name
        self.documentation = documentation
        self._original_labelnames = list(labelnames or [])
        self._values = {}
        self._lock = threading.Lock()
        with _gauges_lock:
            _gauges.append(self)

    def _snapshot(self):
        """[(label-key, value)] for every series this gauge holds now."""
        with self._lock:
            return list(self._values.items())

    def _org(self):
        return get_current_org()

    def _staged(self):
        """This gauge's staging area in the current transaction, or None."""
        transaction = _transaction.get()
        if transaction is None:
            return None
        if self not in transaction:
            transaction[self] = _Staged()
        return transaction[self]

    def _apply(self, changes):
        cap = max_series_per_gauge()
        with self._lock:
            if changes.cleared_orgs:
                for key in [k for k in self._values if _org_of(k) in changes.cleared_orgs]:
                    del self._values[key]
            dropped = self._admit(changes.values, cap)
        if dropped:
            _log_dropped(self, dropped, cap)

    def _admit(self, values, cap):
        """Write values into the gauge, skipping new series past the cap.

        Call with self._lock held. Returns {org: number of series dropped}.
        """
        if cap is None or all(key in self._values for key in values):
            self._values.update(values)
            return {}
        counts = {}
        for key in self._values:
            org = _org_of(key)
            counts[org] = counts.get(org, 0) + 1
        dropped = {}
        for key, value in values.items():
            if key not in self._values:
                org = _org_of(key)
                if counts.get(org, 0) >= cap:
                    dropped[org] = dropped.get(org, 0) + 1
                    continue
                counts[org] = counts.get(org, 0) + 1
            self._values[key] = value
        return dropped

    def _write_direct(self, key, update):
        """Set one series outside a transaction, applying the series cap."""
        cap = max_series_per_gauge()
        with self._lock:
            value = update(self._values.get(key, 0.0))
            dropped = self._admit({key: value}, cap)
        if dropped:
            _log_dropped(self, dropped, cap)

    def labels(self, *args, **kwargs):
        if args:
            for label_name, value in zip(self._original_labelnames, args, strict=False):
                kwargs[label_name] = value
        kwargs.setdefault("org", self._org())
        key = tuple(sorted((k, str(v)) for k, v in kwargs.items()))
        return _Child(self, key)

    def set(self, value):
        """Forward .set() to the org-labelled child for previously-unlabeled gauges."""
        return self.labels().set(value)

    def clear(self, org=None):
        """Remove the current org's series (or the given org's).

        Collectors call clear() at the start of a run to drop series that no
        longer exist. Scoping it to one org means that in fleet mode, one
        org's run never wipes the series every other org last reported.
        """
        self.replace_org([], org=org)

    def clear_all(self):
        """Remove every org's series. For tests and resets, not collectors."""
        with self._lock:
            self._values.clear()

    def replace_org(self, values, org=None):
        """Atomically replace one org's series, leaving other orgs' untouched.

        values: iterable of (labels_dict, value). The 'org' label is injected.
        Unlike clear() followed by set(), a scrape never sees the org's series
        missing mid-update, and in fleet mode one org's run never wipes
        another org's series.
        """
        org = self._org() if org is None else org
        new = {}
        for labels, value in values:
            key = tuple(sorted((k, str(v)) for k, v in {**labels, "org": org}.items()))
            new[key] = float(value)
        staged = self._staged()
        if staged is not None:
            staged.cleared_orgs.add(org)
            staged.values = {k: v for k, v in staged.values.items() if _org_of(k) != org}
            staged.values.update(new)
            return
        changes = _Staged()
        changes.cleared_orgs.add(org)
        changes.values = new
        self._apply(changes)
