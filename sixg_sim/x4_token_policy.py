"""X4 — provisioned vs on-demand AI token throughput (Cas d'usage X4).

This module adds a simple **token bucket** in front of the single-stage AI control
plane. Participants compare two strategies without changing the rest of the network:

* **provisioned** — a fixed tokens/second pipe is reserved for the whole run.
  The bucket stays full, so AI decisions rarely wait for tokens (stable latency,
  reservation cost even when idle).

* **ondemand** — tokens are refilled only when needed, with a small burst buffer.
  Under load the bucket empties and decisions wait for tokens (higher latency
  spikes, pay mainly for what you use).

Enable with ``X4_TOKEN_MODE=provisioned`` or ``X4_TOKEN_MODE=ondemand``, then run
``demo_x4_token_compare.py`` (see ``sixg_sim/examples/``).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Literal

from sixg_sim.control_plane import (
    ControlPlaneBase,
    ControlPlaneServer,
    CPRequest,
    SERVER_AI_SINGLE,
    _cp_llm_tokens_input,
    _cp_llm_tokens_output,
    _env_float,
    _env_int,
)
from sixg_sim.core import Packet

CP_AI_SINGLE_X4 = "CP_AI_SINGLE_X4"

X4Mode = Literal["provisioned", "ondemand"]


def _env_mode() -> X4Mode:
    raw = (os.environ.get("X4_TOKEN_MODE") or "provisioned").strip().lower()
    if raw in ("ondemand", "on-demand", "on_demand", "demand"):
        return "ondemand"
    return "provisioned"


@dataclass
class TokenBucket:
    """Refillable token store used by the X4 AI gate.

    Attributes
    ----------
    rate_tok_s:
        Tokens added per simulated second while refilling.
    capacity:
        Maximum balance (burst size).
    balance:
        Tokens available now.
    last_t:
        Last simulated time the bucket was updated.
    """

    rate_tok_s: float
    capacity: float
    balance: float
    last_t: float = 0.0

    def refill(self, t: float) -> None:
        """Add tokens for elapsed time since ``last_t`` (capped at ``capacity``)."""
        if self.rate_tok_s <= 0.0:
            self.last_t = float(t)
            return
        dt = max(0.0, float(t) - self.last_t)
        self.balance = min(self.capacity, self.balance + dt * self.rate_tok_s)
        self.last_t = float(t)

    def acquire(self, t: float, need: float) -> tuple[float, float]:
        """Wait until ``need`` tokens exist, deduct them, return ``(t_ready, wait_s)``."""
        need = max(0.0, float(need))
        self.refill(t)
        if self.balance >= need:
            self.balance -= need
            return float(t), 0.0
        if self.rate_tok_s <= 0.0:
            # No refill: treat missing tokens as immediate (should not happen in normal X4 configs).
            self.balance = max(0.0, self.balance - need)
            return float(t), 0.0
        shortfall = need - self.balance
        wait_s = shortfall / self.rate_tok_s
        t_ready = float(t) + wait_s
        self.refill(t_ready)
        self.balance -= need
        return t_ready, wait_s


@dataclass
class X4TokenPolicyConfig:
    """Settings for one X4 run (read from environment variables)."""

    mode: X4Mode
    rate_tok_s: float
    burst_capacity: float
    tokens_per_decision: int
    price_reserved_per_1m_tok_s: float
    ondemand_price_mult: float
    use_ollama_latency: bool
    ollama_model: str
    ollama_base_url: str
    ollama_timeout_s: float
    ollama_fallback_modeled_latency: bool

    @classmethod
    def from_env(cls) -> X4TokenPolicyConfig:
        """Build config from ``X4_*`` environment variables (see README)."""
        mode = _env_mode()
        rate = max(1.0, _env_float("X4_TOKEN_RATE", 4000.0))
        burst = max(0.0, _env_float("X4_TOKEN_BURST", 6000.0))
        raw_tok = os.environ.get("X4_TOKENS_PER_DECISION")
        if raw_tok is None or str(raw_tok).strip() == "":
            tok = max(1, _cp_llm_tokens_input() + _cp_llm_tokens_output())
        else:
            tok = max(1, _env_int("X4_TOKENS_PER_DECISION", 3000))
        return cls(
            mode=mode,
            rate_tok_s=rate,
            burst_capacity=burst,
            tokens_per_decision=tok,
            price_reserved_per_1m_tok_s=max(0.0, _env_float("X4_PRICE_RESERVED_PER_1M_TOK_S", 2.0)),
            ondemand_price_mult=max(1.0, _env_float("X4_ONDEMAND_PRICE_MULT", 1.25)),
            use_ollama_latency=(os.environ.get("X4_USE_OLLAMA_LATENCY", "").strip().lower() in ("1", "true", "yes", "on")),
            ollama_model=str(os.environ.get("OLLAMA_MODEL", "llama3.2")).strip() or "llama3.2",
            ollama_base_url=str(os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).strip().rstrip("/"),
            ollama_timeout_s=max(1.0, _env_float("OLLAMA_TIMEOUT_S", 30.0)),
            ollama_fallback_modeled_latency=(
                os.environ.get("X4_OLLAMA_FALLBACK_MODELED_LATENCY", "1").strip().lower() in ("1", "true", "yes", "on")
            ),
        )

    def service_time_s(self) -> float:
        """AI inference duration = tokens consumed / effective throughput."""
        return max(1e-6, float(self.tokens_per_decision) / self.rate_tok_s)

    def make_bucket(self) -> TokenBucket:
        """Create the token bucket for this strategy."""
        if self.mode == "provisioned":
            # Steady reserved pipe: large buffer, always refilling at the contracted rate.
            cap = self.rate_tok_s * 10.0
            return TokenBucket(rate_tok_s=self.rate_tok_s, capacity=cap, balance=cap, last_t=0.0)
        # On-demand: small burst buffer, starts empty, refills at half the peak rate.
        refill = max(1.0, self.rate_tok_s * 0.5)
        cap = max(self.tokens_per_decision, self.burst_capacity)
        return TokenBucket(rate_tok_s=refill, capacity=cap, balance=0.0, last_t=0.0)

    def usage_cost(self, base_llm_cost: float) -> float:
        """Per-token usage charge (on-demand applies a multiplier)."""
        if self.mode == "ondemand":
            return base_llm_cost * self.ondemand_price_mult
        return base_llm_cost

    def reservation_cost(self, sim_time_s: float) -> float:
        """Flat pipe reservation cost (provisioned only)."""
        if self.mode != "provisioned":
            return 0.0
        # Price model: dollars per 1M token-seconds reserved.
        tok_s = self.rate_tok_s * max(0.0, float(sim_time_s))
        return (tok_s / 1e6) * self.price_reserved_per_1m_tok_s


class ControlPlaneAISingleX4(ControlPlaneBase):
    """Single-stage AI CP with an X4 token gate before each decision.

    Service time is ``tokens / rate`` instead of the default 500 ms stage.
    """

    name = CP_AI_SINGLE_X4

    def __init__(self, config: X4TokenPolicyConfig | None = None) -> None:
        super().__init__()
        self.config = config or X4TokenPolicyConfig.from_env()
        self.bucket = self.config.make_bucket()
        self.x4_token_wait_total_s = 0.0
        self._last_x4_token_wait_s = 0.0
        self.ollama_latency_samples: int = 0
        self.ollama_latency_failures: int = 0
        self.ollama_latency_total_s: float = 0.0
        svc = self.config.service_time_s()
        self.cp_server = ControlPlaneServer(
            svc,
            SERVER_AI_SINGLE,
            service_time_fn=None,
            service_distribution="deterministic",
        )

    def ai_latency_distribution_label(self) -> Literal["deterministic", "exponential"]:
        return "deterministic"

    def iter_servers(self) -> list[ControlPlaneServer]:
        return [self.cp_server]

    def _build_ollama_prompt(self, request: CPRequest) -> str:
        # Small deterministic prompt: we only need inference duration for simulation timing.
        return (
            "Return a short routing/control decision as plain text.\n"
            f"ue_id={request.ue_id}\n"
            f"slice_id={request.slice_id}\n"
            f"event_type={request.event_type}\n"
            f"kpis={json.dumps(request.kpis, separators=(',', ':'))}\n"
        )

    def _measure_ollama_latency_s(self, request: CPRequest) -> float:
        url = f"{self.config.ollama_base_url}/api/generate"
        body = json.dumps(
            {
                "model": self.config.ollama_model,
                "prompt": self._build_ollama_prompt(request),
                "stream": False,
                "options": {"temperature": 0},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.config.ollama_timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        wall_s = max(1e-9, time.perf_counter() - t0)
        api_s = float(payload.get("total_duration") or 0.0) / 1e9
        infer_s = api_s if api_s > 0.0 else wall_s
        self.ollama_latency_samples += 1
        self.ollama_latency_total_s += float(infer_s)
        return max(1e-6, float(infer_s))

    def _service_time_for_request_s(self, request: CPRequest) -> float:
        modeled = self.config.service_time_s()
        if not self.config.use_ollama_latency:
            return modeled
        try:
            return self._measure_ollama_latency_s(request)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError):
            self.ollama_latency_failures += 1
            if self.config.ollama_fallback_modeled_latency:
                return modeled
            raise

    def _enqueue_with_service_time(self, t_now: float, service_s: float) -> tuple[float, float, float, float]:
        service_time = max(1e-6, float(service_s))
        start_service_time = max(float(t_now), float(self.cp_server.next_available_time))
        waiting_time = start_service_time - float(t_now)
        end_service_time = start_service_time + service_time
        total_time = end_service_time - float(t_now)
        self.cp_server.next_available_time = end_service_time
        self.cp_server.total_requests += 1
        self.cp_server.total_waiting_time_s += waiting_time
        self.cp_server.total_service_time_s += service_time
        self.cp_server.total_latency_time_s += total_time
        return end_service_time, waiting_time, service_time, total_time

    def process_request(
        self,
        request: CPRequest,
        completion_target: Any,
        *,
        original_packet: Packet | None = None,
        t_now: float | None = None,
    ) -> None:
        sim = self._ensure_sim()
        t_arrival = float(sim.time if t_now is None else t_now)
        tokens = float(self.config.tokens_per_decision)

        t_ready, token_wait = self.bucket.acquire(t_arrival, tokens)
        self.x4_token_wait_total_s += token_wait
        self._last_x4_token_wait_s = token_wait

        s = self._service_time_for_request_s(request)
        end_t, w_srv, s, _ = self._enqueue_with_service_time(t_ready, s)
        total_wait = token_wait + w_srv
        total_lat = total_wait + s

        self._schedule_completion(
            completion_target,
            end_t,
            request=request,
            original_packet=original_packet,
            t_arrival=t_arrival,
            wait_sum_s=total_wait,
            service_sum_s=s,
            total_latency_s=total_lat,
            ai_calls=1,
            tokens=0,
        )

    def record_completed_request(
        self,
        *,
        t_arrival: float,
        cp_waiting_sum_s: float,
        cp_service_sum_s: float,
        cp_total_latency_s: float,
        ai_calls: int,
        tokens: int,
    ) -> None:
        super().record_completed_request(
            t_arrival=t_arrival,
            cp_waiting_sum_s=cp_waiting_sum_s,
            cp_service_sum_s=cp_service_sum_s,
            cp_total_latency_s=cp_total_latency_s,
            ai_calls=ai_calls,
            tokens=tokens,
        )
        if self.cp_decision_log:
            self.cp_decision_log[-1]["x4_token_wait_s"] = float(self._last_x4_token_wait_s)

    def summary_dict(self) -> dict[str, Any]:
        d = super().summary_dict()
        sim_time = float(self.sim.time) if self.sim is not None else 0.0
        base_cost = float(d.get("llm_cost_total", 0.0))
        usage = self.config.usage_cost(base_cost)
        reservation = self.config.reservation_cost(sim_time)
        n = int(d.get("cp_decision_count", 0))
        d.update(
            {
                "control_plane_mode": f"{CP_AI_SINGLE_X4}_{self.config.mode}",
                "x4_token_mode": self.config.mode,
                "x4_token_rate_tok_s": self.config.rate_tok_s,
                "x4_tokens_per_decision": self.config.tokens_per_decision,
                "x4_token_wait_total_s": self.x4_token_wait_total_s,
                "x4_avg_token_wait_s": (self.x4_token_wait_total_s / n) if n else 0.0,
                "x4_service_time_s": self.config.service_time_s(),
                "x4_reservation_cost": reservation,
                "x4_usage_cost": usage,
                "llm_cost_total": usage + reservation,
                "llm_cost_per_decision": ((usage + reservation) / n) if n else 0.0,
                "x4_use_ollama_latency": self.config.use_ollama_latency,
                "x4_ollama_model": self.config.ollama_model if self.config.use_ollama_latency else "",
                "x4_ollama_base_url": self.config.ollama_base_url if self.config.use_ollama_latency else "",
                "x4_ollama_latency_samples": self.ollama_latency_samples,
                "x4_ollama_latency_failures": self.ollama_latency_failures,
                "x4_avg_ollama_latency_s": (
                    self.ollama_latency_total_s / self.ollama_latency_samples if self.ollama_latency_samples else 0.0
                ),
            }
        )
        return d


def attach_x4_control_plane(
    sim: Simulation,
    *,
    config: X4TokenPolicyConfig | None = None,
) -> ControlPlaneAISingleX4:
    """Replace the AMF control plane with :class:`ControlPlaneAISingleX4`."""
    cp = ControlPlaneAISingleX4(config=config)
    cp.bind_sim(sim)
    for ent in sim.entities.values():
        fn = getattr(ent, "attach_control_plane", None)
        if callable(fn):
            fn(cp)
    return cp


def x4_policy_summary_lines(summary: dict[str, Any]) -> list[str]:
    """Human-readable X4 lines for scripts (no matplotlib required)."""
    cp = summary.get("control_plane") or summary
    mode = cp.get("x4_token_mode", "?")
    lines = [
        f"  X4 mode: {mode}",
        f"  X4 token rate: {cp.get('x4_token_rate_tok_s', 0):.0f} tok/s",
        f"  X4 avg token wait: {cp.get('x4_avg_token_wait_s', 0):.6f} s",
        f"  X4 reservation cost: {cp.get('x4_reservation_cost', 0):.6f}",
        f"  X4 usage cost: {cp.get('x4_usage_cost', 0):.6f}",
        f"  X4 total cost: {cp.get('llm_cost_total', 0):.6f}",
        f"  avg CP latency: {cp.get('avg_cp_latency_s', 0):.6f} s",
    ]
    return lines
