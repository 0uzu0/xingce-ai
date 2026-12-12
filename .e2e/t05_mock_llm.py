"""Deterministic OpenAI-compatible mock for the task-05 E2E run.

Two behaviours keep the run reproducible without any external model:

* any question other than the answer-changed qid -> a complete ten-section
  payload using the contractual Chinese section labels, so the task ends
  ``success`` and aggregates knowledge;
* the answer-changed qid from ``change_manifest.json`` -> the same payload plus
  an explicit ``uncertainty`` review flag, so the task ends ``review_required``
  for a semantic reason and never reaches the approved knowledge side.

Every request is appended to ``.e2e/t05_mock_calls.log`` for evidence.
"""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path(__file__).with_name("t05_mock_calls.log")

FULL = {
    "考点定位": "和差问题",
    "题目模型": "给定总量与占比，求某一分项绝对量",
    "关键特征": "三项合计 + 占比 + 差额关系，属于代入验证题",
    "推理链": "第一步由占比求第一项；第二步用合计与差额列方程；第三步回代校验。",
    "官方解法": "第一项=120×40%=48；后两项合计 72；第二项=(72+12)/2=42，故选 B。",
    "快速解法": "差额法：两项和 72、差 12，较大者=(和+差)/2=42。",
    "易错点": "易把“多 12 万元”误当作倍数关系；易漏掉合计口径。",
    "母题抽象": "已知和与差求两数，母题为“和差问题”。",
    "适用边界": "仅适用于两项之间只有和、差关系的场景，占比需能直接换算成分项量。",
    "关联知识": "关联考点：平均数与增长率、比重计算。",
    "review_flags": [],
}

# Complete payload plus an explicit review flag: the changed question must end
# ``review_required`` because the analysis conflicts, not because a section is
# missing.
PARTIAL = {
    **FULL,
    "review_flags": ["uncertainty: 解析结论与更新后的答案疑似不一致，需人工复核"],
}

MANIFEST = Path(__file__).resolve().parent.parent / ".e2e-t05" / "change_manifest.json"
REVIEW_QID = os.environ.get("T05_REVIEW_QID", "")
if not REVIEW_QID and MANIFEST.exists():
    REVIEW_QID = str(json.loads(MANIFEST.read_text(encoding="utf-8")).get("answer_qid", ""))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args: object) -> None:  # silence stderr
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        self.send_response(501)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {}
        messages = body.get("messages") or []
        text = " ".join(str(item.get("content", "")) for item in messages if isinstance(item, dict))
        if REVIEW_QID and REVIEW_QID in text:
            payload, mode = PARTIAL, "partial"
        else:
            payload, mode = FULL, "full"
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": mode, "chars": len(text)},
                    ensure_ascii=False,
                )
                + "\n"
            )
        content = json.dumps(payload, ensure_ascii=False)
        response = {
            "id": f"mock-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model", "mock"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": len(text),
                "completion_tokens": len(content),
                "total_tokens": len(text) + len(content),
            },
        }
        data = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8098
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"t05 mock llm listening on 127.0.0.1:{port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
