"""Fixed, trusted local archive pilot; never a verifier of remote HMAC after key expiry."""
import hashlib
import json

SOURCE_COMMIT = "39ad6a7da4e0078c55f4161d3db9c9e8aefdd28f"
SOURCE_BLOB = "a7d923b6a52811480c537e1d5441f0b1f5cc171b"
SOURCE_PATH = "docs/progress/2026-12-31-0008/matrix-attribute-observation.json"
PROJECTION_SHA = "dfb60215ff1f381636558c5b089a3c7216377510d54c3ba4136b6c5e96f01c12"
FACT_SHA = "1782af23a8ebf5de26b7fb268e742b9643b32d83d7e5f8a7ee6fd28109b7525c"
REVIEW_ID = "PAIR-REVIEW:2b90a491bdab32f8a9bbdea916a7a99d26d096fa7f6ae29df6b0c3b5a557f811"
HEADS = {"CCRO":"edfb330660d59cb889e7d9502ac50c856e478c2a",
         "N01":"0adc333fc2768930104024f51505507447337ab8",
         "N07":"1cb0191d416b060494e9ffb17a807b53b2d8c88d",
         "SARA_transport_source_only":"9c251a5b177b7e7babd90a38a4dcba8a56e6e22b"}
PREFIX = "ccro:matrix-pair-review:"
LIMIT = 64

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,
                                     allow_nan=False,separators=(",",":")).encode()).hexdigest()

def derive(archive):
    """Archive integrity + exact source attestation. No runtime key or permission."""
    if type(archive) is not bytes or not 0 < len(archive) <= 32768:
        raise ValueError("PAIR_ARCHIVE_BOUND")
    # Exact source Git blob binding; additionally verify SHA-256 content commitments below.
    blob = hashlib.sha1(b"blob "+str(len(archive)).encode()+b"\0"+archive).hexdigest()
    if blob != SOURCE_BLOB:
        raise ValueError("PAIR_ARCHIVE_SOURCE_MISMATCH")
    projection_event,retirement,loopback = json.loads(archive)
    projection = projection_event["projection"]
    receipt = loopback["authenticated_owner_receipt"]
    context = receipt["matrix_context_review"]
    if not (projection_event["scope"] == "MATRIX_OBSERVED_ATTRIBUTE_PROJECTION"
            and projection["projection_sha256"] == PROJECTION_SHA
            and digest({k:v for k,v in projection.items() if k!="projection_sha256"}) == PROJECTION_SHA
            and retirement["review_id"] == REVIEW_ID == projection["source_record_id"]
            and retirement["owner_fact_sha256"] == FACT_SHA == digest(receipt)
            and retirement["prefix_preserved"] is True and retirement["reopened"] is True
            and retirement["withdrawal_enforced"] is True and retirement["sara_persisted"] is False
            and loopback["heads"] == HEADS and loopback["SARA_service_used"] is False
            and loopback["pair_replay_rejected"] is True and loopback["wrong_pair_rejected"] is True
            and loopback["native_effect"] == projection["joint_native_effect"] == context["native_effect"] == "NOT_EXECUTED"
            and loopback["learning_steps_before"] == loopback["learning_steps_after"] == 0
            and context["machine_before_sha256"] == context["machine_after_sha256"]
            and context["training_authorized"] is projection["training_authorized"] is False
            and projection["canonical_attributes_added"] is projection["new_sandhi_registered"] is False
            and projection["individual_fplr_promotion"] is False
            and projection["pair_repair_plan_sha256"] == context["context"]["pair_repair_plan_sha256"]):
        raise ValueError("PAIR_ARCHIVE_SCOPE_MISMATCH")
    record={"schema":"ccro.matrix.learning-pair-review-memory/1","version":1,
            "source":{"repository":"divibisoul/campo-da-compreensao-regra-de-ouro",
                      "commit":SOURCE_COMMIT,"blob":SOURCE_BLOB,"path":SOURCE_PATH,
                      "archive_sha256":hashlib.sha256(archive).hexdigest(),
                      "ci_run_id":52891297836,"ci_job_id":163743667960,"tested_heads":HEADS},
            "review_id":REVIEW_ID,"projection_sha256":PROJECTION_SHA,
            "source_factual_sha256":FACT_SHA,"source_record_sha256":projection["source_record_sha256"],
            "pair_ref":context["context"]["pair_ref"],"prior_local_fruit_id":projection["prior_local_fruit_id"],
            "observed_projection":projection,"identities_preserved":True,
            "scope":"RETIRED_HISTORICAL_SOURCE_ATTESTATION_ONLY",
            "source_authenticated_during_test":True,"independent_hmac_reverification":False,
            "source_withdrawal_enforced":True,"eligible_for_reuse":False,
            "new_sandhi_registered":False,"canonical_promotion":False,"training_authorized":False}
    return {**record,"record_sha256":digest(record)}
