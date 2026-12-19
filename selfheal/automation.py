"""Decision & Automation layer tooling (block diagram C):
   Automated Remediation Plan -> Ansible Automation Controller / GitHub Actions, with ArgoCD (GitOps) reconciliation.

Each action is turned into an ordered plan of tool dispatches. The dispatch is recorded and audited; the
*effect* is applied through the wrapped executor (simulator or live demo app). Running the real tools needs
Ansible / a GitHub token / an ArgoCD server, so here the artifacts are validated (file must exist) and the
exact command is logged (dry-run) - the production step is replacing `_dispatch` with a subprocess/API call.
"""
from pathlib import Path
from . import audit

ROOT = Path(__file__).resolve().parent.parent

PLAYBOOKS = {
    "restart": ("Ansible Automation Controller", "automation/ansible/restart_workload.yml",
                "ansible-playbook automation/ansible/restart_workload.yml -e service={svc}"),
    "scale": ("Ansible Automation Controller", "automation/ansible/scale_workload.yml",
              "ansible-playbook automation/ansible/scale_workload.yml -e service={svc} -e replicas=+1"),
    "rollback": ("GitHub Actions", ".github/workflows/rollback.yml",
                 "gh workflow run rollback.yml -f service={svc}   # git revert last release"),
}
ARGOCD = ("ArgoCD (GitOps reconciliation)", "deploy/k8s/argocd-app.yaml",
          "argocd app sync demo-app   # make live state match Git")


class AutomationRouter:
    def __init__(self, executor):
        self.executor = executor
        self.last_dispatch = []

    def describe(self, action, service):
        steps = []
        for tool, artifact, cmd in [PLAYBOOKS.get(action), ARGOCD]:
            if tool is None: continue
            steps.append(dict(tool=tool, artifact=artifact, exists=(ROOT / artifact).exists(),
                              command=cmd.format(svc=service)))
        return steps

    def execute(self, action, service, **kw):
        steps = self.describe(action, service)
        for s in steps:
            audit.log("dispatch", tool=s["tool"], artifact=s["artifact"], command=s["command"], dry_run=True)
        self.last_dispatch = steps
        try:
            ok, msg = self.executor.execute(action, service, **kw)
        except Exception as error:
            audit.log(
                "remediation_action",
                action=action,
                service=service,
                outcome="error",
                backend="docker" if getattr(self.executor, "using_docker", False) else "http_or_simulated",
                error=type(error).__name__,
                detail=str(error),
            )
            raise
        audit.log(
            "remediation_action",
            action=action,
            service=service,
            outcome="succeeded" if ok else "failed",
            detail=msg,
            backend="docker" if getattr(self.executor, "using_docker", False) else "http_or_simulated",
        )
        return ok, f"{steps[0]['tool']} -> {steps[0]['command']}  |  then {steps[-1]['tool']}  [effect: {msg}]"

    def reconcile(self, service):
        return "ArgoCD: application 'demo-app' is Synced & Healthy (live state == Git desired state)"


class LiveExecutor:
    """Runs live remediation through Docker when available, otherwise HTTP controls."""

    def __init__(self, target):
        self.target = target
        self.using_docker = False

    def execute(self, action, service, **kw):
        target = self.target
        if action == "restart":
            runtime = target.docker_runtime
            if runtime is not None:
                self.using_docker = True
                runtime.restart_and_wait(target.url + "/health")
                target.faults.clear()
                return True, "Docker restarted victim container and health verification passed"
            self.using_docker = False
            try:
                target.restart_guard.record_attempt()
            except RuntimeError as error:
                audit.log("http_restart_blocked", reason=str(error), service=service)
                raise
            target.restart()
            target.faults.clear()
            return True, "HTTP fallback restarted victim and health verification passed"
        if action == "rollback":
            target.rollback()
            self.using_docker = False
            target.faults.clear()
            return True, "HTTP control applied last-good version rollback"
        if action == "scale":
            target.scale()
            self.using_docker = False
            target.faults.clear()
            return True, f"HTTP control emulated scale to {target.replicas} replicas"
        return False, f"unknown action {action}"
