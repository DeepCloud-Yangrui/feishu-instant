"""学员本地演练。只读现有 R2 示例，临时建库。不会读取凭证、发消息或改写原文件。"""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.dont_write_bytecode = True
KIT = Path(__file__).resolve().parent / "r2"
if not (KIT / "dispatcher.py").is_file():
    raise SystemExit("未找到 lab/r2/dispatcher.py。请先完整解压 feishu-instant-mac.zip。")
sys.path.insert(0, str(KIT))
from dispatcher import Dispatcher, Message, Snapshot, REGISTRY

DAY = date(2026, 12, 18)
TARGET = date(2026, 12, 17)
CMD = "/查销量 A店 昨天"


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def run(db):
    d = Dispatcher(db, init=True)
    print("离线练习 | 模拟消息日期", DAY, "| 查询日", TARGET, "| 数量为虚构值")
    print("路由 sales ->", REGISTRY["sales"].lane, "->", REGISTRY["sales"].handler.__name__)
    for name, number, state, fragment in (
        ("已发布", 120, "SUCCEEDED", "120 件"),
        ("真实零值", 0, "SUCCEEDED", "销量 0 件"),
        ("缺少当天记录", None, "NO_DATA", "数据未齐"),
    ):
        data = Snapshot()
        if number is None:
            del data.daily[TARGET]
        else:
            data.daily[TARGET] = number
        event = Message(name, CMD, user="ops", day=DAY)
        code, jid = d.submit(event)
        check(code == "accepted" and jid, name)
        check(d.submit(event) == ("duplicate", jid), "重复消息应返回原任务号")
        result = d.work_once("read", data)
        check(result and result.state == state and fragment in result.summary, name)
        check(TARGET.isoformat() in result.summary, "应使用原消息日期")
        check(d.work_once("read", data) is None, "不能重复领取")
        print("PASS", name, result.state, result.summary)
    for mid, user, text, expected in (
        ("no-role", "member", CMD, "deny"),
        ("other-store", "ops", "/查销量 B店 昨天", "deny"),
        ("missing", "ops", "/查销量 A店", "clarify"),
        ("scheduled", "ops", "/补跑 赛狐", "unsupported"),
        ("mixed", "ops", "/查销量 A店 昨天 并同步", "unsupported"),
    ):
        code, job_id = d.submit(Message(mid, text, user=user, day=DAY))
        check((code, job_id) == (expected, None), mid)
        print("PASS", mid, code)
    with d.transaction() as conn:
        check(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 3, "只应建立三个任务")
        check(conn.execute("SELECT COUNT(*) FROM outbox WHERE kind='FINAL'").fetchone()[0] == 3,
              "只应有三份最终回执登记")
    print("PASS | 8 个场景，3 次消息重投，3 个任务。真实飞书发送 0 次。")


if __name__ == "__main__":
    with TemporaryDirectory() as t:
        run(Path(t) / "lab.sqlite3")

