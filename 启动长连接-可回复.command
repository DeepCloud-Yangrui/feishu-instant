#!/bin/zsh
cd /Users/jz/Downloads/feishu-instant || exit 1
clear
echo "=== 飞书群聊即时业务助手 V2.1 · 长连接联通检查（收发双向） ==="
echo "即将启动，请按提示输入 App ID 与 App Secret（输入内容不显示）。"
echo "收到本轮口令后，会向原消息回复一条固定联通提示。"
echo ""
exec .venv/bin/python -B lab/feishu_probe.py --reply-once
