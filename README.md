# 6GSimo 1.6Hx4

**6GSimo 1.6Hx4** is a packet-level 6G core network simulator. You run a scenario, watch the terminal, and open two output files to see what happened.

**Repository:** [github.com/bogdusc282/6GSimo-1.6Hx4](https://github.com/bogdusc282/6GSimo-1.6Hx4)

---

## Start here

| I want to… | Go to |
|------------|-------|
| Run the default network demo (recommended first) | [Demo walkthrough](#demo-walkthrough) |
| Compare provisioned vs on-demand AI tokens (X4 lab) | [X4 lab](#x4-lab--provisioned-vs-on-demand-tokens) |
| Deep dive (message formats, all JSON/CSV fields, env vars) | [Advanced](#advanced) |

---

## Install

**You need:** Python 3.10+ and NumPy.

Many Linux systems block `pip install` on the system Python. Use a virtual environment:

```bash
cd /path/to/6GSimo-1.6Hx4
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e .
```

After that, `sixg-demo` and `python -m sixg_sim` work from anywhere in the venv.

**Without installing:** some scripts run directly from the project folder (including the [X4 compare script](#x4-lab--provisioned-vs-on-demand-tokens)). The main demo needs `pip install -e .` as above.

---

## Demo walkthrough

This is the default scenario: one phone (UE), a small 5G-style core, simulated user traffic.

### Step 1 — Run a short simulation

With the venv active:

```bash
python -m sixg_sim --until 60
```

Or use the packaged shortcut (runs 300 s by default):

```bash
sixg-demo
```

You will see a welcome banner and a live animation in the terminal (disable with `SIXG_SIM_NO_ANIMATION=1`).

### Step 2 — Read the terminal

At the end, look for lines like:

```text
Simulation finished at t=60.0s, ... DN packets=491
Control plane summary: mode=CP_AI_SINGLE, decisions=3, ...
Summary JSON written to .../sixg_sim/examples/summary.json
```

| Line | What it tells you |
|------|-------------------|
| `DN packets=` | How many user packets reached the data network (main throughput number) |
| `decisions=` | How many AI control-plane decisions ran (usually **3** on a short demo — setup only) |
| File paths | Where your results were saved |

### Step 3 — Open the output files

Both files are in **`sixg_sim/examples/`**:

| File | Open it to see… |
|------|-----------------|
| `summary.json` | Totals and averages (latency, AI cost, queue stats) |
| `packet_lifecycle.csv` | Every hop of every packet (detailed trace) |

**Quick look at `summary.json`:** search for `"control_plane"` and `"avg_upf_latency_s"`.

**Quick look at the CSV:** filter column `trace_id` to `p1`, sort by `time_s`, and follow one packet through the network.

### Step 4 — Try a busier network (optional)

```bash
python -m sixg_sim --scenario sixg_sim/examples/demo_complex.py --until 120
```

More phones, more traffic, more queueing. Same output file names in `sixg_sim/examples/`.

### Step 5 — Re-print metrics without re-running

```bash
python sixg_sim/examples/demo_simple.py --measure-only
```

---

## What the simulator does

Packets flow through a chain of network functions. Each function has a **queue** (waiting room) and a **server** (processing time), so delays grow under load.

```
UE (phone) → gNB (radio) → AMF / SMF / PCF (signalling) → UPF (forwarding) → DN (internet)
```

| Term | Meaning |
|------|---------|
| **UE** | User equipment — the phone |
| **gNB** | Radio base station |
| **AMF** | Handles registration; hosts the AI control plane |
| **SMF / PCF** | Session and policy setup |
| **UPF** | Forwards user traffic |
| **DN** | Data network (destination) |

- **Control-plane** messages set up the connection at the start (registration, session).
- **User-plane** messages are the actual traffic for most of the run.
- The **AI control plane** approves signalling steps and contributes to setup latency/cost metrics.

---

## X4 lab — provisioned vs on-demand tokens

*Cas d'usage X4: how reserved AI throughput compares to pay-as-you-go token use.*

Each AI decision spends **tokens**. This lab runs the **same network twice**:

| Strategy | Idea | You usually see… |
|----------|------|------------------|
| **Provisioned** | Fixed tokens/second reserved all run | Stable AI response times; higher cost (you pay for the pipe) |
| **On-demand** | Tokens from a small buffer, refilled when needed | Lower cost when quiet; more waiting when many decisions arrive at once |

### Run the lab

From the project folder (no `pip install` needed for this script):

```bash
CP_EVENT_DRIVEN_ENABLED=1 CP_EVENT_MIN_INTERVAL_S=10 \
  python sixg_sim/examples/demo_x4_token_compare.py --compare --until 120

python sixg_sim/examples/plot_x4_compare.py
```

Line 1 runs **both** strategies (~2 minutes). Line 2 prints a comparison table and writes a chart.

The two variables on line 1 create **more AI decisions** during the run so the difference is visible.

### Chart and plot script

`plot_x4_compare.py` always writes **`x4_compare.svg`** and prints a text table. Open the SVG in any web browser:

```bash
xdg-open sixg_sim/examples/x4_compare.svg    # Linux
open sixg_sim/examples/x4_compare.svg        # macOS
```

**Matplotlib is optional.** If it is not installed, you still get the SVG and the table. A message like `Tip: open x4_compare.svg in a browser, or install matplotlib in a venv for PNG` is normal — not an error.

To also get **`x4_compare.png`**, install matplotlib in your venv and run the script again:

```bash
source .venv/bin/activate
pip install matplotlib
python sixg_sim/examples/plot_x4_compare.py
```

### Output files

All in `sixg_sim/examples/`:

| File | Content |
|------|---------|
| `summary_x4_provisioned.json` | Numbers for provisioned run |
| `summary_x4_ondemand.json` | Numbers for on-demand run |
| `x4_compare.svg` | Bar chart — open in a web browser |

### What to compare

In each JSON file, open `"control_plane"`:

| Question | Field | Provisioned | On-demand |
|----------|-------|-------------|-----------|
| How fast are AI decisions? | `avg_cp_latency_s` | Lower | Higher |
| Time waiting for tokens? | `x4_avg_token_wait_s` | ~0 | Higher |
| Total cost? | `llm_cost_total` | Higher | Lower |

The terminal table from `plot_x4_compare.py` shows the same ideas, plus a cost breakdown.

### Example results — what they mean

After a 120 s run, `plot_x4_compare.py` may print something like:

```text
metric                    provisioned       ondemand
----------------------------------------------------
avg CP latency (s)             1.8656         2.0389
avg token wait (s)             0.0000         0.8026
usage cost                     0.8400         1.1500
reservation cost               0.9600         0.0000
total cost                     1.8000         1.1500
CP decisions                  21.0000        23.0000
```

Row by row:

| Metric | What it measures | How to read this example |
|--------|------------------|---------------------------|
| **avg CP latency** | End-to-end delay per AI decision (token wait + queue + inference) | On-demand is **slower** (2.04 s vs 1.87 s) because decisions wait for tokens |
| **avg token wait** | Time spent waiting for the token bucket only | Provisioned: **0** — reserved tokens are almost always ready. On-demand: **~0.8 s** average wait under load |
| **usage cost** | Charge for tokens actually consumed | On-demand **usage** line can look higher (price multiplier on pay-as-you-go) |
| **reservation cost** | Fixed charge for the reserved token pipe (provisioned only) | **0.96** on provisioned; **0** on on-demand |
| **total cost** | Usage + reservation | Provisioned **1.80** > on-demand **1.15** here — you paid for the reserved pipe even when AI was not busy |
| **CP decisions** | How many AI decisions ran | Usually close (e.g. 21 vs 23); small differences between runs are normal |

**Takeaway:** provisioned trades **money for stability** (no token waits, steadier latency). On-demand trades **latency spikes for lower total cost** when decisions arrive in bursts. Your numbers should show the same pattern; exact values vary slightly each run.

### Set token-bucket parameters (optional)

You configure the bucket with environment variables **before** running. You do **not** set token wait time directly — the simulator **calculates** it from bucket state at each AI decision.

| You set (input) | Example | Effect |
|-----------------|---------|--------|
| `X4_TOKEN_MODE` | `provisioned` or `ondemand` | Strategy |
| `X4_TOKEN_RATE` | `4000` | Token throughput (tokens/second) |
| `X4_TOKEN_BURST` | `6000` | On-demand burst buffer size |
| `X4_TOKENS_PER_DECISION` | `3000` | Tokens spent per AI decision (default: `CP_TOKENS_INPUT` + `CP_TOKENS_OUTPUT`) |

| You read (output) | Where | Meaning |
|-------------------|-------|---------|
| `x4_avg_token_wait_s` | `summary_x4_*.json` → `control_plane` | **Calculated** average time waiting for tokens |
| `avg_cp_latency_s` | same | **Calculated** total AI delay (token wait + queue + inference) |
| `x4_reservation_cost` | same | **Calculated** provisioned pipe charge (0 on on-demand) |

**Reservation cost** is also calculated, not set directly. You tune the price with `X4_PRICE_RESERVED_PER_1M_TOK_S` (default `2.0`). The simulator computes:

`reservation_cost = (X4_TOKEN_RATE × run_duration) ÷ 1e6 × X4_PRICE_RESERVED_PER_1M_TOK_S`

Only applies when `X4_TOKEN_MODE=provisioned`.

Example with custom bucket settings:

```bash
X4_TOKEN_MODE=ondemand \
X4_TOKEN_RATE=3000 \
X4_TOKEN_BURST=5000 \
X4_TOKENS_PER_DECISION=3000 \
CP_EVENT_DRIVEN_ENABLED=1 CP_EVENT_MIN_INTERVAL_S=10 \
python sixg_sim/examples/demo_x4_token_compare.py --compare --until 120
```

How wait time is computed: if the bucket has enough tokens, wait = 0; otherwise  
`wait = missing_tokens ÷ refill_speed`.  
Full mechanics: [X4 token bucket details](#x4-how-token-waiting-is-simulated) in Advanced.

---

## Reading your results (short guide)

### `summary.json`

| Look for | Meaning |
|----------|---------|
| `control_plane.cp_decision_count` | AI decisions completed |
| `control_plane.avg_cp_latency_s` | Average AI decision delay |
| `control_plane.llm_cost_total` | Estimated AI cost |
| `avg_upf_latency_s` | Average time packets spent in the UPF |
| `nodes` | Per-function queue and drop stats |

### `packet_lifecycle.csv`

| Column | Meaning |
|--------|---------|
| `trace_id` | One logical packet — **filter on this** to follow a journey |
| `time_s` | When it happened (simulated seconds) |
| `phase` | What happened (`INGRESS`, `NODE_START`, `LINK_TX`, …) |
| `at_entity` | Where (`UE1`, `gNB_1`, `UPF`, …) |
| `plane` | `user` (traffic) or `control` (setup) |

Full column and phase lists: [packet_lifecycle.csv reference](#packet_lifecyclecsv--full-reference).

---

## Advanced

Everything below is optional detail for tuning, debugging, or extending the simulator.

### Command-line options

```bash
python -m sixg_sim --scenario sixg_sim/examples/demo_simple.py --until 60
```

| Option | Default | Meaning |
|--------|---------|---------|
| `--scenario PATH` | `demo_simple.py` | Which scenario to run |
| `--until SECONDS` | `300` | Stop at this simulated time |
| `--packet-log FILE` | `packet_lifecycle.csv` | Trace CSV name (saved next to scenario) |

| Environment variable | Effect |
|---------------------|--------|
| `SIXG_SIM_NO_BANNER=1` | Skip welcome banner |
| `SIXG_SIM_NO_ANIMATION=1` | Skip live animation |
| `NO_COLOR=1` | Plain terminal colours |

### Control plane: single AI

Mode: `CP_AI_SINGLE`. When the AMF needs a decision, it enters an AI server queue.

- Nominal service time: **~500 ms** per decision (simulated).
- Each decision counts **tokens** and **cost** in `summary.json`.
- Random service times: `CONTROL_PLANE_AI_LATENCY_DIST=exponential`.

| Variable | Default | Effect |
|----------|---------|--------|
| `CP_TOKENS_INPUT` | 2000 | Input tokens per AI decision |
| `CP_TOKENS_OUTPUT` | 1000 | Output tokens per AI decision |
| `CP_PRICE_PER_1M_INPUT` | 5.0 | $/1M input tokens |
| `CP_PRICE_PER_1M_OUTPUT` | 30.0 | $/1M output tokens |

On `demo_simple`, expect **3 AI decisions** at startup, then mostly user traffic.

### LLM input and output message format

No natural-language prompts. Each AI step uses two structured records in `sixg_sim/control_plane.py`.

**Input — `CPRequest`**

| Field | Meaning |
|-------|---------|
| `ue_id` | UE id (e.g. `"UE1"`) or `"*"` for network-wide events |
| `slice_id` | Network slice |
| `event_type` | What happened (see table below) |
| `kpis` | Optional metrics object, often `{}` |

**Output — `CPDecision`**

| Field | Meaning |
|-------|---------|
| `admit` | `false` drops the signalling step |
| `forward_to_smf` | `true` forwards session setup to SMF |
| `mode_name` | e.g. `CP_AI_SINGLE` |
| `reason` | Short label (`"ok"`, `"upf_queue_overload"`, …) |
| `nf_action` | Optional action, e.g. `RECONFIGURE_UPF` on overload |

**Common `event_type` values**

| `event_type` | Source | Typical payload |
|--------------|--------|-----------------|
| `NAS_REGISTRATION_REQUEST` | UE → AMF | `{"ue_id": "UE1"}` |
| `PDU_SESSION_ESTABLISHMENT_REQUEST` | UE → AMF | `{"ue_id": "UE1", "session_id": 1}` |
| `PDU_SESSION_ESTABLISHMENT_ACCEPT` | SMF → AMF | `{"session_id": 1, "qos": {...}}` |
| `PDU_SESSION_QOS_NOTIFY` | SMF → AMF | `{"session_id": 1, "qos": {...}}` |
| `CP_EVENT_DRIVEN_TRIGGER` | Simulator (S2) | synthetic, `ue_id` = `"*"` |
| `CP_UPF_QUEUE_OVERLOAD` | Overload hook | synthetic, `ue_id` = `"*"` |
| `CP_DUMMY_HEARTBEAT` | AMF timer | synthetic, `ue_id` = `"*"` |

**Example input**

```json
{
  "ue_id": "UE1",
  "slice_id": "default-slice",
  "event_type": "NAS_REGISTRATION_REQUEST",
  "kpis": {}
}
```

**Example output**

```json
{
  "admit": true,
  "forward_to_smf": true,
  "mode_name": "CP_AI_SINGLE",
  "reason": "ok",
  "nf_action": ""
}
```

Token counts are **not** parsed from message text — each call uses fixed `CP_TOKENS_INPUT` / `CP_TOKENS_OUTPUT`.

### X4: how token waiting is simulated

By default, timing comes from parameters (`X4_TOKEN_RATE`, token counts from the cost model).

Each decision uses **3000 tokens** by default (2000 in + 1000 out). A **token bucket** runs before inference:

1. **Refill** — bucket gains tokens over time, up to a cap.
2. **Acquire** — enough tokens → spend them, no wait.
3. **Wait** — not enough → delay until refill: `wait = tokens needed ÷ refill speed`.
4. **Infer** — by default, fixed duration: `tokens per decision ÷ X4_TOKEN_RATE` (default 3000 ÷ 4000 = 0.75 s).  
   Optional: set `X4_USE_OLLAMA_LATENCY=1` to measure inference duration from a local Ollama call instead.

`X4_TOKEN_RATE` is a **setting** that controls refill speed and the default modeled inference duration.

| Mode | Bucket at start | Refill | Typical token wait |
|------|-----------------|--------|-------------------|
| Provisioned | Full (10 s at `X4_TOKEN_RATE`) | `X4_TOKEN_RATE` | ~0 |
| On-demand | Empty | Half of `X4_TOKEN_RATE`, cap `X4_TOKEN_BURST` | Rises under burst |

End-to-end CP delay = token wait + queue wait + inference time.  
`x4_avg_token_wait_s` is step 3 only. Code: `sixg_sim/x4_token_policy.py`.

**X4 environment variables**

| Variable | Default | Effect |
|----------|---------|--------|
| `X4_TOKEN_MODE` | `provisioned` | `provisioned` or `ondemand` |
| `X4_TOKEN_RATE` | `4000` | Tokens per second |
| `X4_TOKEN_BURST` | `6000` | On-demand burst buffer |
| `X4_USE_OLLAMA_LATENCY` | `0` | If `1`, use local Ollama inference time for processing latency |
| `OLLAMA_MODEL` | `llama3.2` | Ollama model tag (when `X4_USE_OLLAMA_LATENCY=1`) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama API base URL |
| `OLLAMA_TIMEOUT_S` | `30` | Ollama request timeout (seconds) |
| `X4_PRICE_RESERVED_PER_1M_TOK_S` | `2.0` | Provisioned pipe cost |
| `X4_ONDEMAND_PRICE_MULT` | `1.25` | On-demand usage multiplier |

If Ollama fails or times out, X4 falls back to modeled latency by default (`X4_OLLAMA_FALLBACK_MODELED_LATENCY=1`).
When enabled, `summary.json` includes `x4_use_ollama_latency`, `x4_ollama_latency_samples`, `x4_ollama_latency_failures`, and `x4_avg_ollama_latency_s`.

Run one X4 mode only (requires `pip install -e .`):

```bash
X4_TOKEN_MODE=provisioned python -m sixg_sim --scenario sixg_sim/examples/demo_x4_token_compare.py --until 120
```

### S2 event-driven CP

Used in the X4 lab to generate extra AI decisions when the network is busy.

| Variable | Value in X4 lab | Meaning |
|----------|-----------------|---------|
| `CP_EVENT_DRIVEN_ENABLED` | `1` | After each simulated event, if a gNB queue has ≥ 7 packets **or** a UPF queue has ≥ 200, send an extra AI decision (`CP_EVENT_DRIVEN_TRIGGER`) |
| `CP_EVENT_MIN_INTERVAL_S` | `10` | Minimum seconds between those extra decisions |

Legacy names still work: `S2_EVENT_DRIVEN_CP` and `S2_MIN_INTER_DECISION_S`.

Without these, a run may only have a few AI decisions at startup and the X4 comparison is harder to see.

### Understanding terminal output

```text
Simulation finished at t=60.000543s, events remaining=2, DN packets=491
Control plane summary: mode=CP_AI_SINGLE, decisions=3, ai_calls=3, tokens=9000, ...
```

**`Simulation finished`**

| Part | Meaning |
|------|---------|
| `t=...` | Simulated time at stop |
| `events remaining=...` | Leftover scheduled events (usually small) |
| `DN packets=...` | User packets delivered to data network |

**`Control plane summary`**

| Part | Meaning |
|------|---------|
| `mode=` | Control-plane mode (`CP_AI_SINGLE`, `CP_AI_SINGLE_X4_provisioned`, …) |
| `decisions=` | Completed CP decisions |
| `tokens=` | Total tokens accounted |
| `avg_cp_latency_s` | Mean wait + service per decision |
| `in_tok`, `out_tok`, `llm_cost` | Token and cost breakdown |

**`Post-run metrics` block**

| Line | Source |
|------|--------|
| `avg user UPF latency` | CSV `UPF_LATENCY` rows |
| `avg user e2e latency` | CSV `PACKET_CREATION` → first `INGRESS @ DN` |
| `avg control-plane latency` | `summary.json` → `control_plane.avg_cp_latency_s` |
| `LLM cost total` | `summary.json` → `control_plane.llm_cost_total` |

Re-run metrics from saved files:

```bash
python sixg_sim/examples/demo_simple.py --measure-only
```

```python
from sixg_sim.examples.measure_run import measure_from_files
metrics = measure_from_files("sixg_sim/examples/packet_lifecycle.csv", "sixg_sim/examples/summary.json")
```

**Warnings**

| Message | Meaning |
|---------|---------|
| `packet tracing is disabled` | CSV will be empty |
| `packet lifecycle log capped at 500000 rows` | Use shorter `--until` |

**`S3_super episode metrics`** — only with overload tracking (`demo_complex`). See `summary.json`.

### `summary.json` — full reference

| Field | Meaning |
|-------|---------|
| `scenario_py` | Path to scenario run |
| `until_s` | `--until` value |
| `sim_time_s` | Actual simulated end time |

**`control_plane` block**

| Field | Meaning |
|-------|---------|
| `control_plane_mode` | e.g. `CP_AI_SINGLE` |
| `cp_decision_count` | Completed decisions |
| `cp_total_waiting_time_s` | Total AI queue wait |
| `cp_total_service_time_s` | Total AI processing time |
| `avg_cp_waiting_s`, `avg_cp_service_s`, `avg_cp_latency_s` | Per-decision averages |
| `ai_calls_total`, `tokens_used_total`, `llm_cost_total` | Usage and cost |
| `cp_decision_log` | Per-decision records (`t_arrival_s`, `wait_time_s`, `service_time_s`, `x4_token_wait_s`, …) |

**`nodes` block** — one entry per network function (`UE1`, `gNB_1`, `UPF`, …): `drop_count`, `queue_capacity`, `max_queue_depth`, `avg_queue_depth`.

**User-plane (top level):** `avg_upf_latency_s`, `p99_upf_latency_s`, `upf_drop_count`, `upf_latency_sample_count`.

### `packet_lifecycle.csv` — full reference

One packet → many rows. File can be large (cap 500 000 rows); use `--until 10` or `60` first.

| Column | Meaning |
|--------|---------|
| `time_s` | Simulated time |
| `trace_id` | Logical packet id — filter on this |
| `phase` | Event kind |
| `at_entity` | Network function |
| `peer` | Link neighbour |
| `plane` | `user` or `control` |
| `summary` | Short label |
| `detail` | Extra text |
| `line` | Full log line |
| `queue_depth`, `queue_capacity` | Queue snapshot |
| `latency_upf_s` | UPF sojourn on `UPF_LATENCY` rows |

**Common `phase` values**

| Phase | Meaning |
|-------|---------|
| `PACKET_CREATION` | UE sent a user packet |
| `LINK_TX` | Sent on a link |
| `INGRESS` | Arrived at a queue |
| `NODE_START` / `NODE_END` | Service began / finished |
| `NODE_PASS` | Zero-service hop (e.g. DN) |
| `UPF_LATENCY` | UPF delay recorded |
| `QUEUE_DEPTH` | Queue depth change |
| `DROP` | Packet dropped |

**Follow one packet:** filter `trace_id=p1`, sort by `time_s` → `LINK_TX → INGRESS → NODE_START → … → INGRESS @ DN`.

| Question | Where |
|----------|-------|
| Packets at DN? | Terminal `DN packets=` |
| Average UPF delay? | `summary.json` → `avg_upf_latency_s` |
| Why one packet was slow? | CSV → `trace_id`, `queue_depth`, `UPF_LATENCY` |
| AI control-plane activity? | `summary.json` → `control_plane` |
| Drops? | `summary.json` → `nodes.*.drop_count`; CSV `phase=DROP` |

---

## License

See **`LICENSE`** (research and academic use; commercial use requires permission).
