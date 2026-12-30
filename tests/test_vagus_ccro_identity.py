"""CC–RO regression: reception and return must preserve evidence and peer identity."""
import asyncio
import pytest
from sara.infra.vagus_bus import VagusNerveBus


def test_sync_event_history_isolated_from_producer_consumers_and_readers():
    bus = VagusNerveBus()
    payload = {"fruit": {"parents": ["foundation"], "state": "CANDIDATE"}}
    observations = []
    def mutate(event):
        event["payload"]["fruit"]["parents"].append("unverified")
        event["data"]["fruit"]["state"] = "PROMOTED"
        event["correlation_id"] = "changed"
    bus.subscribe("fruit.observed", mutate)
    bus.subscribe("fruit.observed", observations.append, target="matrix")
    published = bus.publish_sync("learning", "matrix", "fruit.observed", payload,
                                 message_id="fruit-1", correlation_id="cycle-1",
                                 causation_id="source-1", provenance="evidence-1")
    payload["fruit"]["state"] = "MODIFIED"
    published["payload"]["fruit"]["parents"].append("readback-mutation")
    replayed = bus.replay(event_type="fruit.observed", correlation_id="cycle-1")
    assert len(replayed) == 1
    replayed[0]["data"]["fruit"]["state"] = "MUTATED"
    retained = bus.get_history()[-1]
    for event in (observations[0], retained):
        assert event["correlation_id"] == "cycle-1"
        assert event["causation_id"] == "source-1"
        assert event["provenance"] == "evidence-1"
        assert event["data"] == event["payload"] == {"fruit": {"parents": ["foundation"], "state": "CANDIDATE"}}
    assert retained["id"] == "fruit-1"


@pytest.mark.parametrize("method", ["publish", "publish_async", "publish_legacy_async"])
def test_async_aliases_preserve_optional_defaults_and_peer_isolation(method):
    async def exercise():
        bus = VagusNerveBus()
        got = []
        async def modify(event):
            await asyncio.sleep(0)
            event["data"]["nested"]["label"] = "modified"
        bus.subscribe("learning.result", modify)
        bus.subscribe("learning.result", got.append, target="matrix")
        data = {"nested": {"label": "original"}}
        result = await getattr(bus, method)("learning", "matrix", "learning.result", data,
                                            correlation_id="cycle-2", message_id="result-2")
        assert result["trace_id"] is None
        data["nested"]["label"] = "producer-modified"
        result["data"]["nested"]["label"] = "return-modified"
        assert got[0]["data"]["nested"]["label"] == "original"
        assert bus.get_history()[0]["payload"]["nested"]["label"] == "original"
        assert bus.get_history()[0]["id"] == "result-2"
    asyncio.run(exercise())


def test_registry_snapshot_isolation():
    class Module:
        NAME = "learning"
        DEPENDENCIES = ("matrix",)
        CYCLE_PHASES = ("begin", "middle", "end")
    bus = VagusNerveBus()
    binding = bus.register_module(Module())
    binding["dependencies"].clear()
    readback = bus.module_bindings()
    readback["learning"]["phases"].clear()
    assert bus.module_bindings()["learning"]["dependencies"] == ["matrix"]
    assert bus.module_bindings()["learning"]["phases"] == ["begin", "middle", "end"]


def test_identity_audit_distinguishes_retry_collision_and_distinct_source():
    bus = VagusNerveBus()
    # Same logical identity, same content, including causal metadata: retry.
    kwargs = dict(message_id="shared", correlation_id="cycle-3", causation_id="parent")
    bus.publish_sync("learning", "matrix", "fruit.observed", {"count": 1}, **kwargs)
    bus.publish_sync("learning", "matrix", "fruit.observed", {"count": 1}, **kwargs)
    first = bus.audit_event_identity(limit=10)
    assert first["status"] == "REPETITION_OBSERVED"
    assert first["repeated_identity_count"] == 1
    assert first["conflicting_identity_count"] == 0
    # Same ID from another origin is a distinct event; altered content for the
    # same source + id is a conflict, not an exchangeable duplicate.
    bus.publish_sync("matrix", "learning", "fruit.observed", {"count": 2}, **kwargs)
    bus.publish_sync("learning", "matrix", "fruit.observed", {"count": 3}, **kwargs)
    report = bus.audit_event_identity(limit=10)
    assert report["status"] == "IDENTITY_CONFLICT_OBSERVED"
    assert report["examined_event_count"] == 4
    assert report["distinct_identity_count"] == 2
    assert report["conflicting_identity_count"] == 1
    assert report["conflicts"][0]["source"] == "urn:sara:module:learning"
    assert report["conflicts"][0]["id"] == "shared"
    assert len(bus.get_history()) == 4  # no loss of genealogy or auto-dedup
    assert report["delivery_guarantee"] == "NOT_ATTESTED"


def test_identity_audit_limited_window_is_not_global_clearance():
    bus = VagusNerveBus()
    bus.publish_sync("learning", "matrix", "fruit.observed", {}, message_id="a")
    bus.publish_sync("learning", "matrix", "fruit.observed", {}, message_id="b")
    report = bus.audit_event_identity(limit=1)
    assert report["status"] == "PARTIAL_NO_CONFLICT_OBSERVED"
    assert report["complete_history"] is False
    assert report["examined_event_count"] == 1
    assert report["history_event_count"] == 2
    assert bus.audit_event_identity(limit=2)["complete_history"] is True
    for invalid in (0, -1, 1025, True):
        with pytest.raises(ValueError):
            bus.audit_event_identity(limit=invalid)


def test_identity_audit_keeps_invalid_legacy_identity_and_non_json_unknown():
    bus = VagusNerveBus()
    # Legacy publish path accepted non-string message IDs; read-only audit must
    # expose this ambiguity without deleting the record or crashing.
    bus.publish_sync("learning", "matrix", "fruit.observed", {}, message_id=["invalid"])
    bus.publish_sync("learning", "matrix", "fruit.observed", {"nonfinite": float("nan")}, message_id="n")
    result = bus.audit_event_identity(limit=2)
    assert result["status"] == "CONTENT_INDETERMINATE"
    assert result["invalid_identity_count"] == 1
    assert result["indeterminate_identity_count"] == 1
    assert result["examined_event_count"] == 2
    assert len(bus.get_history()) == 2
