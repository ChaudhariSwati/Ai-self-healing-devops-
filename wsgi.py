import os
import sys
import traceback

os.environ.setdefault("SIMULATED_MODE", "true")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from flask import Flask, jsonify  # noqa: E402

app = Flask(__name__)
_BUILD_ERROR = None


def _build_app():
    from run_dashboard import build, create_app  # noqa: E402
    from selfheal.store import Store  # noqa: E402

    store = Store()
    engine, target = build(mode="sim", store=store)
    flask_app = create_app(engine, target, "sim", store)
    flask_app.template_folder = os.path.join(BASE_DIR, "selfheal", "templates")
    flask_app.static_folder = os.path.join(BASE_DIR, "selfheal", "static")

    @flask_app.get("/favicon.ico")
    def favicon():
        return ("", 204)

    @flask_app.errorhandler(500)
    def server_error(e):
        return jsonify(error="internal server error"), 500

    @flask_app.errorhandler(404)
    def not_found(e):
        return jsonify(error="not found"), 404

    return flask_app


try:
    app = _build_app()
except Exception:
    _BUILD_ERROR = traceback.format_exc()
    print(_BUILD_ERROR, file=sys.stderr)

    @app.get("/favicon.ico")
    def favicon():
        return ("", 204)

    @app.errorhandler(Exception)
    def handle_any_error(e):
        return jsonify(error="internal server error", detail=str(e)), 500

    @app.errorhandler(404)
    def not_found(e):
        return jsonify(error="not found"), 404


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
