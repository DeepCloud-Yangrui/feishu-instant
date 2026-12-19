"""V2.1 R2 离线调度示例。外部事件是模拟数据。无网络、真实模型、外部脚本或桌面调用。"""
from __future__ import annotations
from contextlib import contextmanager
from typing import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import re
import sqlite3
import time
import uuid


@dataclass(frozen=True)
class Message:
    mid: str
    text: str
    user: str = "ops"
    chat: str = "pilot"
    tenant: str = "demo"
    app: str = "instant"
    mentioned: bool = True
    human: bool = True
    source: str = "chat"
    day: date = date(2026, 12, 18)  # 仅为演示。接入后取可信平台消息时间并转为北京时间。


@dataclass(frozen=True)
class Result:
    state: str
    ref: str
    summary: str  # 只在演示进程内使用，不持久化业务内容


@dataclass(frozen=True)
class Skill:
    lane: str
    scope: str
    handler: Callable[[dict, Snapshot], Result]


class Snapshot:
    """虚构的只读快照。实际实现按受控资源映射访问飞书。"""
    def __init__(self):
        self.daily = {date(2026, 12, d): 100 if d < 11 else 120 for d in range(4, 18)}
        self.reports = {date(2026, 12, 7): "report-demo-week-50"}


def weekly(job, data):
    day = date.fromisoformat(job["anchor"])
    start = day - timedelta(days=day.weekday()+7)
    ref = data.reports.get(start)
    if not ref:
        return Result("NO_DATA", "missing-report", "未查到已发布周报，请稍后查询。")
    return Result("SUCCEEDED", ref, f"已发布周报 {start} 至 {start+timedelta(days=6)}")


def sales(job, data):
    target = date.fromisoformat(job["anchor"]) - timedelta(days=1)
    n = data.daily.get(target)
    if n is None:
        return Result("NO_DATA", "missing-day", f"{target} 数据未齐，未发起同步。")
    return Result("SUCCEEDED", "snapshot-demo-v1", f"A店 {target} 销量 {n} 件")


def compare(job, data):
    day = date.fromisoformat(job["anchor"])
    dates = [day - timedelta(days=n) for n in range(14, 0, -1)]
    missing = [d.isoformat() for d in dates if data.daily.get(d) is None]
    if missing:
        return Result("NO_DATA", "incomplete", "缺少 " + "、".join(missing) + "，未补抓。")
    before = sum(data.daily[d] for d in dates[:7])
    recent = sum(data.daily[d] for d in dates[7:])
    delta = f"{(recent-before)/before:+.1%}" if before else "基期为零，无法计算变化率"
    return Result("SUCCEEDED", "snapshot-demo-v1",
                  f"A店 {dates[7]} 至 {dates[-1]} 共 {recent} 件，"
                  f"对比 {dates[0]} 至 {dates[6]} 共 {before} 件，变化 {recent-before:+d} 件，{delta}")


REGISTRY = {
    "weekly": Skill("read", "team", weekly),
    "sales": Skill("read", "store_a", sales),
    "compare": Skill("analysis", "store_a", compare),
}
# 模拟身份与资源政策。生产要使用新的试点应用内身份，不直接采用本例。
GRANTS = {"ops": {"team", "store_a"}, "member": {"team"}}
PHRASES = {
    "查一下上周已发布的周报": "weekly",
    "帮我看看A店昨天的销量": "sales",
    "对比一下A店最近两周的销量": "compare",
}


def trusted(m):
    return (m.source == "chat" and m.human and m.mentioned and m.mid.strip()
            and (m.tenant, m.app, m.chat) == ("demo", "instant", "pilot")
            and m.user in GRANTS)


def route(m):
    """返回解析结果与控制请求的目标号。示例只允许三个口语样例进入候选阶段。"""
    if not trusted(m):
        return "deny", None
    t = m.text.strip(" ")
    if any(c in t for c in "\r\n\t") or len(t) > 160:
        return "unsupported", None
    if t in PHRASES:
        return "intent", None
    parts = [s for s in t.split(" ") if s]
    if not parts or not t.startswith("/"):
        return "unsupported", None
    if parts == ["/帮助"]:
        return "help", None
    if len(parts) == 2 and parts[0] in ("/进度", "/取消") and re.fullmatch(r"J[0-9A-F]{8}", parts[1]):
        return ("status" if parts[0] == "/进度" else "cancel"), parts[1]
    if parts[0] == "/查周报":
        if len(parts) == 1:
            return "clarify", None
        return ("weekly" if parts[1:] == ["上周"] else "unsupported"), None
    if parts[0] in ("/查销量", "/对比销量"):
        if len(parts) == 1 or (len(parts) == 2 and parts[1] in ("A店", "B店", "昨天", "近7天")):
            return "clarify", None
        kind, period = ("sales", "昨天") if parts[0] == "/查销量" else ("compare", "近7天")
        if len(parts) != 3 or parts[2] != period:
            return "unsupported", None
        if parts[1] != "A店" or "store_a" not in GRANTS[m.user]:
            return "deny", None
        return kind, None
    return "unsupported", None


def validate_candidate(user, proposal):
    """模型输出只允许静态三元组。生产还要核对原文意图，含糊时提示使用固定指令。"""
    if type(proposal) is not dict or set(proposal) != {"skill","scope","period"}:
        return "unsupported"
    if not all(type(v) is str for v in proposal.values()):
        return "unsupported"
    skill = proposal["skill"]
    valid = {"weekly": "last_week", "sales": "yesterday", "compare": "last_7_days"}
    if skill not in REGISTRY or proposal["period"] != valid[skill]:
        return "unsupported"
    scope = proposal["scope"]
    if scope != REGISTRY[skill].scope or scope not in GRANTS.get(user, set()):
        return "deny"
    return skill


def notify(db, origin, kind, code):
    db.execute("INSERT INTO outbox(origin,kind,code,reply_uuid) VALUES(?,?,?,?)",
               (origin,kind,code,str(uuid.uuid4())))


class Dispatcher:
    def __init__(self, path, *, init=False, capacity=50, clock=time.time):
        self.path = path
        self.capacity = capacity
        self.clock = clock
        if init:  # 仅对新库执行
            db = sqlite3.connect(path)
            try:
                db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            finally:
                db.close()

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=1.0)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def submit(self, m, *, candidate=None):
        if not trusted(m):
            return "deny", None
        kind, target = route(m)
        # 离线：调用方可以传入模拟的结构化结果。固定命令不接受模型覆盖。
        if kind == "intent" and candidate is not None:
            kind = validate_candidate(m.user, candidate)
            if kind in REGISTRY and kind != PHRASES[m.text.strip(" ")]:
                kind = "clarify"
        with self.transaction() as db:
            prior = db.execute("""SELECT m.*, j.id AS task FROM messages m
                LEFT JOIN jobs j ON j.origin=m.id
                WHERE m.tenant=? AND m.app=? AND m.mid=?""", (m.tenant,m.app,m.mid)).fetchone()
            if prior:
                if (m.chat,m.user) != (prior["chat"],prior["actor"]):
                    return "deny", None
                return "duplicate", prior["task"]
            origin = db.execute("""INSERT INTO messages(tenant,app,chat,actor,mid,received_at,decision)
                VALUES(?,?,?,?,?,?,?)""", (m.tenant,m.app,m.chat,m.user,m.mid,int(self.clock()),kind)).lastrowid
            if kind in REGISTRY:
                spec = REGISTRY[kind]
                waiting = db.execute("SELECT COUNT(*) FROM jobs WHERE lane=? AND state='QUEUED'",
                                     (spec.lane,)).fetchone()[0]
                if spec.scope not in GRANTS.get(m.user, set()):
                    kind = "deny"
                elif waiting >= self.capacity:
                    kind = "busy"
                else:
                    # 短 ID 仅供演示。生产建议用完整随机 ID，显示号单独加唯一约束。
                    jid = "J" + uuid.uuid4().hex[:8].upper()
                    db.execute("""INSERT INTO jobs(id,origin,skill,scope,anchor,lane,state)
                        VALUES(?,?,?,?,?,?,'QUEUED')""",
                        (jid,origin,kind,spec.scope,m.day.isoformat(),spec.lane))
                    notify(db,origin,"ACCEPTED",jid)
                    return "accepted", jid
            if kind in ("status","cancel"):
                job = db.execute("""SELECT j.* FROM jobs j JOIN messages m ON j.origin=m.id
                    WHERE j.id=? AND m.tenant=? AND m.app=? AND m.chat=? AND m.actor=?""",
                    (target,m.tenant,m.app,m.chat,m.user)).fetchone()
                if not job:
                    kind = "deny"
                elif kind == "status":
                    kind = job["state"]
                elif db.execute("UPDATE jobs SET state='CANCELLED' WHERE id=? AND state='QUEUED'",
                                (target,)).rowcount:
                    kind = "CANCELLED"
                    db.execute("""UPDATE outbox SET delivery='SKIPPED' WHERE origin=?
                                  AND kind='ACCEPTED' AND delivery='PENDING'""",(job["origin"],))
                else:
                    kind = "cannot_cancel"
            # 模型未启用时明确降级。intent 从来不是可执行技能。
            if kind == "intent":
                kind = "use_command"
            notify(db,origin,"CONTROL",kind)
            return kind, None

    def claim(self, lane):
        with self.transaction() as db:
            row = db.execute("""SELECT id FROM jobs WHERE lane=? AND state='QUEUED'
                                ORDER BY origin LIMIT 1""",(lane,)).fetchone()
            if not row:
                return None
            changed = db.execute("""UPDATE jobs SET state='RUNNING', attempt=attempt+1, lease_until=?
                      WHERE id=? AND state='QUEUED'""",(int(self.clock())+60,row[0])).rowcount
            if changed != 1:
                return None
            return dict(db.execute("""SELECT j.*, m.actor FROM jobs j JOIN messages m ON m.id=j.origin
                                      WHERE j.id=?""",(row[0],)).fetchone())

    def finish(self, job, result):
        if result.state not in ("SUCCEEDED","NO_DATA","DENIED","FAILED"):
            raise ValueError("Unexpected terminal state")
        with self.transaction() as db:
            changed = db.execute("""UPDATE jobs SET state=?, result_ref=?, lease_until=NULL
                   WHERE id=? AND state='RUNNING' AND attempt=? AND lease_until>?""",
                   (result.state,result.ref,job["id"],job["attempt"],int(self.clock()))).rowcount
            if changed:
                notify(db,job["origin"],"FINAL",result.state)
            return changed == 1

    def work_once(self, lane, data):
        job = self.claim(lane)
        if job is None:
            return None
        # 外部读取必须在事务之外。生产需要额外注入网络超时和适配器。
        try:
            spec = REGISTRY[job["skill"]]
            if spec.scope != job["scope"] or spec.scope not in GRANTS.get(job["actor"],set()):
                result = Result("DENIED", "permission", "权限已变更")
            else:
                result = spec.handler(job, data)
        except Exception:
            result = Result("FAILED", "read-error", "读取失败")
        return result if self.finish(job, result) else None

    def recover(self):
        """只恢复已经登记的只读即时任务。超过两次领取转失败。"""
        with self.transaction() as db:
            expired = db.execute("""SELECT * FROM jobs WHERE state='RUNNING'
                                     AND lease_until<=?""",(int(self.clock()),)).fetchall()
            for row in expired:
                state = "FAILED" if row["attempt"] >= 2 else "QUEUED"
                db.execute("UPDATE jobs SET state=?, lease_until=NULL WHERE id=?", (state,row["id"]))
                if state == "FAILED":
                    notify(db,row["origin"],"FINAL",state)
            return len(expired)
