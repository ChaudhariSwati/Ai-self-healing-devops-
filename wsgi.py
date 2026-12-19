import os
from flask import jsonify

os.environ.setdefault("SIMULATED_MODE", "true")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

from run_dashboard import build, create_app  # noqa: E402
from selfheal.store import Store  # noqa: E402

store = Store()
engine, target = build(mode="sim", store=store)
app = create_app(engine, target, "sim", store)

app.template_folder = os.path.join(BASE_DIR, "selfheal", "templates")
app.static_folder = os.path.join(BASE_DIR, "selfheal", "static")


@app.get("/favicon.ico")
def favicon():
    return ("", 204)


@app.errorhandler(500)
def server_error(e):
    return jsonify(error="internal server error"), 500


@app.errorhandler(404)
def not_found(e):
    return jsonify(error="not found"), 404
