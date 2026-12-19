# AI Self-Healing DevOps

Working prototype of the framework in the project presentation:
**Monitor -> Detect -> Decide -> Heal -> Verify -> Learn**

### Block diagram -> code (what is real vs. stand-in)

| Block in your diagram | Implementation | Status |
|---|---|---|
| Target infrastructure (K8s/EKS, nodes, pods, MERN app) | `simulator.py` (4 services on 2 nodes, pods = replicas), `demo-app/` (Express app), `deploy/k8s/deployment.yaml` | Simulated / local; K8s YAML provided, not applied by the demo |
| A. Observability: Metrics, Logs, Traces, Events | `simulator.py`/`collectors.py` emit all four; app exposes Prometheus `/metrics`; `deploy/prometheus.yml` | Real signals from sim + live app; engine reads the app directly (not via a Prometheus server) |
| Kafka Event Router | `events.py` - topic-based router; all telemetry and decisions flow through it. Optional real Kafka mirror via `KAFKA_BOOTSTRAP` | In-process by default; Kafka mirror untested against a live broker |
| B. Anomaly detection (rolling z-score) | `anomaly.py` (CPU, memory, latency) | Real |
| B. Contextual RCA (LLM + RAG) | `rca.py` (dependency graph + correlation), `knowledge_base.py` (cosine retrieval), `explain.py` (LLM if API key, else template) | Retrieval real; LLM optional |
| B. Incident knowledge base | `data/incident_kb.json`, grows on every resolved incident | Real |
| C. ArgoCD (GitOps reconciliation) | `deploy/k8s/argocd-app.yaml`; `automation.py` adds an ArgoCD sync/reconcile step to every plan | Dry-run dispatch |
| C. Policy and risk engine | `policy.py` (allowlist, playbook check, risk, human approval, flapping guard, **learned restriction from past success rate**) | Real |
| C. Automated remediation plan | `remediation.py` + `automation.py` (ordered tool steps shown in the dashboard) | Real |
| C. Ansible Automation Controller | `automation/ansible/*.yml` (restart, scale) | Playbooks included; dispatch is dry-run (logged + audited) |
| C. GitHub Actions | `.github/workflows/rollback.yml` (GitOps revert) | Template included; dispatch is dry-run |
| D. Health check -> Recovered? | `verifier.py`; Yes = resolved, No = retry, then escalate | Real |
| Retry/Escalate -> DevOps engineer | `engine.py` + dashboard "Engineer fixed it" button | Real |
| Continuous learning / policy update (feedback loop) | KB growth + success-rate tracking that changes approval rules (`policy.updates` topic) | Real (rule updates; models are not retrained) |

## 1. What to install

| Needed for | Install |
|---|---|
| Everything (required) | **Python 3.9+** (https://www.python.org/downloads/, tick "Add to PATH" on Windows) |
| Bounded live demo | **Docker Desktop / Docker Engine with Docker Compose** |
| Standalone victim-app development (optional) | **Node.js 20+** |
| Kubernetes manifests (optional) | kubectl + a cluster (minikube/EKS) |

## 2. Setup (once, needs internet)

```bash
cd ai-self-healing-devops
python -m venv venv
# Windows:  venv\Scripts\activate        Mac/Linux:  source venv/bin/activate
pip install -r requirements.txt
```
(On Mac/Linux use `python3` if `python` is not found.)

## 3. Run

**A. Terminal demo (fastest check, 10 seconds):**
```bash
python run_demo.py
```
Runs 6 scenarios: crash, memory leak, CPU overload, bad deployment, DB failure (needs human approval), and an unfixable failure that escalates.

**B. Web application - simulation mode (best for the seminar):**
```bash
python run_dashboard.py --mode sim
```
Open http://127.0.0.1:5000 - a multi-page site (16 pages). Everything is stored in `data/history.db`, so incidents, metrics, logs and reports **survive restarts**.

| Group | Page | What you can do there |
|---|---|---|
| Project | `/` Home | Project intro, live status strip, clickable system flow |
| | `/project` | Abstract, introduction, objectives, team, conclusion |
| | `/literature` | 10-paper literature survey with search filter and research gap |
| | `/methodology` | The six algorithms, code location, "try it" links, real-vs-stand-in table |
| | `/references` | All 16 references |
| Live system | `/overview` | KPIs (MTTR, MTTD, availability), service health cards, active incident, approve/reject |
| | `/monitor` | Interactive charts: pick metric, services, time window, hover values, freeze |
| | `/architecture` | Live block diagram, dependency graph (root cause highlighted), event-router topics |
| | `/incidents` | Searchable/filterable history, click any row for the full investigation, CSV/JSON export |
| | `/chaos` | One-click scenarios (crash, DB outage, memory leak, bad release, traffic spike, double fault, unfixable) or custom failures |
| | `/ai` | Rolling z-score alerts, Random Forest probabilities + feature importance, **what-if analyzer** (drag sliders), knowledge-base search |
| Operations | `/policy` | Approval queue, risk rules, learned success rates, guard rails |
| | `/logs` | Stored logs / K8s events (search, filter) and live traces |
| | `/audit` | Searchable audit trail of every decision and action |
| | `/reports` | MTTR chart, breakdowns, availability, printable (Save as PDF) |
| | `/settings` | Auto-approve, pause, tick speed, theme, clear history |

**C. Bounded live demo (Docker Compose):**

Real CPU/memory chaos is disabled by default. To enable it locally, make a private `.env` file and set a strong token:

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set `ENABLE_CHAOS=true` and paste the generated value as `CHAOS_TOKEN` in `.env`, then run:

```bash
docker compose --env-file .env -f deploy/docker-compose.yml up --build
```

Open the dashboard at http://127.0.0.1:5000 and the target app at http://127.0.0.1:3000. Enter the same token in the Chaos Lab before injecting faults. The token is sent in an `X-Chaos-Token` header and is not saved by the browser.

The victim and healer have explicit CPU/memory limits, and their ports plus Prometheus are bound to loopback. Chaos startup fails unless Docker and finite cgroup limits are detected. Omit `.env` or keep `ENABLE_CHAOS=false` to leave every chaos/control endpoint disabled.

**Live collection and remediation (Phase 2):** `python run_dashboard.py` defaults to live mode. The healer uses the Docker SDK to collect CPU/memory stats and restart the allowlisted `victim-app` container, then waits for `/health`. The Compose file mounts the Docker socket into the healer only; this grants host-level control, so keep this setup private and never deploy that socket mount on a public host. If Docker is unavailable, the healer explicitly records `docker_http_fallback` in the audit log and uses the existing HTTP path. Restarts are limited to one per 60 seconds and three per 10 minutes.

For deployments without Docker access, set `SIMULATED_MODE=true`; this guarantees no Docker client is created and all actions use the in-process simulator. Public deployments must not use the socket-mounted Compose setup.

**Tests (no added test dependencies):**

```powershell
python -m unittest discover -s tests
Push-Location demo-app; npm test; Pop-Location
```

The **Architecture** page mirrors your block diagram and lights up as the incident moves through each layer.

**D. Optional - Kubernetes:** `kubectl apply -f deploy/k8s/deployment.yaml`. The provided Kubernetes files are examples; apply equivalent CPU/memory limits and secret-backed auth before enabling chaos in a cluster.

## 4. Optional LLM explanations
`pip install anthropic`, then set `ANTHROPIC_API_KEY` (and optionally `LLM_MODEL`). Without a key the explanation is template-generated; everything else is unchanged.

## 5. Honest scope notes (say these if asked)
- **Ansible / GitHub Actions / ArgoCD:** the playbooks, workflow and Application manifest are included and each action is dispatched (logged and audited) as a dry-run; actually calling them needs Ansible, a GitHub token and an ArgoCD server.
- **Simulation mode** generates metrics and applies fixes inside a simulator. The bounded Compose setup runs the victim and healer as separate containers; restart uses the victim container's restart policy, rollback changes the demo version, and scale is emulated. These stand in for `kubectl rollout restart`, `argocd app rollback`, and `kubectl scale`.
- Keep `.env` private and never commit `CHAOS_TOKEN`. The dashboard has other operational write endpoints, so this Compose setup is loopback-only; do not expose it directly to the internet without adding full dashboard authentication and HTTPS.
- Vercel Functions are not a suitable runtime for the healer: its monitoring loop is long-running and its SQLite history needs persistent storage. Use a Docker-capable host with persistent volumes for deployment; do not enable chaos on a serverless platform.
- The failure classifier is trained on synthetic symptom profiles; production use needs labelled historical incidents.
- Anomaly detection uses rolling z-scores for CPU, memory, and latency. It warms up on healthy samples, ignores near-zero variance with a standard-deviation floor, and freezes baseline updates during incidents; three consecutive anomalous samples are required before diagnosis.
- "Manual MTTR 15 min" on the dashboard is an **assumed** figure for comparison, not a measurement. MTTR in the simulator is counted in monitoring ticks (1 tick = 1 s).

## 6. Troubleshooting
- `ModuleNotFoundError` -> activate the venv and run `pip install -r requirements.txt`.
- Port 5000 busy (macOS AirPlay) -> `python run_dashboard.py --port 5050`.
- Docker chaos startup error -> verify `ENABLE_CHAOS=true`, a 32+ character `CHAOS_TOKEN`, and finite CPU/memory container limits.
- Reset everything: stop the app and delete `data/history.db*`, `data/incident_kb.json`, `data/audit_log.jsonl` (or use Settings -> Clear stored history).
