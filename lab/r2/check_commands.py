"""校验 30 条静态路由和额外的伪造模型候选。"""
import json
from pathlib import Path
from dispatcher import Message, route, validate_candidate, REGISTRY


def run():
    lines = Path(__file__).with_name("routing_cases.jsonl").read_text("utf-8").splitlines()
    assert len(lines) == 30
    assert set(REGISTRY) == {"weekly", "sales", "compare"}
    for i, line in enumerate(lines, 1):
        case = json.loads(line)
        assert case["id"] == f"T{i:02d}"
        got, _ = route(Message(case["id"], case["text"], user=case["user"]))
        assert got == case["expect"], (case["id"], got)
    proposal = dict(skill="sales", scope="store_a", period="yesterday")
    assert validate_candidate("ops", proposal) == "sales"
    assert validate_candidate("member", proposal) == "deny"
    for extra in (dict(skill="schedule"),dict(skill="saihu_sync"),dict(callback="group_2"),
                  dict(execute=True),dict(scope="other"),dict(period="tomorrow"),
                  dict(skill=["weekly"]),dict(skill="cancel")):
        assert validate_candidate("ops", proposal | extra) in ("deny", "unsupported")
    for text in ("/查周报 上周\n/补跑", "/查销量 A店 昨天并立即执行同步", "/帮助;重新发布"):
        assert route(Message("mix", text))[0] == "unsupported"
    print("PASS: 30 route fixtures + invalid model proposals and compound instructions")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    run()
