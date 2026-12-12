"""Tiny OpenAI-compatible mock used by the task06 acceptance run.

Serves POST /v1/chat/completions so the real distill_worker / tutor_service
code path can be exercised without any external model or network egress.
Every request is appended to .e2e/mock_llm_calls.log for evidence.
"""
from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path(__file__).with_name("mock_llm_calls.log")

NINE_SECTION = """## 1. 考点定位
本题考察行政职业能力测验中的核心考点，属于高频题型。

## 2. 题干拆解
抓住题干的限定词与数据关系，逐条对照选项。

## 3. 解题步骤
1. 读题干限制条件；
2. 列出数量关系或逻辑关系；
3. 代入选项验证。

## 4. 正确答案解析
按官方答案口径给出唯一正确选项，并说明排除理由。

## 5. 错误选项分析
干扰项常见于偷换概念、以偏概全、数据错位。

## 6. 秒杀技巧
先看问法再看选项，能排除的立即排除。

## 7. 同类题迁移
同类题保持相同解题骨架，仅替换数据。

## 8. 易错提醒
注意单位、时间范围与主体对象。

## 9. 复盘建议
错题回看解析与知识点卡片，三天后重做。"""

DISTILL_JSON = {
    "knowledge_points": ["数量关系-工程问题", "资料分析-增长率"],
    "card": {
        "title": "工程问题核心公式",
        "content": "工作量=效率×时间；合作效率可加。",
        "difficulty": "medium",
    },
    "relations": [{"from": "数量关系-工程问题", "to": "资料分析-增长率", "type": "related"}],
    "tags": ["高频", "易错"],
    "summary": "本题考查工程问题基本公式的变形应用。",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            body = {}
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "path": self.path,
                        "model": body.get("model"),
                        "auth": bool(self.headers.get("Authorization")),
                        "messages": len(body.get("messages") or []),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        content = json.dumps(DISTILL_JSON, ensure_ascii=False)
        payload = {
            "id": "chatcmpl-mock",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model") or "mock-model",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 200, "total_tokens": 320},
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args) -> None:  # silence stderr noise
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8011), Handler).serve_forever()
