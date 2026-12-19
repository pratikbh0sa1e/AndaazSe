"""Loopback Ollama HTTP client. No external redirects or cloud endpoint."""

import http.client
import json
from typing import Any


def request(route: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=120 if body else 2)
    try:
        connection.request(
            "POST" if body else "GET",
            route,
            json.dumps(body) if body else None,
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Ollama request failed")
        result = json.loads(response.read())
        if not isinstance(result, dict):
            raise ValueError("Expected JSON object")
        return result
    finally:
        connection.close()
