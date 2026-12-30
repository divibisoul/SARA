# Vendored exact pure primitive from VictorVVedtion/ouro-loop.
# Original pin 52f97e22dc2a72a45ffa025d452ea02c58cb6b94, framework.py,
# SHA256 d55cbe7228c8f58e54a6f097b9db5a0cbd0505cafa8af2facf9fc1fdef854203.
# Only function and two literal constants; original MIT license:
# MIT License
#
# Copyright (c) 2026 Ouro Loop Contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

MAX_RETRY_BEFORE_ESCALATE = 3
VELOCITY_WINDOW = 5

def detect_patterns(history: list, current_gates: dict = None) -> dict:
    """Analyze history to detect behavioral patterns.

    This is the "Pattern" layer of the reflective log — it identifies
    recurring behaviors that an LLM should be aware of when starting
    a new iteration.

    Returns:
        consecutive_failures: int — how many FAIL/RETRY in a row (tail)
        stuck_loop: bool — same file failing repeatedly
        velocity_trend: str — ACCELERATING / STABLE / DECELERATING / STALLED
        hot_files: list — files appearing in ROOT_CAUSE warnings
        drift_signal: bool — RELEVANCE gate has been warning
        retry_rate: float — percentage of RETRY verdicts in recent history
    """
    patterns = {
        "consecutive_failures": 0,
        "stuck_loop": False,
        "velocity_trend": "UNKNOWN",
        "hot_files": [],
        "drift_signal": False,
        "retry_rate": 0.0,
    }

    # Extract gate-based signals (even with empty history)
    if current_gates:
        root_cause = current_gates.get("ROOT_CAUSE", {})
        detail = root_cause.get("detail", "")
        if "Hot files:" in detail:
            files_str = detail.replace("Hot files: ", "")
            patterns["hot_files"] = [f.strip() for f in files_str.split(",")]

        relevance = current_gates.get("RELEVANCE", {})
        if relevance.get("danger_zone_files"):
            patterns["drift_signal"] = True

    if not history:
        return patterns

    # Consecutive failures (from tail)
    for entry in reversed(history):
        if entry.get("verdict") in ("FAIL", "RETRY"):
            patterns["consecutive_failures"] += 1
        else:
            break

    # Retry rate in recent window
    window = history[-VELOCITY_WINDOW:]
    retries = sum(1 for e in window if e.get("verdict") == "RETRY")
    patterns["retry_rate"] = retries / len(window) if window else 0.0

    # Velocity trend: compare pass rates in two halves of recent history
    # Require >= 6 entries for meaningful trend detection — with 4-5 entries
    # a single RETRY creates misleading DECELERATING signal
    recent = (
        history[-VELOCITY_WINDOW * 2 :]
        if len(history) >= VELOCITY_WINDOW * 2
        else history
    )
    if len(recent) >= 6:
        mid = len(recent) // 2
        first_half = recent[:mid]
        second_half = recent[mid:]
        first_pass_rate = sum(
            1 for e in first_half if e.get("verdict") == "PASS"
        ) / len(first_half)
        second_pass_rate = sum(
            1 for e in second_half if e.get("verdict") == "PASS"
        ) / len(second_half)
        diff = second_pass_rate - first_pass_rate
        # Require > 0.3 swing (not 0.2) to reduce false positives
        if diff > 0.3:
            patterns["velocity_trend"] = "ACCELERATING"
        elif diff < -0.3:
            patterns["velocity_trend"] = "DECELERATING"
        elif second_pass_rate == 0:
            patterns["velocity_trend"] = "STALLED"
        else:
            patterns["velocity_trend"] = "STABLE"

    # Stuck loop: same stage appearing 3+ times consecutively
    if len(history) >= 3:
        last_stages = [e.get("stage") for e in history[-3:]]
        last_verdicts = [e.get("verdict") for e in history[-3:]]
        if len(set(last_stages)) == 1 and all(
            v in ("FAIL", "RETRY") for v in last_verdicts
        ):
            patterns["stuck_loop"] = True

    return patterns
