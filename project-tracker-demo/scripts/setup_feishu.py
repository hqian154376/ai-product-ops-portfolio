"""在当前飞书用户下新建独立演示 Base。可重复执行，续接未完成的建表。"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv, set_key  # noqa: E402
from tracker.delivery_sync import SCHEMAS, TABLE_NAMES  # noqa: E402


def main():
    load_dotenv(ROOT / ".env")
    cli = os.getenv("FEISHU_CLI_PATH", "").strip()
    if not cli:
        sys.exit("请先在 .env 配置官方飞书 CLI 的 FEISHU_CLI_PATH。")

    def call(*args):
        try:
            reply = subprocess.run([cli, *args], capture_output=True, timeout=45)
            value = json.loads(reply.stdout)
            if reply.returncode or value.get("ok") is False:
                raise ValueError
            return value
        except (ValueError, OSError, subprocess.SubprocessError):
            sys.exit(
                "飞书请求未完成。请检查 CLI 用户授权、应用权限和网络；本地建表进度已保留。"
            )

    status = call("auth", "status")
    if not status.get("identities", {}).get("user", {}).get("available"):
        sys.exit(
            "飞书 API 用户授权尚未就绪。请先运行：lark-cli auth login --domain base；浏览器登录与 API 授权是两件事。"
        )
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    path = local / "delivery-feishu.json"
    config = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.exists()
        else {"tables": {}}
    )

    def save():
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(path)

    def fields(kind):
        return json.dumps(
            [{"name": label, "type": "text"} for label in SCHEMAS[kind].values()],
            ensure_ascii=False,
        )

    if not config.get("base_token"):
        reply = call(
            "base",
            "+base-create",
            "--as",
            "user",
            "--name",
            "项目交付台账｜作品集演示",
            "--time-zone",
            "Asia/Shanghai",
            "--table-name",
            TABLE_NAMES["requirements"],
            "--fields",
            fields("requirements"),
            "--format",
            "json",
        )
        data = reply["data"]
        (local / "base-create-response.json").write_text(
            json.dumps(reply, ensure_ascii=False), encoding="utf-8"
        )
        # CLI versions may return the app envelope or its contents.
        app = data.get("base", data.get("app", data))
        config["base_token"] = app.get("app_token") or app.get("base_token")
        config["url"] = app.get("url") or ""
        first = data.get("table_id") or app.get("table_id")
        if first:
            config["tables"]["requirements"] = first
        if not config["base_token"]:
            sys.exit(
                "飞书已返回结果但未提供 Base 标识，请检查 CLI 输出结构；未改动已有表。"
            )
        save()
    # Resume after a successful remote create even if the local checkpoint was interrupted.
    tables = call(
        "base",
        "+table-list",
        "--as",
        "user",
        "--base-token",
        config["base_token"],
        "--format",
        "json",
    )["data"]["tables"]
    for kind, name in TABLE_NAMES.items():
        matches = [t["id"] for t in tables if t["name"] == name]
        if len(matches) > 1:
            sys.exit("存在同名演示表，请先核对目标表；脚本不会自行删除。")
        if matches:
            config["tables"][kind] = matches[0]
    save()
    for kind in SCHEMAS:
        if config["tables"].get(kind):
            continue
        reply = call(
            "base",
            "+table-create",
            "--as",
            "user",
            "--base-token",
            config["base_token"],
            "--name",
            TABLE_NAMES[kind],
            "--fields",
            fields(kind),
            "--format",
            "json",
        )
        data = reply["data"]
        table = data.get("table", data)
        config["tables"][kind] = table.get("table_id") or table["id"]
        save()
        print("已建立：" + TABLE_NAMES[kind])
    set_key(ROOT / ".env", "FEISHU_DELIVERY_CONFIG", str(path))
    print("交付工作区配置已保存。重启台账后，在“数据同步”点击立即同步。")
    if config.get("url"):
        print("飞书协作表：" + config["url"])


if __name__ == "__main__":
    main()
