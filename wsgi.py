import os

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/")
def home():
    return jsonify(status="ok", service="ai-self-healing-devops", message="Vercel Flask entrypoint is working")


@app.get("/_health")
def health():
    return jsonify(status="ok")


@app.get("/favicon.ico")
def favicon():
    return ("", 204)


@app.errorhandler(Exception)
def handle_error(e):
    return jsonify(error="internal server error", detail=str(e)), 500
