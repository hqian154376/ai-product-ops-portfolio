import copy
import unittest
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from tracker.web import make_app
from tracker.delivery_sync import DeliverySync, SCHEMAS, encode, decode
from tracker.feishu import FeishuError


class MemoryTables:
    url = "https://example.invalid/demo"

    def __init__(self):
        self.rows = {k: {} for k in SCHEMAS}
        self.fail = False

    def read(self, kind):
        if self.fail:
            raise FeishuError("模拟网络不可用")
        return copy.deepcopy(self.rows[kind])

    def write(self, kind, item):
        if self.fail:
            raise FeishuError("模拟网络不可用")
        self.rows[kind][item["id"]] = decode(kind, encode(kind, item))


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = make_app(
            directory=self.directory.name,
            adapter_factory=lambda: None,
            delivery_factory=lambda: None,
            release_token="test",
        )
        self.client = TestClient(self.app)
        self.table = MemoryTables()
        self.sync = DeliverySync(self.app.state.workspace, lambda: self.table)

    def state(self):
        return self.client.get("/api/workspace").json()

    def cmd(self, action, ident="", **data):
        return self.client.post(
            "/api/workspace/actions",
            json={
                "action": action,
                "id": ident,
                "revision": self.state()["revision"],
                "data": data,
            },
        )

    def req(self, ident="R-101"):
        return next(r for r in self.state()["requirements"] if r["id"] == ident)

    def test_persistent_progress_and_stale_revision(self):
        revision = self.state()["revision"]
        r = self.req()
        data = dict(
            owner="周宁",
            forecast="2026-12-16",
            status="进行中",
            done=[t["id"] for t in r["tasks"]],
            note="接口联调完成",
        )
        self.assertEqual(self.cmd("progress", r["id"], **data).status_code, 200)
        self.assertEqual(self.req()["ddl"], "2026-12-11")
        stale = self.client.post(
            "/api/workspace/actions",
            json={
                "action": "progress",
                "id": r["id"],
                "revision": revision,
                "data": data,
            },
        )
        self.assertEqual(stale.status_code, 409)
        restarted = TestClient(
            make_app(
                directory=self.directory.name,
                adapter_factory=lambda: None,
                delivery_factory=lambda: None,
            )
        )
        self.assertEqual(
            restarted.get("/api/workspace").json()["requirements"][0]["notes"][0][
                "text"
            ],
            "接口联调完成",
        )

    def test_readiness_and_no_intern_approval(self):
        self.assertEqual(self.cmd("acceptance", "R-101").status_code, 409)
        r = self.req()
        self.cmd(
            "progress",
            r["id"],
            owner=r["owner"],
            forecast=r["forecast"],
            status="进行中",
            done=[t["id"] for t in r["tasks"]],
            note="全部执行任务完成",
        )
        self.assertEqual(self.cmd("acceptance", "R-101").status_code, 200)
        self.assertEqual(self.req()["status"], "待验收")
        self.assertEqual(self.cmd("acceptance", "R-101").status_code, 409)
        self.assertEqual(
            self.cmd(
                "progress",
                "R-101",
                owner="周宁",
                forecast="2026-12-10",
                status="已验收",
                done=[],
                note="越权测试",
            ).status_code,
            422,
        )

    def test_cycles_dates_and_backlog(self):
        self.assertEqual(
            self.cmd("dependencies", "R-101", deps=["R-102"]).status_code, 409
        )
        self.assertEqual(
            self.cmd("dependencies", "R-101", deps=["R-201"]).status_code, 409
        )
        self.assertEqual(
            self.cmd(
                "new-task", "R-101", name="验收记录", owner="温禾", date="bad"
            ).status_code,
            422,
        )
        created = self.cmd(
            "new-requirement",
            p="P-101",
            name="新增需求",
            owner="林可",
            priority="P1",
            forecast="2026-12-20",
            ddl="2026-12-22",
            standard="关键场景走查通过",
        ).json()
        self.assertFalse(created["committed"])
        self.assertEqual(created["status"], "待评审")
        self.assertEqual(
            self.cmd(
                "new-task",
                created["id"],
                name="拆分任务",
                owner="林可",
                date="2026-12-19",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.cmd(
                "new-milestone",
                p="P-101",
                name="试用验收",
                date="2026-12-23",
                reqs=[created["id"]],
            ).status_code,
            200,
        )

    def test_issue_closure_requires_action_and_confirmation(self):
        self.assertEqual(
            self.cmd("close-issue", "I-01", resolution="已处理").status_code, 409
        )
        self.cmd("issue-follow", "I-01", note="接口已提供，完成调用核对", done=True)
        self.assertEqual(
            self.cmd("close-issue", "I-01", resolution="接口联调完成").status_code, 200
        )
        i = next(x for x in self.state()["issues"] if x["id"] == "I-01")
        self.assertEqual(i["status"], "处理中")
        self.assertTrue(i["closeRequested"])

    def test_release_links_failed_staging_and_idempotency(self):
        def post(
            pid,
            version,
            result="success",
            environment="production",
            ids=None,
            at="2090-01-01T00:00:00Z",
        ):
            return self.client.post(
                "/api/releases",
                headers={"Authorization": "Bearer test"},
                json=dict(
                    project_id="P-101",
                    version=version,
                    result=result,
                    pipeline_id=pid,
                    environment=environment,
                    released_at=at,
                    requirement_ids=ids or ["R-103"],
                ),
            )

        self.assertEqual(post("a", "3.0").status_code, 200)
        self.assertFalse(post("a", "3.0").json()["inserted"])
        self.assertEqual(post("a", "3.0", ids=["R-104"]).status_code, 409)
        self.assertEqual(post("cross", "4.0", ids=["R-201"]).status_code, 409)
        post("b", "4.0", "failed", at="2090-01-02T00:00:00Z")
        post("c", "5.0", environment="staging", at="2090-01-03T00:00:00Z")
        p = self.state()["projects"][0]
        self.assertEqual(p["version"], "3.0")
        self.assertEqual(p["lastResult"], "failed")
        self.assertEqual(
            next(x for x in self.state()["releases"] if x["pipeline_id"] == "a")[
                "reqs"
            ],
            ["R-103"],
        )

    def test_sync_roundtrip_and_retry(self):
        self.table.fail = True
        self.sync.run()
        self.assertTrue(self.state()["sync"]["pending"])
        self.table.fail = False
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertFalse(self.state()["sync"]["pending"])
        self.table.rows["tasks"]["R-101-T3"]["done"] = True
        self.table.rows["requirements"]["R-101"]["forecast"] = "2026-12-12"
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertTrue(all(t["done"] for t in self.req()["tasks"]))
        self.assertEqual(self.req()["forecast"], "2026-12-12")
        self.table.rows["projects"]["P-101"]["progress"] = "78"
        self.sync.run()
        self.assertEqual(self.state()["projects"][0]["progress"], 78)

    def test_simultaneous_edits_surface_conflict(self):
        self.sync.run()
        self.cmd("follow", "R-101", note="本地沟通记录")
        self.table.rows["requirements"]["R-101"]["owner"] = "林可"
        self.sync.run()
        self.assertIn("冲突", self.state()["sync"]["error"])
        self.assertEqual(self.req()["owner"], "周宁")
        self.sync.keep_local("requirements", "R-101", self.state()["revision"])
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertEqual(self.table.rows["requirements"]["R-101"]["owner"], "周宁")

    def test_change_confirmation_is_applied_once(self):
        self.sync.run()
        self.table.rows["changes"]["CR-01"].update(
            status="已批准", confirmedBy="周经理"
        )
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertEqual(self.req("R-102")["ddl"], "2026-12-15")
        count = len(self.state()["logs"])
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertEqual(len(self.state()["logs"]), count)

    def test_invalid_import_rolls_back(self):
        self.sync.run()
        self.table.rows["requirements"]["R-101"]["owner"] = "林可"
        self.table.rows["requirements"]["R-102"]["deps"] = ["R-102"]
        self.sync.run()
        self.assertTrue(self.state()["sync"]["error"])
        self.assertEqual(self.req()["owner"], "周宁")

    def test_acceptance_from_feishu_and_wrong_confirmer(self):
        self.sync.run()
        r = self.req("R-103")
        self.cmd("acceptance", r["id"])
        self.sync.run()
        self.table.rows["requirements"][r["id"]].update(
            status="已验收", confirmedBy="其他人"
        )
        self.sync.run()
        self.assertEqual(self.req(r["id"])["status"], "待验收")
        self.table.rows["requirements"][r["id"]]["confirmedBy"] = "周经理"
        self.sync.run()
        self.assertEqual(self.state()["sync"]["error"], "")
        self.assertEqual(self.req(r["id"])["status"], "已验收")


if __name__ == "__main__":
    unittest.main()
