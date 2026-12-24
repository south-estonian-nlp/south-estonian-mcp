from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from vro_mcp.server import _allowed_hosts_from_env, create_server

INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}


def _status(env: dict[str, str], **headers: str) -> int:
    with patch.dict(os.environ, env):
        for name in {"HOST", "MCP_ALLOWED_HOSTS", "MCP_PATH"} - env.keys():
            os.environ.pop(name, None)
        app = create_server(_allowed_hosts_from_env()).streamable_http_app()
    with TestClient(app) as client:
        accept = {"Accept": "application/json, text/event-stream"}
        return client.post("/mcp", json=INITIALIZE, headers=accept | headers).status_code


class HttpHostTests(unittest.TestCase):
    def test_local_server_answers_only_to_local_names(self) -> None:
        for host in ("localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000"):
            self.assertEqual(_status({}, Host=host), 200, host)
        self.assertEqual(_status({}, Host="localhost:8000", Origin="http://localhost:8000"), 200)
        self.assertEqual(_status({}, Host="evil.example"), 421)
        self.assertEqual(_status({}, Host="localhost:8000", Origin="http://evil.example"), 403)

    def test_allowed_hosts_can_be_set_for_a_public_address(self) -> None:
        env = {"HOST": "0.0.0.0", "MCP_ALLOWED_HOSTS": "mcp.example"}
        self.assertEqual(_status(env, Host="mcp.example"), 200)
        self.assertEqual(_status(env, Host="evil.example"), 421)

    def test_hosted_server_accepts_any_host_by_default(self) -> None:
        self.assertEqual(_status({"HOST": "0.0.0.0"}, Host="any.example"), 200)


if __name__ == "__main__":
    unittest.main()
