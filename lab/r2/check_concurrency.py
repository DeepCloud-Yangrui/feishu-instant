"""双连接并发领取与领取/取消竞争测试。模拟本地 SQLite，不连接飞书。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from tempfile import TemporaryDirectory
from dispatcher import Dispatcher, Message, Result


def together(pool, a, b):
    gate = Barrier(2)
    def run(fn):
        gate.wait(timeout=10)
        return fn()
    futures = [pool.submit(run, fn) for fn in (a, b)]
    return [f.result(timeout=15) for f in futures]


def run(path):
    d = Dispatcher(path, init=True)
    result = Result("SUCCEEDED", "demo-ref", "demo")
    with ThreadPoolExecutor(2) as pool:
        for i in range(20):
            _, jid = d.submit(Message(f"r{i}", "/查销量 A店 昨天"))
            jobs = together(pool, lambda: d.claim("read"), lambda: d.claim("read"))
            winners = [j for j in jobs if j is not None]
            assert len(winners) == 1 and winners[0]["id"] == jid
            assert d.finish(winners[0],result)
        for i in range(20):
            _, jid = d.submit(Message(f"a{i}", "/查销量 A店 昨天"))
            job, cancel = together(pool, lambda: d.claim("read"),
                       lambda: d.submit(Message(f"c{i}", "/取消 "+jid)))
            if job:
                assert cancel[0] == "cannot_cancel" and d.finish(job,result)
            else:
                assert cancel[0] == "CANCELLED"
        for i in range(20):
            e = Message(f"same{i}", "/查周报 上周")
            a, b = together(pool, lambda: d.submit(e), lambda: d.submit(e))
            assert a[1] == b[1] and {a[0], b[0]} == {"accepted","duplicate"}
            assert d.finish(d.claim("read"),result)
    print("PASS: 20 competing claims + 20 cancel/claim races + 20 duplicate submissions")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with TemporaryDirectory() as folder:
        run(Path(folder)/"demo.db")
