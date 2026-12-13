"""A backend pause is evidence about the backend, not about one bad target.

Only failures on distinct targets (within a short window, with no success in
between) may pause a backend for an action that takes a target; NEED_SETUP and
targetless actions still pause at once. A paused backend must be visible in the
envelope so callers can tell a real timeout from a skipped call.
"""

from unittest.mock import Mock

from agent_reach.channels.base import Action, Channel, Param
from agent_reach.runtime import state
from agent_reach.runtime.dispatch import run_action
from agent_reach.runtime.result import NEED_SETUP, TIMEOUT, ReachError


class TargetChannel(Channel):
    name = "fixture"
    level = "default"
    actions = (
        Action("read", "read", (Param("target", "target"),), (("native", "_native"),)),
        Action("hot", "hot", (Param("limit", "limit", required=False, type=int, default=10),),
               (("native", "_native"),)),
    )

    def can_handle(self, url):
        return False

    def _native(self, **kwargs):
        return [{"title": "result"}]


def _always_fails(code):
    def fail(**kwargs):
        raise ReachError(code, "backend failed")

    return fail


def test_timeout_on_one_target_does_not_pause_another_target():
    ch = TargetChannel()
    ch._native = Mock(side_effect=[
        ReachError(TIMEOUT, "slow video"),
        [{"title": "other video"}],
    ])

    failed = run_action(ch, "read", {"target": "slow-video"})
    assert failed["error"]["code"] == TIMEOUT
    evidence = state.load()["backend_failures"]["fixture"]["read"]["native"]
    assert set(evidence) == {"code", "at", "fingerprint", "targets"}
    assert evidence["code"] == TIMEOUT
    assert len(evidence["targets"]) == 1
    # Evidence is a short stable hash, never the target itself.
    assert "slow-video" not in str(evidence)

    succeeded = run_action(ch, "read", {"target": "other-video"})
    assert succeeded["ok"] is True
    assert succeeded["backend"] == "native"
    assert ch._native.call_count == 2


def test_paused_envelope_is_distinguishable_from_a_real_timeout():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    real = run_action(ch, "read", {"target": "fail-1"})
    assert real["error"]["code"] == TIMEOUT
    assert "paused" not in real["error"]
    assert "retry_after_seconds" not in real["error"]

    for target in ("fail-2", "fail-3"):
        assert run_action(ch, "read", {"target": target})["error"]["code"] == TIMEOUT
    calls_before = ch._native.call_count

    paused = run_action(ch, "read", {"target": "fail-4"})
    assert paused["ok"] is False
    assert paused["error"]["code"] == TIMEOUT
    assert paused["error"]["paused"] is True
    retry_after = paused["error"]["retry_after_seconds"]
    assert isinstance(retry_after, int) and retry_after > 0
    assert paused["meta"]["attempts"][0]["skipped"] is True
    assert ch._native.call_count == calls_before


def test_three_distinct_targets_pause_the_fourth():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    for target in ("t1", "t2", "t3"):
        attempt = run_action(ch, "read", {"target": target})["meta"]["attempts"][0]
        assert not attempt.get("skipped")
    assert ch._native.call_count == 3

    fourth = run_action(ch, "read", {"target": "t4"})
    assert fourth["meta"]["attempts"][0]["skipped"] is True
    assert fourth["error"]["paused"] is True
    assert ch._native.call_count == 3


def test_same_target_repeated_does_not_pause():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    for _ in range(3):
        attempt = run_action(ch, "read", {"target": "same"})["meta"]["attempts"][0]
        assert not attempt.get("skipped")
    evidence = state.load()["backend_failures"]["fixture"]["read"]["native"]
    assert len(evidence["targets"]) == 1

    attempt = run_action(ch, "read", {"target": "another"})["meta"]["attempts"][0]
    assert not attempt.get("skipped")
    assert ch._native.call_count == 4


def test_success_between_failures_resets_the_evidence_count():
    ch = TargetChannel()

    def backend(**kwargs):
        if kwargs["target"].startswith("fail"):
            raise ReachError(TIMEOUT, "slow video")
        return [{"title": "ok"}]

    ch._native = Mock(side_effect=backend)
    for target in ("fail-1", "fail-2"):
        run_action(ch, "read", {"target": target})
    assert run_action(ch, "read", {"target": "ok-1"})["ok"] is True
    assert "native" not in state.load().get("backend_failures", {}).get("fixture", {}).get("read", {})

    for target in ("fail-3", "fail-4"):
        assert not run_action(ch, "read", {"target": target})["meta"]["attempts"][0].get("skipped")
    # fail-5 is the third distinct target since the success and pauses the backend.
    assert not run_action(ch, "read", {"target": "fail-5"})["meta"]["attempts"][0].get("skipped")
    assert run_action(ch, "read", {"target": "fail-6"})["meta"]["attempts"][0]["skipped"] is True


def test_stale_evidence_is_discarded_before_pausing():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    for target in ("old-1", "old-2"):
        run_action(ch, "read", {"target": target})
    state.mutate(lambda data: data["backend_failures"]["fixture"]["read"]["native"].__setitem__(
        "at", "2020-01-01T00:00:00Z"))

    for target in ("fresh-1", "fresh-2", "fresh-3"):
        assert not run_action(ch, "read", {"target": target})["meta"]["attempts"][0].get("skipped")
    assert run_action(ch, "read", {"target": "fresh-4"})["meta"]["attempts"][0]["skipped"] is True
    assert ch._native.call_count == 5


def test_evidence_window_starts_at_the_first_failure(monkeypatch):
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))
    clock = {"seconds": 0.0}

    monkeypatch.setattr(state, "now", lambda: f"t{clock['seconds']}")
    monkeypatch.setattr(state, "age_seconds",
                        lambda iso: clock["seconds"] - float(iso[1:]) if isinstance(iso, str) else float("inf"))

    def fail_at(seconds, target):
        clock["seconds"] = seconds
        return run_action(ch, "read", {"target": target})

    # A at t=0 and B at t=250 both count; C at t=500 is 500s after A, so the
    # chain is stale. Buggy code would refresh `at` on B and pause at C.
    assert not fail_at(0, "A")["meta"]["attempts"][0].get("skipped")
    assert not fail_at(250, "B")["meta"]["attempts"][0].get("skipped")
    c = fail_at(500, "C")
    assert not c["meta"]["attempts"][0].get("skipped")
    assert "paused" not in c["error"]
    saved = state.load()
    assert saved["backend_failures"]["fixture"]["read"]["native"]["at"] == "t500"
    assert "native" not in saved.get("backend_health", {}).get("fixture", {}).get("read", {})
    assert ch._native.call_count == 3

    # D and E complete a fresh chain from t=500; E earns the pause and moves the
    # evidence window to the pause time so a half-open retry gets a full window.
    assert not fail_at(501, "D")["meta"]["attempts"][0].get("skipped")
    assert not fail_at(502, "E")["meta"]["attempts"][0].get("skipped")
    saved = state.load()
    assert saved["backend_health"]["fixture"]["read"]["native"]["at"] == "t502"
    assert saved["backend_failures"]["fixture"]["read"]["native"]["at"] == "t502"

    f = fail_at(503, "F")
    assert f["meta"]["attempts"][0]["skipped"] is True
    assert f["error"]["paused"] is True
    assert ch._native.call_count == 5


def test_need_setup_pauses_immediately():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(NEED_SETUP))

    assert run_action(ch, "read", {"target": "t1"})["error"]["code"] == NEED_SETUP
    second = run_action(ch, "read", {"target": "t2"})
    assert second["error"]["code"] == NEED_SETUP
    assert second["error"]["paused"] is True
    assert second["meta"]["attempts"][0]["skipped"] is True
    assert ch._native.call_count == 1
    assert state.load()["backend_health"]["fixture"]["read"]["native"]["code"] == NEED_SETUP


def test_action_without_required_params_pauses_immediately():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    assert run_action(ch, "hot", {"limit": 2})["error"]["code"] == TIMEOUT
    second = run_action(ch, "hot", {"limit": 3})
    assert second["error"]["paused"] is True
    assert second["meta"]["attempts"][0]["skipped"] is True
    assert ch._native.call_count == 1


def test_success_clears_pause_and_evidence():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    for target in ("t1", "t2", "t3"):
        run_action(ch, "read", {"target": target})
    assert run_action(ch, "read", {"target": "t4"})["meta"]["attempts"][0]["skipped"] is True

    ch._native = Mock(return_value=[{"title": "recovered"}])
    recovered = run_action(ch, "read", {"target": "t5"}, only_backend="native")
    assert recovered["ok"] is True
    saved = state.load()
    assert "native" not in saved.get("backend_health", {}).get("fixture", {}).get("read", {})
    assert "native" not in saved.get("backend_failures", {}).get("fixture", {}).get("read", {})

    ch._native = Mock(return_value=[{"title": "ok"}])
    assert run_action(ch, "read", {"target": "t6"})["ok"] is True
    assert ch._native.call_count == 1


def test_first_real_failure_after_expiry_rearms_the_pause_immediately():
    ch = TargetChannel()
    ch._native = Mock(side_effect=_always_fails(TIMEOUT))

    for target in ("t1", "t2", "t3"):
        assert not run_action(ch, "read", {"target": target})["meta"]["attempts"][0].get("skipped")
    assert ch._native.call_count == 3

    fourth = run_action(ch, "read", {"target": "t4"})
    assert fourth["meta"]["attempts"][0]["skipped"] is True
    assert fourth["error"]["paused"] is True

    # Half-open: only the pause TTL expires; the retained evidence stays fresh.
    def age_pause(saved):
        saved["backend_health"]["fixture"]["read"]["native"]["at"] = "2020-01-01T00:00:00Z"

    state.mutate(age_pause)
    evidence_at = state.load()["backend_failures"]["fixture"]["read"]["native"]["at"]
    assert evidence_at != "2020-01-01T00:00:00Z"
    calls_before = ch._native.call_count

    fifth = run_action(ch, "read", {"target": "t5"})
    assert "skipped" not in fifth["meta"]["attempts"][0]
    assert "paused" not in fifth["error"]
    assert ch._native.call_count == calls_before + 1

    sixth = run_action(ch, "read", {"target": "t6"})
    assert sixth["meta"]["attempts"][0]["skipped"] is True
    assert sixth["error"]["paused"] is True
    assert ch._native.call_count == calls_before + 1
