"""Exercise the desktop consent switch, MCP lifecycle and a real stdio client."""

import asyncio
import importlib.util
import io
import json
import os
import shlex
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

import agent
import agent_reports
import agent_setup
import desktop
import harvest
from export import export

NAMES = {
    "list_apps",
    "sales_summary",
    "acquisition",
    "subscriptions",
    "countries",
    "sync_status",
}


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "AppHarvest Data"
        self.base = self.home / "Library/Application Support/AppHarvest"
        self.base.mkdir(parents=True)
        for module in (agent_reports, desktop, harvest):
            self.enter_patch(patch.multiple(module, ROOT=self.root, BASE=self.base))
        self.enter_patch(patch.object(agent, "PREF", self.base / "allow-mcp-mac"))
        self.session = agent.Session()

    def enter_patch(self, change):
        change.start()
        self.addCleanup(change.stop)

    def rpc(self, method, **params):
        return self.session.dispatch(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )

    def connect(self):
        init = self.rpc("initialize", protocolVersion="2025-06-18")["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertEqual(set(init["capabilities"]), {"tools"})
        self.assertIn("error", self.rpc("tools/list"))
        self.assertIsNone(
            self.session.dispatch(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            )
        )

    def test_consent_revoked_in_connected_session(self):
        self.connect()
        self.assertFalse(agent.enabled())
        self.assertEqual(self.rpc("tools/list")["result"]["tools"], [])
        monitor = desktop.Monitor()
        self.assertTrue(
            monitor.handle({"action": "mcpToggle", "enabled": True})["mcp"]["enabled"]
        )
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, NAMES)
        for t in tools:
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertFalse(t["inputSchema"]["additionalProperties"])
        self.assertEqual(
            self.rpc("tools/call", name="sync_status")["result"]["structuredContent"][
                "status"
            ],
            "missing",
        )
        self.assertFalse(
            monitor.handle({"action": "mcpToggle", "enabled": False})["mcp"]["enabled"]
        )
        with patch.object(agent_reports, "call_tool") as tool:
            self.assertTrue(
                self.rpc("tools/call", name="sync_status")["result"]["isError"]
            )
            tool.assert_not_called()

    def test_modern_discovery_and_version(self):
        meta = {
            agent.PREFIX + "protocolVersion": agent.MODERN,
            agent.PREFIX + "clientInfo": {"name": "client", "version": "1"},
            agent.PREFIX + "clientCapabilities": {},
        }
        result = self.rpc("server/discover", _meta=meta)["result"]
        self.assertIn(agent.MODERN, result["supportedVersions"])
        self.assertEqual(result["resultType"], "complete")
        self.assertEqual(result["_meta"][agent.PREFIX + "serverInfo"], agent.INFO)
        agent_setup.toggle(self.base, True)
        self.assertEqual(len(self.rpc("tools/list", _meta=meta)["result"]["tools"]), 6)
        meta[agent.PREFIX + "protocolVersion"] = "2099-01-01"
        self.assertEqual(self.rpc("tools/list", _meta=meta)["error"]["code"], -32022)
        meta[agent.PREFIX + "protocolVersion"] = {}
        self.assertEqual(self.rpc("tools/list", _meta=meta)["error"]["code"], -32602)

    def test_no_private_errors_or_raw_access(self):
        self.connect()
        agent_setup.toggle(self.base, True)
        for forbidden in ("sync", "query_sql", "read_file", "get_key"):
            self.assertIn("error", self.rpc("tools/call", name=forbidden))
        self.assertIn("error", self.rpc("resources/list"))
        for args in (
            {"path": "/private"},
            {"sql": "SELECT 1"},
            {"app_id": "../secret"},
        ):
            reply = self.rpc("tools/call", name="sales_summary", arguments=args)[
                "result"
            ]
            self.assertTrue(reply["isError"])
            self.assertNotIn(next(iter(args.values())), json.dumps(reply))
        with patch.object(agent_reports, "call_tool", side_effect=Exception("PRIVATE")):
            self.assertNotIn("PRIVATE", str(self.rpc("tools/call", name="sync_status")))
        with patch.object(
            agent_reports, "call_tool", return_value={"x": "a" * agent.OUTPUT_LIMIT}
        ):
            self.assertTrue(agent.report("sync_status", {})["isError"])

        def revoke(*_):
            agent_setup.toggle(self.base, False)
            return {"value": "PRIVATE"}

        with patch.object(agent_reports, "call_tool", side_effect=revoke):
            self.assertNotIn("PRIVATE", str(self.rpc("tools/call", name="sync_status")))

    def test_bad_frames_do_not_end_session(self):
        request = b'{"jsonrpc":"2.0","method":"ping","id":"alive"}\n'
        invalid = b"bad\n\xff\nNaN\n" + b"a" * (agent.LIMIT * 2) + b"\n"
        output = io.BytesIO()
        agent.serve(
            io.BytesIO(
                invalid
                + b'{"jsonrpc":"2.0","method":"notifications/cancelled"}\n'
                + request
            ),
            output,
        )
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(
            [r["error"]["code"] for r in replies[:-1]], [-32700, -32700, -32700, -32600]
        )
        self.assertEqual(replies[-1]["id"], "alive")

    def test_safe_setup_paths_and_switch(self):
        self.assertIn("Invalid", agent_setup.toggle(self.base, "true"))
        agent.PREF.symlink_to(Path(__file__))
        agent_setup.toggle(self.base, True)
        self.assertFalse(agent.enabled())
        agent_setup.toggle(self.base, False)
        self.assertTrue(Path(__file__).is_file())
        with patch.object(agent_setup.subprocess, "run") as copy:
            agent_setup.copy_setup(self.base, "json")
            copy.assert_not_called()
            agent_setup.toggle(self.base, True)
            self.assertEqual(agent.PREF.stat().st_mode & 0o077, 0)
            agent_setup.copy_setup(self.base, "json")
            self.assertEqual(copy.call_args.args[0], ["/usr/bin/pbcopy"])
            setup = json.loads(copy.call_args.kwargs["input"])["mcpServers"][
                "appharvest"
            ]
            self.assertEqual(setup["args"], ["-I", "-B", "-u", str(agent_setup.SCRIPT)])
            with patch.object(sys, "executable", "/a path/with ' quotes/python"):
                self.assertEqual(
                    shlex.split(agent_setup.setup_text("codex")),
                    [
                        "codex",
                        "mcp",
                        "add",
                        "appharvest",
                        "--",
                        sys.executable,
                        *setup["args"],
                    ],
                )

    def test_collection_requires_explicit_write_opt_in(self):
        for args, readonly in (
            ([], True),
            (["--quick"], True),
            (["--allow-analytics-requests"], False),
            (["--quick", "--allow-analytics-requests"], False),
            (["--read-only", "--allow-analytics-requests"], True),
            (["--analytics-only", "--allow-analytics-requests"], True),
            (["--export", "--allow-analytics-requests"], True),
        ):
            with (
                patch.object(sys, "argv", ["harvest.py", *args]),
                patch.object(
                    harvest, "collect", return_value=("finished", "")
                ) as collect,
                patch.object(os, "umask"),
            ):
                harvest.main()
                self.assertIs(collect.call_args.args[1], readonly)

    @unittest.skipUnless(
        importlib.util.find_spec("mcp"),
        "Install the optional mcp test client for stdio integration",
    )
    def test_official_client_over_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        # Exercise the exact isolated command copied by the desktop, with a disposable home.
        env = self.base / "env"
        venv.EnvBuilder(with_pip=False).create(env)
        packages = next((env / "lib").glob("python*/site-packages"))
        (packages / "test.pth").write_text(
            "".join(
                str(Path(p).absolute()) + "\n"
                for p in sys.path
                if p.endswith("site-packages")
            )
        )
        with patch.object(sys, "executable", str(env / "bin/python")):
            command = json.loads(agent_setup.setup_text("json"))["mcpServers"][
                "appharvest"
            ]
        job = harvest.Archive(self.root, None)
        self.addCleanup(job.db.close)
        job.save(
            "apps",
            json.dumps(
                [
                    {
                        "data": [
                            {
                                "id": "123",
                                "type": "apps",
                                "attributes": {"name": "Test Clock", "sku": "PRIVATE"},
                            }
                        ]
                    }
                ]
            ).encode(),
            kind="catalog",
            app="",
            name="apps",
        )
        export(self.root, job.db)

        async def exercise():
            params = StdioServerParameters(**command, env={"HOME": str(self.home)})
            async with (
                stdio_client(params) as (read, write),
                ClientSession(read, write) as client,
            ):
                hello = await client.initialize()
                self.assertEqual(hello.serverInfo.name, "appharvest")
                self.assertEqual((await client.list_tools()).tools, [])
                agent_setup.toggle(self.base, True)
                self.assertEqual(
                    {t.name for t in (await client.list_tools()).tools}, NAMES
                )
                for name in sorted(NAMES):
                    result = await client.call_tool(name, {})
                    self.assertFalse(result.isError, name)
                    self.assertEqual(
                        json.loads(result.content[0].text), result.structuredContent
                    )
                    self.assertNotIn("PRIVATE", result.content[0].text)
                    if name == "list_apps":
                        self.assertIn("Test Clock", result.content[0].text)
                agent_setup.toggle(self.base, False)
                self.assertTrue((await client.call_tool("list_apps", {})).isError)

        asyncio.run(asyncio.wait_for(exercise(), 30))
