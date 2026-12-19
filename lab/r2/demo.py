"""模拟两名同事同时操作。分析暂时阻塞，查询与进度仍可处理。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from dispatcher import Dispatcher, Message, Snapshot, REGISTRY, route, validate_candidate


def run(path):
    d = Dispatcher(path, init=True)
    slow = Snapshot()
    started, release = Event(), Event()

    class SlowDaily(dict):
        def get(self, key, default=None):
            started.set()
            if not release.wait(10):
                raise TimeoutError
            return super().get(key,default)

    slow.daily = SlowDaily(slow.daily)
    query = Message("m1", "对比一下A店最近两周的销量")
    candidate = {"skill":"compare","scope":"store_a","period":"last_7_days"}
    print("1. 路由", route(query)[0], "模拟意图输出", candidate)
    key = validate_candidate(query.user, candidate)
    spec = REGISTRY[key]
    print("2. 查表", key, "→ 队列", spec.lane, "→ 函数", spec.handler.__name__)
    code, jid = d.submit(query, candidate=candidate)
    print("运营发起销量对比",code,jid)
    print("同一消息重投",d.submit(query, candidate=candidate))
    with ThreadPoolExecutor(1) as analysis, ThreadPoolExecutor(2) as read:
        pending = analysis.submit(d.work_once, spec.lane, slow)
        try:
            if not started.wait(5):
                raise RuntimeError("分析线程未按预期启动")
            print("本人查进度",d.submit(Message("m2","/进度 "+jid))[0])
            print("另一位成员查询该任务", d.submit(Message("m3","/进度 "+jid,"member"))[0])
            print("请求补跑",d.submit(Message("m4","/补跑 赛狐"))[0])
            d.submit(Message("m5","/查周报 上周","member"))
            print("另一位成员的查询先完成",read.submit(d.work_once,"read",Snapshot()).result().summary)
        finally:
            release.set()
        print("对比完成",pending.result().summary)
    with d.transaction() as db:
        rows = db.execute("""SELECT m.mid,o.kind,o.code FROM outbox o JOIN messages m
                         ON o.origin=m.id ORDER BY o.id""")
        for mid, kind, code in rows:
            print("模拟待发回执",mid,kind,code)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder)/"demo.db")
