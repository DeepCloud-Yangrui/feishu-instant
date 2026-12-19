"""在当前解压目录内准备独立环境并跑自检。只在安装依赖时访问 Python 包源。"""
import argparse
import os
import platform
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
SAMPLES = ("lab/r2/check_commands.py", "lab/r2/check.py",
           "lab/r2/check_concurrency.py", "lab/verify_sales.py", "lab/feishu_probe.py")


def call(title, *command):
    print("\n>> " + title, flush=True)
    outcome = subprocess.run(command, cwd=ROOT)
    if outcome.returncode:
        raise SystemExit("STOP | " + title + " 未通过，请按 README.md 排查；不要继续做群联调。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="仅复测，跳过创建环境和安装依赖")
    args = parser.parse_args()
    print("当前主机", platform.system(), platform.machine(), "Python", platform.python_version(), flush=True)
    if sys.version_info[:2] not in ((3, 11), (3, 12), (3, 13)):
        raise SystemExit("本练习建议使用 Python 3.13，也可用 3.11 或 3.12。请参见 README.md。")
    for name in SAMPLES + ("requirements.txt", "lab/r2/schema.sql", "lab/r2/dispatcher.py", "lab/r2/routing_cases.jsonl"):
        if not (ROOT / name).is_file():
            raise SystemExit("缺少 " + name + "，请完整解压。")
    if ENV.is_symlink():
        raise SystemExit("请在全新解压的项目目录中创建独立环境。")
    if not ENV.exists() and not args.check:
        call("建立本项目 .venv", sys.executable, "-I", "-m", "venv", str(ENV))
    if not PY.is_file() or not (ENV / "pyvenv.cfg").is_file():
        raise SystemExit("缺少本平台的 .venv。请在新解压的目录中运行 prepare.py，不要复制其它机器的虚拟环境。")
    call("确认解释器属于本项目",
         str(PY), "-I", "-c",
         "import pathlib,sys; p=pathlib.Path(sys.prefix).resolve(); "
         "sys.exit(0 if p==pathlib.Path('.venv').resolve() and sys.prefix!=sys.base_prefix "
         "and sys.version_info[:2]==" + repr(sys.version_info[:2]) + " else 1)")
    if not args.check:
        call("在 .venv 中安装飞书 SDK 及依赖", str(PY), "-I", "-m", "pip",
             "--require-virtualenv", "--disable-pip-version-check", "install",
             "--only-binary=:all:", "--no-input", "-r", "requirements.txt")
    call("检查依赖", str(PY), "-I", "-m", "pip", "--disable-pip-version-check", "check")
    for script in SAMPLES:
        call(script, str(PY), "-E", "-B", "-X", "utf8", script)
    print("\nPASS | 本机 5 组自检全部通过。未连接飞书，未发送消息，未调用 WorkBuddy。")


if __name__ == "__main__":
    main()

