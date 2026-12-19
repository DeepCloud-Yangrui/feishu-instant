"""离线检查。只创建临时调度库。"""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
from dispatcher import Message, Dispatcher, Snapshot, GRANTS, Result


def run(path):
    tick = [1000]
    d = Dispatcher(path, init=True, capacity=1, clock=lambda: tick[0])
    src = Snapshot()
    e = Message("m1", "/查销量 A店 昨天")
    for change in (dict(chat="other"),dict(source="schedule"),dict(user="outsider"),
                   dict(mentioned=False),dict(app="another"),dict(human=False),dict(tenant="bad")):
        assert d.submit(replace(e, **change)) == ("deny",None)
    assert d.submit(Message("bad", "/补跑 赛狐")) == ("unsupported",None)
    assert d.submit(Message("natural", "查一下上周已发布的周报")) == ("use_command",None)
    code, jid = d.submit(e)
    assert code == "accepted" and jid
    assert d.submit(e) == d.submit(e) == ("duplicate",jid)
    assert d.submit(replace(e,user="member")) == ("deny",None)
    assert d.submit(replace(e,mid="m2")) == ("busy", None)
    with d.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM outbox WHERE kind='ACCEPTED'").fetchone()[0] == 1
        try:
            db.execute("UPDATE messages SET source='schedule' WHERE mid='m1'")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("non-chat source")
    assert d.submit(Message("msg3", "/进度 "+jid, "member"))[0] == "deny"
    assert d.submit(Message("msg4", "/进度 "+jid))[0] == "QUEUED"
    assert d.submit(Message("msg5", "/取消 "+jid, "member"))[0] == "deny"
    assert d.submit(Message("msg6", "/取消 "+jid))[0] == "CANCELLED"
    assert d.submit(Message("msg7", "/取消 "+jid))[0] == "cannot_cancel"
    assert d.work_once("read", src) is None
    _, jid2 = d.submit(replace(e,mid="m8"))
    assert jid2 != jid
    assert "120" in d.work_once("read", src).summary
    assert d.submit(Message("m9", "/进度 "+jid2))[0] == "SUCCEEDED"
    assert d.submit(Message("m10", "/查周报 上周", "member"))[0] == "accepted"
    assert "2026-12-07" in d.work_once("read", src).summary
    src.reports.clear()
    d.submit(Message("m11", "/查周报 上周"))
    assert d.work_once("read", src).state == "NO_DATA"
    cmp = "/对比销量 A店 近7天"
    d.submit(Message("m12", cmp))
    text = d.work_once("analysis", src).summary
    assert all(x in text for x in ("840","700","+20.0%"))
    for day in sorted(src.daily)[:7]:
        src.daily[day] = 0
    d.submit(Message("m13", cmp))
    assert "基期为零" in d.work_once("analysis", src).summary
    src.daily.pop(max(src.daily))
    d.submit(Message("m14", cmp))
    assert d.work_once("analysis", src).state == "NO_DATA"
    d.submit(replace(e, mid="m15"))
    GRANTS["ops"].remove("store_a")
    try:
        assert d.work_once("read", src).state == "DENIED"
    finally:
        GRANTS["ops"].add("store_a")
    spoken = "对比一下A店最近两周的销量"
    proposal = {"skill":"compare","scope":"store_a","period":"last_7_days"}
    assert d.submit(Message("n1", spoken), candidate=proposal)[0] == "accepted"
    assert "+140" in d.work_once("analysis", Snapshot()).summary
    assert d.submit(Message("n2", spoken), candidate=proposal | {"path":"elsewhere"})[0] == "unsupported"
    assert d.submit(Message("n3", spoken), candidate=proposal | {"skill":"sales","period":"yesterday"})[0] == "clarify"
    assert d.submit(Message("n4", "/补跑 赛狐"), candidate=proposal)[0] == "unsupported"
    assert d.submit(Message("n5", spoken, "member"), candidate=proposal)[0] == "deny"
    assert d.claim("analysis") is None and d.claim("read") is None
    # 模拟进程在领取后中断，在相同数据库上重新启动。
    _, jid3 = d.submit(replace(e,mid="m16"))
    expired = d.claim("read")
    assert d.submit(Message("m17", "/取消 "+jid3))[0] == "cannot_cancel"
    tick[0] += 60
    new = Dispatcher(path, clock=lambda: tick[0])
    assert new.recover() == 1
    current = new.claim("read")
    assert current["attempt"] == expired["attempt"] + 1
    result = Result("SUCCEEDED", "snapshot-demo-v1", "demo")
    assert not d.finish(expired, result)
    assert new.finish(current, result)
    assert not new.finish(current, result)
    assert new.submit(replace(e,mid="m16")) == ("duplicate",jid3)
    with new.transaction() as db:
        records = db.execute("""SELECT m.mid,o.code FROM outbox o
                        JOIN messages m ON m.id=o.origin WHERE o.kind='FINAL' AND m.mid='m16'""").fetchall()
        assert [tuple(row) for row in records] == [("m16","SUCCEEDED")]
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    _, stuck = new.submit(replace(e,mid="m18"))
    for _ in range(2):
        assert new.claim("read")["id"] == stuck
        tick[0] += 61
        assert new.recover() == 1
    assert new.submit(Message("m19", "/进度 "+stuck))[0] == "FAILED"
    print("PASS: isolation, idempotency, queue limit, access, cancel, data gaps, restart, outbox")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with TemporaryDirectory() as folder:
        run(Path(folder)/"demo.db")
