import os

os.environ.setdefault("SIMULATED_MODE", "true")

from run_dashboard import build, create_app  # noqa: E402
from selfheal.store import Store  # noqa: E402

store = Store()
engine, target = build(mode="sim", store=store)
app = create_app(engine, target, "sim", store)
