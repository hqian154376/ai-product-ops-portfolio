"""交付工作区：服务器校验、事务、审计与持久化同步队列。"""

import json
import uuid
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import Text, ProjectId
from .store import ROOT, Conflict


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewRequirement(Input):
    p: ProjectId
    name: Text
    owner: Text
    priority: Literal["P0", "P1", "P2"]
    forecast: date
    ddl: date
    standard: Text


class Progress(Input):
    owner: Text
    forecast: date
    status: Literal["待评审", "待开始", "进行中", "待验收"]
    done: list[str] = Field(max_length=100)
    note: Text


class Follow(Input):
    note: Text
    done: bool = False


class NewIssue(Input):
    req: ProjectId
    type: Literal["问题", "风险"]
    severity: Literal["高", "中", "低"]
    name: Text
    owner: Text
    due: date
    impact: Text
    action: Text


class NewChange(Input):
    req: ProjectId
    field: Literal["ddl", "scope"]
    value: date
    reason: Text


class CloseIssue(Input):
    resolution: Text


class NewTask(Input):
    name: Text
    owner: Text
    date: date


class Dependencies(Input):
    deps: list[ProjectId] = Field(max_length=100)


class NewMilestone(Input):
    p: ProjectId
    name: Text
    date: date
    reqs: list[ProjectId] = Field(min_length=1, max_length=100)


class Revision(Input):
    revision: int = Field(ge=0)


class Command(Revision):
    action: Literal[
        "new-requirement",
        "progress",
        "follow",
        "issue-follow",
        "new-issue",
        "new-change",
        "acceptance",
        "close-issue",
        "new-task",
        "dependencies",
        "new-milestone",
    ]
    id: str = ""
    data: dict = Field(default_factory=dict)


MODELS = {
    "new-requirement": NewRequirement,
    "progress": Progress,
    "follow": Follow,
    "issue-follow": Follow,
    "new-issue": NewIssue,
    "new-change": NewChange,
    "acceptance": Input,
    "close-issue": CloseIssue,
    "new-task": NewTask,
    "dependencies": Dependencies,
    "new-milestone": NewMilestone,
}
KINDS = ("requirements", "issues", "milestones", "changes")


class Workspace:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS delivery_entity (
                  kind TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,
                  PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS delivery_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS delivery_audit (
                  seq INTEGER PRIMARY KEY,at TEXT NOT NULL,text TEXT NOT NULL,
                  actor TEXT NOT NULL,before_json TEXT,after_json TEXT);
                CREATE TABLE IF NOT EXISTS delivery_queue (
                  kind TEXT NOT NULL,id TEXT NOT NULL,revision INTEGER NOT NULL,error TEXT NOT NULL DEFAULT '',
                  PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS delivery_remote (
                  kind TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS release_requirement (
                  project_id TEXT,environment TEXT,pipeline_id TEXT,requirement_id TEXT,
                  PRIMARY KEY(project_id,environment,pipeline_id,requirement_id),
                  FOREIGN KEY(project_id,environment,pipeline_id)
                    REFERENCES receipt(project_id,environment,pipeline_id));
            """)
        with store.connection(write=True) as db:
            if not db.execute(
                "SELECT 1 FROM delivery_meta WHERE key='revision'"
            ).fetchone():
                seed = json.loads(
                    (ROOT / "examples/workspace.json").read_text(encoding="utf-8")
                )
                for kind in KINDS:
                    for item in seed[kind]:
                        if kind == "requirements" and item["status"] == "已验收":
                            item["confirmedBy"] = item["reviewer"]
                        if kind == "changes":
                            item["approver"] = "周经理"
                        self.put(db, kind, item)
                self.meta(db, "revision", "1")
                self.audit(
                    db,
                    "建立交付工作区，预置需求与协作样例（虚构数据）",
                    None,
                    None,
                    "系统",
                )
            if not self.meta(db, "sample_extension_v1"):
                seed = json.loads(
                    (ROOT / "examples/workspace.json").read_text(encoding="utf-8")
                )
                for item in seed["requirements"]:
                    if (
                        item["p"] in ("P-104", "P-105", "P-106")
                        and not db.execute(
                            "SELECT 1 FROM delivery_entity WHERE kind='requirements' AND id=?",
                            (item["id"],),
                        ).fetchone()
                    ):
                        if item["status"] == "已验收":
                            item["confirmedBy"] = item["reviewer"]
                        self.put(db, "requirements", item)
                self.meta(db, "sample_extension_v1", "1")

    @staticmethod
    def meta(db, key, value=None):
        if value is not None:
            db.execute(
                "INSERT INTO delivery_meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
        row = db.execute(
            "SELECT value FROM delivery_meta WHERE key=?", (key,)
        ).fetchone()
        return row[0] if row else ""

    @staticmethod
    def get(db, kind, ident):
        row = db.execute(
            "SELECT payload FROM delivery_entity WHERE kind=? AND id=?", (kind, ident)
        ).fetchone()
        if not row:
            raise KeyError(ident)
        return json.loads(row[0])

    def put(self, db, kind, item, queue=True):
        db.execute(
            "INSERT INTO delivery_entity VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
            (kind, item["id"], json.dumps(item, ensure_ascii=False)),
        )
        if queue:
            db.execute(
                "INSERT INTO delivery_queue(kind,id,revision) VALUES (?,?,1) ON CONFLICT(kind,id) DO UPDATE SET revision=revision+1,error=''",
                (kind, item["id"]),
            )

    @staticmethod
    def audit(db, text, before, after, actor="何倩 · 项目运营实习生"):
        db.execute(
            "INSERT INTO delivery_audit(at,text,actor,before_json,after_json) VALUES (?,?,?,?,?)",
            (
                stamp(),
                text,
                actor,
                json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False),
            ),
        )

    def ready(self, db, r):
        if (
            not r["committed"]
            or not r["tasks"]
            or any(not t["done"] for t in r["tasks"])
        ):
            raise Conflict("提验收前须进入本期范围且完成全部执行任务。")
        if any(
            self.get(db, "requirements", i)["status"] != "已验收" for i in r["deps"]
        ):
            raise Conflict("仍存在未验收的前置需求。")
        for row in db.execute(
            "SELECT payload FROM delivery_entity WHERE kind='issues'"
        ):
            issue = json.loads(row[0])
            if (
                issue["req"] == r["id"]
                and issue["type"] == "问题"
                and issue["status"] != "已关闭"
            ):
                raise Conflict("仍存在未关闭的阻塞问题。")

    def apply(self, command):
        data = (
            MODELS[command.action].model_validate(command.data).model_dump(mode="json")
        )
        a, ident = command.action, command.id
        with self.store.connection(write=True) as db:
            if int(self.meta(db, "revision")) != command.revision:
                raise Conflict("数据已更新，请刷新后核对再提交；本次未覆盖他人的修改。")
            kind = "requirements"
            if a in ("new-issue", "issue-follow", "close-issue"):
                kind = "issues"
            if a == "new-change":
                kind = "changes"
            if a == "new-milestone":
                kind = "milestones"
            before = None
            if a.startswith("new-") and a != "new-task":
                prefix = {
                    "requirements": "R",
                    "issues": "I",
                    "changes": "CR",
                    "milestones": "M",
                }[kind]
                item = {"id": prefix + "-" + uuid.uuid4().hex[:10], **data}
                if a == "new-requirement":
                    self.store.require_project(db, data["p"])
                    item.update(
                        reviewer="周经理",
                        plan=data["forecast"],
                        committed=False,
                        status="待评审",
                        deps=[],
                        tasks=[],
                    )
                elif a == "new-issue":
                    self.get(db, "requirements", data["req"])
                    item.update(status="处理中", actionDone=False)
                elif a == "new-change":
                    r = self.get(db, "requirements", data["req"])
                    if data["field"] == "scope" and r["committed"]:
                        raise Conflict("该需求已在本期范围内。")
                    item.update(status="待确认", by="何倩", approver="周经理")
                else:
                    self.store.require_project(db, data["p"])
                    if any(
                        self.get(db, "requirements", x)["p"] != data["p"]
                        for x in data["reqs"]
                    ):
                        raise Conflict("里程碑只能关联同一项目的需求。")
                    item.update(confirmed=False)
            else:
                item = self.get(db, kind, ident)
                before = json.loads(json.dumps(item))
                if a in ("progress", "new-task", "dependencies") and (
                    item["status"] == "已验收" or item.get("acceptanceRequested")
                ):
                    raise Conflict(
                        "已验收或已提验收需求不可直接更改执行内容，请先登记变更。"
                    )
                if a == "progress":
                    if not item["committed"] and data["status"] != "待评审":
                        raise Conflict(
                            "后续需求池须先经范围变更确认，才能进入本期执行状态。"
                        )
                    if set(data["done"]) - {t["id"] for t in item["tasks"]}:
                        raise Conflict("存在不属于该需求的任务。")
                    item.update({k: data[k] for k in ("owner", "forecast", "status")})
                    for t in item["tasks"]:
                        t["done"] = t["id"] in data["done"]
                    if item["status"] == "待验收":
                        self.ready(db, item)
                    item.setdefault("notes", []).insert(
                        0, {"at": stamp(), "text": data["note"]}
                    )
                elif a in ("follow", "issue-follow"):
                    item.setdefault("notes", []).insert(
                        0, {"at": stamp(), "text": data["note"]}
                    )
                    if a == "issue-follow" and data["done"]:
                        item["actionDone"] = True
                elif a == "acceptance":
                    if item["status"] == "已验收" or item.get("acceptanceRequested"):
                        raise Conflict("该需求已验收或已提交验收申请。")
                    self.ready(db, item)
                    item.update(acceptanceRequested=True, status="待验收")
                elif a == "close-issue":
                    if item["status"] == "已关闭" or item.get("closeRequested"):
                        raise Conflict("该事项已关闭或已提交关闭申请。")
                    if not item["actionDone"]:
                        raise Conflict("请先记录已完成的处理行动，再申请关闭。")
                    item.update(closeRequested=True, resolution=data["resolution"])
                elif a == "new-task":
                    if len(item["tasks"]) >= 100:
                        raise Conflict("每项需求最多拆分 100 项任务。")
                    item["tasks"].append(
                        {"id": "T-" + uuid.uuid4().hex[:10], **data, "done": False}
                    )
                elif a == "dependencies":
                    for dep in data["deps"]:
                        if self.get(db, "requirements", dep)["p"] != item["p"]:
                            raise Conflict("前置需求须属于同一项目。")

                    def visit(rid, seen):
                        if rid == ident:
                            raise Conflict("依赖形成循环，请调整前置需求。")
                        if rid not in seen:
                            seen.add(rid)
                            for child in self.get(db, "requirements", rid)["deps"]:
                                visit(child, seen)

                    for dep in data["deps"]:
                        visit(dep, set())
                    item["deps"] = list(dict.fromkeys(data["deps"]))
            self.put(db, kind, item)
            self.meta(db, "revision", command.revision + 1)
            labels = {
                "progress": "更新进展",
                "follow": "登记跟进",
                "issue-follow": "跟进处理",
                "acceptance": "提交验收",
                "close-issue": "申请关闭",
                "dependencies": "调整依赖",
                "new-task": "拆分执行任务",
            }
            self.audit(
                db,
                item["id"]
                + " · "
                + labels.get(
                    a,
                    "新增"
                    + {
                        "requirements": "需求",
                        "issues": "协作事项",
                        "changes": "变更申请",
                        "milestones": "里程碑",
                    }[kind],
                ),
                before,
                item,
            )
        return item

    def snapshot(self):
        with self.store.connection() as db:
            db.execute("BEGIN")
            result = {k: [] for k in KINDS}
            for row in db.execute("SELECT * FROM delivery_entity ORDER BY rowid"):
                result[row["kind"]].append(json.loads(row["payload"]))
            result["projects"] = []
            for p in db.execute("SELECT * FROM project ORDER BY id"):
                release = self.store.projection(db, p["id"], "production")
                result["projects"].append(
                    {
                        **dict(p),
                        "ddl": p["due"],
                        "goal": p["next_step"],
                        "version": release["version"] or "尚未发布",
                        "lastResult": release["result"],
                    }
                )
            result["releases"] = []
            for r in db.execute(
                "SELECT * FROM receipt ORDER BY released_at,pipeline_id"
            ):
                links = [
                    x[0]
                    for x in db.execute(
                        "SELECT requirement_id FROM release_requirement WHERE project_id=? AND environment=? AND pipeline_id=?",
                        (r["project_id"], r["environment"], r["pipeline_id"]),
                    )
                ]
                result["releases"].append(
                    {
                        "p": r["project_id"],
                        "version": r["version"],
                        "result": "成功" if r["result"] == "success" else "失败",
                        "environment": r["environment"],
                        "pipeline_id": r["pipeline_id"],
                        "date": r["released_at"],
                        "reqs": links,
                    }
                )
            result["logs"] = [
                dict(x)
                for x in db.execute(
                    "SELECT seq,at,text,actor FROM delivery_audit ORDER BY seq DESC LIMIT 100"
                )
            ]
            result["revision"] = int(self.meta(db, "revision"))
            result["sync"] = {
                "lastSuccess": self.meta(db, "last_sync"),
                "error": self.meta(db, "sync_error"),
                "pending": [
                    dict(x)
                    for x in db.execute("SELECT * FROM delivery_queue ORDER BY kind,id")
                ],
            }
            return result
