"""独立测试应用的联通检查。默认只离线组装 SDK 对象。只能显式切换至联网模式。
--listen 仅接收。--reply-once 仅在有人发出本轮随机口令时，尝试向那条消息回复一次固定提示。
只允许独立的内部测试应用与隔离群使用。不得与同一应用的其他长连接同时运行。
"""
import argparse
import asyncio
import getpass
import json
import logging
import secrets
import sys
import time
import uuid
import warnings
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import lark_oapi as lark
from lark_oapi.api.im.v1 import P2ImMessageReceiveV1, ReplyMessageRequest, ReplyMessageRequestBody

RESPONSE = "联通成功。本次仅测试原消息回复，未查询任何业务数据。"


class SafeStatus(logging.Handler):
    """只输出固定状态，避免 SDK 日志中出现连接地址、消息或凭证。"""
    def emit(self, record):
        msg = record.getMessage()
        if msg.startswith("connected to "):
            print("CONNECTED | 长连接已建立。现在可在开发者后台保存长连接设置。", flush=True)
        elif record.levelno >= logging.ERROR or msg.startswith("disconnected"):
            print("CHECK | 连接或事件处理异常。请核对新应用的凭证和网络后重新运行。", flush=True)


def accepts(data, app_id, marker):
    try:
        header, event = data.header, data.event
        sender, msg = event.sender, event.message
        if (header.event_type != "im.message.receive_v1" or header.app_id != app_id
                or not header.tenant_key or sender.sender_type != "user"
                or not sender.sender_id.open_id or not msg.chat_id or not msg.message_id
                or msg.chat_type != "group" or msg.message_type != "text"
                or not msg.mentions or len(msg.mentions) != 1):
            return False
        mention = msg.mentions[0]
        if not mention.key or getattr(mention, "mentioned_type", None) not in ("bot", None, ""):
            return False
        text = json.loads(msg.content)["text"].strip()
        return text.startswith(mention.key) and text[len(mention.key):].strip() == marker
    except (ValueError, KeyError, AttributeError, TypeError, IndexError):
        return False


def build_reply(mid):
    body = (ReplyMessageRequestBody.builder().msg_type("text")
            .content(json.dumps({"text": RESPONSE}, ensure_ascii=False))
            .uuid(str(uuid.uuid5(uuid.NAMESPACE_URL, "instant-check/" + mid))).build())
    return ReplyMessageRequest.builder().message_id(mid).request_body(body).build()


def build_handler(callback):
    return (lark.EventDispatcherHandler.builder("", "")
            .register_p2_im_message_receive_v1(callback).build())


def build_ws(app_id, secret, callback):
    return lark.ws.Client(app_id, secret, event_handler=build_handler(callback),
                          log_level=lark.LogLevel.INFO, auto_reconnect=False)


def offline():
    marker = "/联通 12345678"
    def sample(chat_type="group", actor="user", body=marker):
        return P2ImMessageReceiveV1({
            "header": {"event_type":"im.message.receive_v1","tenant_key":"demo","app_id":"cli_test"},
            "event": {
                "sender":{"sender_id":{"open_id":"test_user"},"sender_type":actor},
                "message":{"chat_id":"test","message_id":"demo_msg","chat_type":chat_type,
                           "mentions":[{"key":"@_user_1","mentioned_type":"bot"}],
                           "message_type":"text","content":json.dumps({"text":"@_user_1 " + body})}
            }})
    checks = [accepts(sample(), "cli_test", marker),
              not accepts(sample(), "cli_other", marker),
              not accepts(sample(chat_type="p2p"), "cli_test", marker),
              not accepts(sample(actor="bot"), "cli_test", marker),
              not accepts(sample(body="查销量"), "cli_test", marker),
              not accepts(sample(body=marker+" 多余内容"), "cli_test", marker),
              not accepts(None, "cli_test", marker)]
    request = build_reply("demo_msg")
    checks += [request.paths["message_id"] == "demo_msg",
               request.request_body.uuid == build_reply("demo_msg").request_body.uuid,
               json.loads(request.request_body.content)["text"] == RESPONSE]
    # 构造长连接客户端会启动 SDK 的缓存清理协程。离线只注册事件。
    checks.append(build_handler(lambda _event: None) is not None)
    if not all(checks):
        raise RuntimeError("SDK 离线检查未通过")
    print("PASS | SDK 事件过滤和回复请求构造。未联网，未发消息。")


def send_once(client, mid):
    try:
        response = client.im.v1.message.reply(build_reply(mid))
        if response.success():
            print("REPLIED | 请求成功。请在测试群确认仅有一条原消息回复。", flush=True)
        else:
            print(f"CHECK | 接口错误码 {response.code}。核对发信权限、应用版本和群成员关系。", flush=True)
    except Exception:
        print("CHECK | 发送结果未知，先核对测试群。程序不会自动重发。", flush=True)


def live(reply):
    if not sys.stdin.isatty():
        raise SystemExit("请在独立交互终端运行，不接收管道凭证。")
    print("仅限独立测试应用。只授予接收用户提及的权限，禁止与其他接收端并用。")
    if reply:
        print("本轮收到指定口令后向原消息发送一条固定联通提示，不返回业务数据。")
    app_id = input("新测试应用 App ID：").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        secret = getpass.getpass("App Secret（仅在本机隐藏输入，不写文件）：").strip()
    if not app_id.startswith("cli_") or not secret:
        raise SystemExit("请核对 App ID 与 App Secret。")
    logger = logging.getLogger("Lark")
    logger.handlers[:] = [SafeStatus()]
    logger.propagate = False
    marker = "/联通 " + secrets.token_hex(6)
    done, guard = False, Lock()
    expires = time.monotonic()+600
    client = None
    if reply:
        client = (lark.Client.builder().app_id(app_id).app_secret(secret)
                  .timeout(8).log_level(lark.LogLevel.INFO).build())
    print("若尚未配置事件订阅，先保持此窗口运行，回到后台完成订阅和发布。")
    print("请在隔离测试群内通过 @ 菜单选中新机器人，再发以下口令。口令有效 10 分钟。")
    print(marker, flush=True)
    print("Ctrl+C 退出。仅验证首个完全匹配的口令。")
    with ThreadPoolExecutor(max_workers=1) as pool:
        def handler(data):
            nonlocal done
            if not accepts(data, app_id, marker):
                return
            with guard:
                if done:
                    return
                if time.monotonic() >= expires:
                    print("EXPIRED | 口令已过期，请停止并重新运行。",flush=True)
                    return
                done = True
            print("RECEIVED | 已收到一条匹配的群提及。",flush=True)
            if client is not None:
                pool.submit(send_once, client, data.event.message.message_id)
            else:
                print("只接收模式，未发信。可按 Ctrl+C 退出。",flush=True)
        build_ws(app_id, secret, handler).start()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    modes = args.add_mutually_exclusive_group()
    modes.add_argument("--listen",action="store_true")
    modes.add_argument("--reply-once",action="store_true")
    opts = args.parse_args()
    if not (opts.listen or opts.reply_once):
        offline()
    else:
        try:
            live(opts.reply_once)
        except KeyboardInterrupt:
            print("\n已停止。")
        except Exception as exc:
            raise SystemExit(f"未完成联通检查（{type(exc).__name__}）。请核对凭证、网络与 SDK 版本。") from None
        finally:
            # 仅在此独立命令行进程退出时回收 SDK 创建的任务。
            loop = asyncio.get_event_loop()
            if not loop.is_closed() and not loop.is_running():
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()

