# Guarded recovery: SARA native Vagus / CCRO

Base SARA #66: 66d819a7bc32e9548ca3e135fcd71f48df894ef2
(tree 352a8a51e525e62d9781dc5d2507b9c8a6a9626e). CCRO #60 domain API.
Opt-in SOUL_SANDHI_RECOVERY_ENABLED=true is available only where existing
V3 circulation and SARA Sandhi observation ledger are configured; off by default.

## F → P → L → R
F: preserve native authenticated control, Vagus admission owner, and existing
SARA fact ledger. P: a failed pre-mutation attempt and explicit correction
must have a shared causal identity and distinct immutable raw bodies. L: a
typed Sandhi recovery trace is not an ordinary successful fruit. No correction
is inferred from a separate command, time, duplicate, or arbitrary failure.
R: record only a finite out-of-range factor rejection with exact valid control
shape and authorization (normal V3 authentication); capture identical budget
before/after and zero matching native effect entries under the existing
receiver lock. Preserve the original raw signed-body bytes and hash in the
bounded pending record. A separately authenticated request with same origin,
target, command ID, causation correlation, command and priority must provide a
valid corrected factor; these checks are independent of the signed request.
Before the sole existing native mutation, check three finite conditions:
fidelity (causal identity and valid corrected factor), coherence (unchanged
admission budget and zero observed native effects), responsibility (explicit
authenticated correction, active budget window, bounded distinct predicted
limit). If any fail, reject without mutating. No automatic retries.
A valid correction then proceeds through the existing receiver one time;
verify actual receipt APPLIED, before/after and exactly one native effect
record. Store three actual local evidence records, canonical fruit and typed
SPANDA_PULSE/DHARMA_CHECK/SANDHI_COMMIT events via existing CCRO validators,
and persist through the current RegenerativeMemory. Revalidate the same facts,
checks, events and fruit on reload. The corrected control receipt returns the
local typed recovery bundle status only after validation; no additional
network publication or mutation. Suppress ordinary logical-owner fruit for
this same effect so it cannot be counted twice.

## Boundaries and safe handling
No new control endpoint, credentials, authority, retry, external provider or
paid service. A failed authentication cannot seed a recovery. The pending link
is process-local, 30 seconds, 128 entries total; it is NOT durable before
the completed bundle. No arbitrary failure recovery is claimed: only this
known safe pre-mutation invalid factor path. No auto repair of ambiguous
post-effect storage errors. If the native effect is confirmed but recording
fails, return explicit UNCONFIRMED recovery; no re-execution. Under a valid
same-identity correction the checks fail closed rather than mutating outside
the recorded causal contract. Existing flag-off behavior remains unchanged.
Scope of control is local observation admission only, not scheduler/GPU/global
API limit. The three domain events are an immutable local evidence bundle:
they are not three separately delivered Mesh messages. The transport evidence
(if independently demonstrated) is authenticated invalid/corrected V3
requests and the authenticated owner receipt. Local file persistence/reload
is not cross-replica durability or deployment.
