import os
import sys
import traceback
import shutil
from pathlib import Path

os.environ.setdefault("SIMULATED_MODE", "true")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from flask import Flask, jsonify  # noqa: E402

app = Flask(__name__)
_BUILD_ERROR = None


def _build_app():
    # --- Vercel serverless FS is read-only; redirect all data to /tmp ---
    import selfheal.config as C

    TMP_DATA = Path("/tmp/data")
    TMP_DATA.mkdir(parents=True, exist_ok=True)

    C.DATA_DIR = TMP_DATA
    C.KB_PATH = TMP_DATA / "incident_kb.json"
    C.AUDIT_PATH = TMP_DATA / "audit_log.jsonl"

    # Seed the KB in /tmp if the seed file exists in the repo
    kb_seed = Path(BASE_DIR) / "data" / "incident_kb_seed.json"
    if kb_seed.exists() and not C.KB_PATH.exists():
        shutil.copy(str(kb_seed), str(C.KB_PATH))

    from run_dashboard import build, create_app  # noqa: E402
    from selfheal.store import Store  # noqa: E402

    store = Store()
    engine, target = build(mode="sim", store=store)
    flask_app = create_app(engine, target, "sim", store)
    flask_app.template_folder = os.path.join(BASE_DIR, "selfheal", "templates")
    flask_app.static_folder = os.path.join(BASE_DIR, "selfheal", "static")

    return flask_app


try:
    app = _build_app()
except Exception:
    _BUILD_ERROR = traceback.format_exc()
    print(_BUILD_ERROR, file=sys.stderr)


# Debug routes always registered on the final app object
@app.get("/_health")
def health():
    if _BUILD_ERROR:
        return jsonify(status="error", error=_BUILD_ERROR.splitlines()[-1]), 500
    return jsonify(status="ok")


@app.get("/_build-error")
def build_error():
    if _BUILD_ERROR:
        return jsonify(error=_BUILD_ERROR), 500
    return jsonify(error="none"), 200


@app.errorhandler(Exception)
def handle_any_error(e):
    tb = traceback.format_exc()
    return jsonify(error="internal server error", detail=str(e), traceback=tb.splitlines()[-5:]), 500
