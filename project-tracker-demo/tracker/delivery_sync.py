"""飞书业务列适配与三方比较。只同步专用演示表，不读取邮箱或聊天。"""

import json
import os
import subprocess
import threading
from pathlib import Path

from pydantic import ValidationError, TypeAdapter

from .feishu import FeishuError, _text
from .store import Conflict
from .models import ProjectFields, ProjectId
from .workspace import (
    KINDS,
    NewRequirement,
    NewIssue,
    NewChange,
    NewTask,
    NewMilestone,
    stamp,
)

SCHEMAS = {
    "requirements": {
        "id": "需求编号",
        "p": "项目编号",
        "name": "需求名称",
        "owner": "负责人",
        "reviewer": "验收人",
        "priority": "优先级",
        "plan": "原计划完成",
        "forecast": "预计完成",
        "ddl": "硬性DDL",
        "status": "状态",
        "committed": "本期范围",
        "deps": "前置需求",
        "standard": "验收标准",
        "acceptanceRequested": "已提验收",
        "confirmedBy": "确认人",
        "notes": "跟进记录",
    },
    "tasks": {
        "id": "任务编号",
        "req": "需求编号",
        "name": "任务名称",
        "owner": "执行人",
        "date": "计划完成",
        "done": "已完成",
    },
    "issues": {
        "id": "事项编号",
        "req": "需求编号",
        "type": "类型",
        "name": "事项名称",
        "owner": "处理人",
        "due": "解决日期",
        "severity": "影响程度",
        "status": "状态",
        "impact": "交付影响",
        "action": "下一行动",
        "actionDone": "行动已完成",
        "closeRequested": "已申请关闭",
        "resolution": "关闭依据",
        "confirmedBy": "确认人",
        "notes": "跟进记录",
    },
    "milestones": {
        "id": "里程碑编号",
        "p": "项目编号",
        "name": "节点名称",
        "date": "计划日期",
        "reqs": "关联需求",
        "confirmed": "已确认",
        "confirmedBy": "确认人",
    },
    "changes": {
        "id": "申请编号",
        "req": "需求编号",
        "field": "变更字段",
        "value": "申请值",
        "reason": "原因影响",
        "status": "状态",
        "by": "申请人",
        "approver": "指定确认人",
        "confirmedBy": "确认人",
    },
    "projects": {
        "id": "项目编号",
        "name": "项目名称",
        "owner": "负责人",
        "stage": "阶段",
        "progress": "人工进度",
        "milestone": "当前里程碑",
        "ddl": "项目DDL",
        "risk": "风险",
        "next_step": "下一步",
        "version": "当前正式版本",
        "lastResult": "最近发布结果",
    },
    "releases": {
        "id": "回执编号",
        "p": "项目编号",
        "version": "发布版本",
        "environment": "环境",
        "result": "结果",
        "date": "发布时间",
        "reqs": "关联需求",
        "pipeline_id": "流水线编号",
    },
    "logs": {"id": "记录编号", "at": "时间", "text": "操作记录", "actor": "记录人"},
}
TABLE_NAMES = {
    "requirements": "需求台账",
    "tasks": "执行任务",
    "issues": "风险与问题",
    "milestones": "里程碑",
    "changes": "变更申请",
    "projects": "项目汇总",
    "releases": "发布历史",
    "logs": "操作记录",
}
BOOLS = {
    "committed",
    "acceptanceRequested",
    "done",
    "actionDone",
    "closeRequested",
    "confirmed",
    "applied",
}
LISTS = {"deps", "reqs"}


def encode(kind, item):
    result = {}
    for key, label in SCHEMAS[kind].items():
        value = item.get(
            key, [] if key in LISTS or key == "notes" else False if key in BOOLS else ""
        )
        if key in BOOLS:
            value = "是" if value else "否"
        elif key in LISTS:
            value = ",".join(value)
        elif key == "notes":
            value = json.dumps(value, ensure_ascii=False)
        result[label] = str(value)
    return result


def decode(kind, fields):
    result = {}
    for key, label in SCHEMAS[kind].items():
        value = _text(fields.get(label))
        if key in BOOLS:
            if value not in ("", "是", "否"):
                raise FeishuError(f"{label} 须填写 是 或 否。")
            value = value == "是"
        elif key in LISTS:
            value = [
                x.strip() for x in value.replace("，", ",").split(",") if x.strip()
            ]
        elif key == "notes":
            try:
                value = json.loads(value or "[]")
                if not isinstance(value, list) or any(
                    not isinstance(x, dict)
                    or set(x) != {"at", "text"}
                    or not all(isinstance(v, str) for v in x.values())
                    for x in value
                ):
                    raise ValueError
            except ValueError:
                raise FeishuError(
                    "跟进记录格式异常，请保留系统生成的 JSON 数组。"
                ) from None
        if value != "" or key in ("confirmedBy",):
            result[key] = value
    return result


def canonical(item):
    # Missing optional values and empty/default cells are equivalent on both sides.
    return json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class DeliveryTables:
    def __init__(self, cli, config):
        self.cli, self.config = cli, config
        self.url = config.get("url", "")
        self.rows_cache = {}

    @classmethod
    def from_env(cls):
        cli = os.getenv("FEISHU_CLI_PATH", "").strip()
        path = os.getenv("FEISHU_DELIVERY_CONFIG", "").strip()
        if not path:
            return None
        try:
            config = json.loads(Path(path).read_text(encoding="utf-8"))
            if (
                not cli
                or not config.get("base_token")
                or not all(config.get("tables", {}).get(k) for k in SCHEMAS)
            ):
                raise ValueError
            return cls(cli, config)
        except (OSError, ValueError):
            raise FeishuError(
                "飞书交付工作区配置不完整，请运行初始化脚本并重启。"
            ) from None

    def call(self, command, kind, *args):
        try:
            reply = subprocess.run(
                [
                    self.cli,
                    "base",
                    command,
                    "--as",
                    "user",
                    "--base-token",
                    self.config["base_token"],
                    "--table-id",
                    self.config["tables"][kind],
                    "--format",
                    "json",
                    *args,
                ],
                capture_output=True,
                timeout=25,
            )
            payload = json.loads(reply.stdout)
            if reply.returncode or not payload.get("ok"):
                raise ValueError
            return payload["data"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            raise FeishuError(
                "飞书调用失败：请确认 CLI 用户授权有效且协作表可访问；本地修改已保留。"
            ) from None

    def read(self, kind):
        offset, result = 0, {}
        while True:
            page = self.call(
                "+record-list", kind, "--offset", str(offset), "--limit", "100"
            )
            for rid, values in zip(page["record_id_list"], page["data"], strict=True):
                fields = dict(zip(page["fields"], values, strict=True))
                if not any(v not in (None, "", []) for v in values):
                    continue
                item = decode(kind, fields)
                ident = item.get("id")
                if not ident or ident in result:
                    raise FeishuError(
                        f"{TABLE_NAMES[kind]}存在空编号或重复编号，请修正后同步。"
                    )
                result[ident] = item
                self.rows_cache[kind, ident] = (rid, fields)
            if not page.get("has_more"):
                return result
            if not page["data"]:
                raise FeishuError("飞书分页异常。")
            offset += len(page["data"])

    def write(self, kind, item):
        fields = encode(kind, item)
        cached = self.rows_cache.get((kind, item["id"]))
        if cached and all(_text(cached[1].get(k)) == v for k, v in fields.items()):
            return
        args = ["--json", json.dumps(fields, ensure_ascii=False)]
        if cached:
            args += ["--record-id", cached[0]]
        self.call("+record-upsert", kind, *args)


class DeliverySync:
    def __init__(self, workspace, factory=DeliveryTables.from_env):
        self.workspace, self.factory = workspace, factory
        self.lock = threading.Lock()
        self.wake, self.stop = threading.Event(), threading.Event()
        self.running = False

    def start(self):
        self.thread = threading.Thread(
            target=self.loop, name="delivery-sync", daemon=True
        )
        self.thread.start()

    def loop(self):
        while not self.stop.is_set():
            self.wake.wait(60)
            self.wake.clear()
            if not self.stop.is_set():
                self.run()

    def run(self):
        if not self.lock.acquire(blocking=False):
            return
        self.running = True
        try:
            adapter = self.factory()
            if adapter is None:
                return
            self.synchronize(adapter)
        except (
            FeishuError,
            Conflict,
            ValidationError,
            KeyError,
            ValueError,
            TypeError,
        ) as e:
            error = (
                str(e)
                if isinstance(e, (FeishuError, Conflict))
                else "飞书数据不符合交付规则，请检查字段、关联编号与确认条件。"
            )
            with self.workspace.store.connection(write=True) as db:
                self.workspace.meta(db, "sync_error", error)
        except Exception:
            with self.workspace.store.connection(write=True) as db:
                self.workspace.meta(
                    db, "sync_error", "同步中断，本地记录已保留，请重试或检查服务日志。"
                )
        finally:
            self.running = False
            self.lock.release()

    def synchronize(self, adapter):
        w = self.workspace
        remote = {k: adapter.read(k) for k in (*KINDS, "tasks", "projects")}
        for req in remote["requirements"].values():
            req["tasks"] = [
                t.copy() for t in remote["tasks"].values() if t["req"] == req["id"]
            ]
            for t in req["tasks"]:
                t.pop("req")
        for t in remote["tasks"].values():
            if t["req"] not in remote["requirements"]:
                raise FeishuError("执行任务引用了不存在的需求。")
        snapshot = w.snapshot()
        pending = {
            (x["kind"], x["id"]): x["revision"] for x in snapshot["sync"]["pending"]
        }
        # Merge is atomic locally. Any remotely invalid relation rolls back the whole import.
        with w.store.connection(write=True) as db:
            pending = {
                (r["kind"], r["id"]): r["revision"]
                for r in db.execute("SELECT * FROM delivery_queue")
            }
            changed = False
            for ident, incoming in remote["projects"].items():
                fields = ProjectFields.model_validate(
                    {
                        **{
                            k: incoming[k]
                            for k in ProjectFields.model_fields
                            if k != "due"
                        },
                        "due": incoming["ddl"],
                    }
                ).model_dump(mode="json")
                old = w.store.require_project(db, ident)
                current = {k: old[k] for k in ProjectFields.model_fields}
                baseline = db.execute(
                    "SELECT payload FROM delivery_remote WHERE kind='projects' AND id=?",
                    (ident,),
                ).fetchone()
                if (
                    baseline
                    and canonical(fields) != baseline[0]
                    and canonical(current) != baseline[0]
                    and fields != current
                ):
                    raise Conflict(
                        "项目人工字段在两端同时修改，请核对飞书与 Web 项目记录后重试。"
                    )
                if baseline and canonical(fields) != baseline[0] and fields != current:
                    w.store.upsert(db, ident, fields, "飞书协作更新")
                    w.audit(db, ident + " · 飞书项目更新", current, fields, "飞书同步")
                    changed = True
            for kind in KINDS:
                for ident, incoming in remote[kind].items():
                    incoming = self.normalize(kind, incoming)
                    oldrow = db.execute(
                        "SELECT payload FROM delivery_entity WHERE kind=? AND id=?",
                        (kind, ident),
                    ).fetchone()
                    old = json.loads(oldrow[0]) if oldrow else None
                    baseline = db.execute(
                        "SELECT payload FROM delivery_remote WHERE kind=? AND id=?",
                        (kind, ident),
                    ).fetchone()
                    raw = canonical(incoming)
                    if (kind, ident) in pending:
                        if old and canonical(self.normalize(kind, old)) == raw:
                            db.execute(
                                "DELETE FROM delivery_queue WHERE kind=? AND id=?",
                                (kind, ident),
                            )
                            db.execute(
                                "INSERT INTO delivery_remote VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
                                (kind, ident, raw),
                            )
                            continue
                        # First sync of colliding IDs and concurrent changes require human reconciliation.
                        if (baseline and baseline[0] != raw) or (
                            not baseline
                            and old
                            and canonical(self.normalize(kind, old)) != raw
                        ):
                            db.execute(
                                "UPDATE delivery_queue SET error='飞书与本地同时变更，请核对后在飞书恢复上次值或保留本地值，再重试' WHERE kind=? AND id=?",
                                (kind, ident),
                            )
                            continue
                        db.execute(
                            "UPDATE delivery_queue SET error='' WHERE kind=? AND id=?",
                            (kind, ident),
                        )
                    elif not old or canonical(self.normalize(kind, old)) != raw:
                        if old:
                            self.check_remote_edit(db, kind, old, incoming)
                        w.put(db, kind, incoming, queue=False)
                        w.audit(
                            db, ident + " · 飞书协作更新", old, incoming, "飞书同步"
                        )
                        changed = True
                    if (kind, ident) not in pending:
                        db.execute(
                            "INSERT INTO delivery_remote VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
                            (kind, ident, raw),
                        )
            self.validate_graph(db)
            self.apply_confirmations(db)
            if changed:
                w.meta(db, "revision", int(w.meta(db, "revision")) + 1)
        # Take a fresh snapshot to include approved changes and any edits arriving during network reads.
        snapshot = w.snapshot()
        queue = {(x["kind"], x["id"]): x for x in snapshot["sync"]["pending"]}
        for kind in KINDS:
            for item in snapshot[kind]:
                entry = queue.get((kind, item["id"]))
                if not entry or entry["error"]:
                    continue
                normalized = self.normalize(kind, item)
                adapter.write(kind, normalized)
                if kind == "requirements":
                    for t in normalized["tasks"]:
                        adapter.write("tasks", {**t, "req": item["id"]})
                with w.store.connection(write=True) as db:
                    db.execute(
                        "INSERT INTO delivery_remote VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
                        (kind, item["id"], canonical(normalized)),
                    )
                    db.execute(
                        "DELETE FROM delivery_queue WHERE kind=? AND id=? AND revision=?",
                        (kind, item["id"], entry["revision"]),
                    )
        # Read-only projections are written only when changed. Users edit ordinary project fields in legacy project table.
        for kind in ("projects", "releases", "logs"):
            if kind != "projects":
                adapter.read(kind)
            for item in snapshot[kind]:
                if kind == "releases":
                    item = {
                        **item,
                        "id": item["p"]
                        + ":"
                        + item["environment"]
                        + ":"
                        + item["pipeline_id"],
                    }
                if kind == "logs":
                    item = {**item, "id": str(item["seq"])}
                adapter.write(kind, item)
                if kind == "projects":
                    fields = {k: item[k] for k in ProjectFields.model_fields}
                    with w.store.connection(write=True) as db:
                        db.execute(
                            "INSERT INTO delivery_remote VALUES ('projects',?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
                            (item["id"], canonical(fields)),
                        )
        with w.store.connection(write=True) as db:
            conflicts = db.execute(
                "SELECT COUNT(*) FROM delivery_queue WHERE error!=''"
            ).fetchone()[0]
            w.meta(
                db,
                "sync_error",
                f"有 {conflicts} 条两端修改冲突，请在待同步清单处理。"
                if conflicts
                else "",
            )
            w.meta(db, "last_sync", stamp())

    def keep_local(self, kind, ident, revision):
        if kind not in KINDS:
            raise Conflict("该类型不支持此操作。")
        adapter = self.factory()
        if adapter is None:
            raise Conflict("请先连接飞书。")
        remote = adapter.read(kind).get(ident)
        if remote and kind == "requirements":
            remote["tasks"] = [
                {k: v for k, v in t.items() if k != "req"}
                for t in adapter.read("tasks").values()
                if t["req"] == ident
            ]
        with self.workspace.store.connection(write=True) as db:
            w = self.workspace
            if int(w.meta(db, "revision")) != revision:
                raise Conflict("记录已变化，请刷新后重新核对。")
            row = db.execute(
                "SELECT error FROM delivery_queue WHERE kind=? AND id=?", (kind, ident)
            ).fetchone()
            if not row or not row[0]:
                raise Conflict("该记录当前没有待处理冲突。")
            if remote:
                db.execute(
                    "INSERT INTO delivery_remote VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",
                    (kind, ident, canonical(self.normalize(kind, remote))),
                )
            else:
                db.execute(
                    "DELETE FROM delivery_remote WHERE kind=? AND id=?", (kind, ident)
                )
            db.execute(
                "UPDATE delivery_queue SET error='',revision=revision+1 WHERE kind=? AND id=?",
                (kind, ident),
            )
            w.audit(
                db,
                ident + " · 人工核对后保留本地版本并重新排队",
                remote,
                w.get(db, kind, ident),
            )
            w.meta(db, "revision", revision + 1)
        self.wake.set()

    @staticmethod
    def normalize(kind, item):
        result = decode(kind, encode(kind, item))
        TypeAdapter(ProjectId).validate_python(result["id"])
        if kind == "requirements":
            result["tasks"] = [
                {
                    **NewTask.model_validate(
                        {k: t[k] for k in ("name", "owner", "date")}
                    ).model_dump(mode="json"),
                    "id": t["id"],
                    "done": t["done"],
                }
                for t in item["tasks"]
            ]
            result["tasks"].sort(key=lambda t: t["id"])
            for task in result["tasks"]:
                TypeAdapter(ProjectId).validate_python(task["id"])
        return result

    def check_remote_edit(self, db, kind, old, incoming):
        if kind == "requirements":
            if (
                incoming["status"] == "已验收"
                and old["status"] != "已验收"
                and not old.get("acceptanceRequested")
            ):
                raise Conflict("需求须先提交验收，再记录指定验收人的确认。")
            # Hard commitments change only through the change-request table.
            for key in ("p", "plan", "ddl", "committed", "reviewer"):
                if incoming[key] != old[key]:
                    raise Conflict(
                        "请通过变更申请调整承诺范围或 DDL；项目、原计划与验收人不能直接覆盖。"
                    )
            if old["status"] == "已验收" and self.normalize(kind, old) != incoming:
                raise Conflict("已验收需求不可直接更改，请登记变更。")
        if kind == "changes" and any(
            incoming[k] != old[k]
            for k in ("req", "field", "value", "reason", "approver")
        ):
            raise Conflict("变更申请内容不可覆盖，请另建申请。")
        if (
            kind == "issues"
            and incoming["status"] == "已关闭"
            and old["status"] != "已关闭"
            and not old.get("closeRequested")
        ):
            raise Conflict("请先申请关闭事项，再记录负责人确认。")

    def validate_graph(self, db):
        w = self.workspace
        reqs = {
            r[0]: json.loads(r[1])
            for r in db.execute(
                "SELECT id,payload FROM delivery_entity WHERE kind='requirements'"
            )
        }

        def visit(ident, stack):
            if ident in stack:
                raise Conflict("飞书中的需求依赖形成循环。")
            r = reqs[ident]
            for dep in r["deps"]:
                if reqs[dep]["p"] != r["p"]:
                    raise Conflict("前置需求跨越不同项目。")
                visit(dep, stack | {ident})

        for r in reqs.values():
            NewRequirement.model_validate(
                {k: r[k] for k in NewRequirement.model_fields}
            )
            w.store.require_project(db, r["p"])
            if r["status"] not in (
                "待评审",
                "待开始",
                "进行中",
                "待验收",
                "已验收",
                "已取消",
            ):
                raise Conflict("需求状态无效。")
            visit(r["id"], set())
            if r["status"] == "待验收":
                w.ready(db, r)
            if r["status"] == "已验收" and r.get("confirmedBy"):
                if r["confirmedBy"] != r["reviewer"]:
                    raise Conflict("验收确认人与指定验收人不一致。")
                w.ready(db, r)
            elif r["status"] == "已验收":
                raise Conflict("验收须填写指定验收人的确认记录。")
        for row in db.execute(
            "SELECT kind,payload FROM delivery_entity WHERE kind!='requirements'"
        ):
            k, item = row[0], json.loads(row[1])
            if k == "issues":
                NewIssue.model_validate({x: item[x] for x in NewIssue.model_fields})
                reqs[item["req"]]
                if item["status"] not in ("处理中", "已关闭"):
                    raise Conflict("事项状态无效。")
                if item["status"] == "已关闭" and (
                    not item.get("actionDone")
                    or not item.get("resolution")
                    or item.get("confirmedBy") != self.manager(db, reqs[item["req"]])
                ):
                    raise Conflict("关闭事项须有处理结果与项目负责人确认。")
            elif k == "milestones":
                NewMilestone.model_validate(
                    {x: item[x] for x in NewMilestone.model_fields}
                )
                if any(reqs[x]["p"] != item["p"] for x in item["reqs"]):
                    raise Conflict("里程碑关联需求须属于同一项目。")
                if item["confirmed"] and (
                    any(reqs[x]["status"] != "已验收" for x in item["reqs"])
                    or item.get("confirmedBy") != self.manager(db, {"p": item["p"]})
                ):
                    raise Conflict("里程碑须全部关联需求验收通过，并由项目负责人确认。")
            elif k == "changes":
                NewChange.model_validate({x: item[x] for x in NewChange.model_fields})
                reqs[item["req"]]
                if item["status"] not in ("待确认", "已批准", "已驳回"):
                    raise Conflict("变更申请状态无效。")
                if item["approver"] != self.manager(db, reqs[item["req"]]):
                    raise Conflict("变更申请须由项目指定负责人确认。")
                if (
                    item["status"] != "待确认"
                    and item.get("confirmedBy") != item["approver"]
                ):
                    raise Conflict("变更决定须填写指定确认人的记录。")

    @staticmethod
    def manager(db, req):
        # Business confirmation names; not a substitute for Feishu access control.
        return "周经理"

    def apply_confirmations(self, db):
        w = self.workspace
        for row in list(
            db.execute("SELECT payload FROM delivery_entity WHERE kind='changes'")
        ):
            item = json.loads(row[0])
            if item["status"] != "已批准" or w.meta(db, "applied:" + item["id"]):
                continue
            req = w.get(db, "requirements", item["req"])
            before = req.copy()
            if item["field"] == "ddl":
                req["ddl"] = item["value"]
            else:
                req["committed"] = True
                req["ddl"] = item["value"]
                if req["status"] == "待评审":
                    req["status"] = "待开始"
            w.put(db, "requirements", req)
            w.meta(db, "applied:" + item["id"], "1")
            w.audit(
                db, item["id"] + " · 已确认变更生效", before, req, "飞书负责人确认记录"
            )
