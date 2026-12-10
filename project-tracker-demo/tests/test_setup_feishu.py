"""初始化会写入外部资源；验证重试不会重复建 Base 或已有的表。"""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import setup_feishu
from tracker.delivery_sync import TABLE_NAMES


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tables = {}
        self.creates = 0
        self.interrupt = False

    def cli(self, argv, **kwargs):
        args = argv[1:]
        if args[:2] == ["auth", "status"]:
            result = {"identities": {"user": {"available": True}}}
        elif args[:2] == ["base", "+base-create"]:
            self.creates += 1
            self.tables[TABLE_NAMES["requirements"]] = "tblRequirements"
            result = {
                "ok": True,
                "data": {
                    "base": {
                        "base_token": "demo-base",
                        "url": "https://example.invalid/demo",
                    }
                },
            }
        elif args[:2] == ["base", "+table-list"]:
            result = {
                "ok": True,
                "data": {
                    "tables": [{"name": n, "id": i} for n, i in self.tables.items()]
                },
            }
        elif args[:2] == ["base", "+table-create"]:
            name = args[args.index("--name") + 1]
            if name in self.tables:
                self.fail("重复创建已有表：" + name)
            ident = "tbl" + str(len(self.tables))
            self.tables[name] = ident
            if self.interrupt:
                self.interrupt = False
                raise subprocess.TimeoutExpired(argv, 45)
            result = {"ok": True, "data": {"table": {"id": ident}}}
        else:
            self.fail(str(args))
        return SimpleNamespace(stdout=json.dumps(result).encode(), returncode=0)

    def run_setup(self):
        with (
            patch.object(setup_feishu, "ROOT", self.root),
            patch.dict("os.environ", {"FEISHU_CLI_PATH": "official-cli"}, clear=True),
            patch.object(setup_feishu.subprocess, "run", side_effect=self.cli),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            setup_feishu.main()

    def test_nested_base_envelope_and_idempotent_restart(self):
        self.run_setup()
        self.run_setup()
        self.assertEqual(self.creates, 1)
        self.assertEqual(len(self.tables), 8)
        config = json.loads(
            (self.root / ".local/delivery-feishu.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(config["tables"]), 8)
        self.assertIn("FEISHU_DELIVERY_CONFIG", (self.root / ".env").read_text())

    def test_resume_after_remote_create_times_out(self):
        self.interrupt = True
        with self.assertRaises(SystemExit):
            self.run_setup()
        self.assertEqual(len(self.tables), 2)
        self.run_setup()
        self.assertEqual(self.creates, 1)
        self.assertEqual(len(self.tables), 8)


if __name__ == "__main__":
    unittest.main()
