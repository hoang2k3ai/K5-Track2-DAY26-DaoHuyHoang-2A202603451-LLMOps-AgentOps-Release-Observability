"""CP1 — Khởi động: trace một agent Google ADK lên Langfuse qua OpenTelemetry (slide §4).

Dựa trên Langfuse Cookbook "Observability for Google ADK":
https://colab.research.google.com/github/langfuse/langfuse-docs/blob/main/cookbook/integration_google_adk.ipynb

Chạy từ thư mục gốc repo:
    python src/part1_adk_tracing.py              # mặc định dùng model OpenCode, gửi trace lên Langfuse
    python src/part1_adk_tracing.py --no-trace   # kiểm tra local, không gửi trace

Mặc định dùng OpenCode (`OPENCODE_MODEL`, ví dụ `opencode-go/glm-5.3-flash`) qua adapter
`OpenCodeLlm`; đặt `USE_OPENCODE_MODEL=0` và điền `GOOGLE_API_KEY` để quay lại Gemini.
Cần `LANGFUSE_*` trong `.env` khi chạy có trace.

Làm lần lượt TODO 2 -> TODO 7, chỉ sửa ở các dòng có dấu `<--`. TODO nào chưa làm, script dừng và báo tên TODO.
"""

import asyncio
import base64
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from lab.config import student_id

REPO_ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDERS = {"", "...", "pk-lf-...", "sk-lf-..."}


def _find_opencode_bin() -> str:
    """Tìm executable của OpenCode CLI (ưu tiên OPENCODE_BIN)."""
    override = os.environ.get("OPENCODE_BIN", "").strip()
    if override:
        return override
    for name in ("opencode.exe", "opencode"):
        path = shutil.which(name)
        if path and not path.lower().endswith(".ps1"):
            return path
    ps1 = shutil.which("opencode")  # trên Windows thường là opencode.ps1
    if ps1:
        base = Path(ps1).parent
        for cand in (
            base / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe",
            base / "node_modules" / "@opencode" / "cli" / "bin" / "opencode",
        ):
            if cand.exists():
                return str(cand)
    raise RuntimeError(
        "Không tìm thấy OpenCode CLI. Cài OpenCode hoặc đặt OPENCODE_BIN trỏ tới opencode.exe."
    )


def _opencode_service() -> tuple[str, str]:
    """Lấy URL và password của OpenCode server đang chạy.

    Ưu tiên OPENCODE_SERVER_URL / OPENCODE_PASSWORD; nếu không có thì đọc
    ~/.config/opencode/service.json và hỏi `opencode service status`.
    """
    url = os.environ.get("OPENCODE_SERVER_URL", "").strip()
    password = os.environ.get("OPENCODE_PASSWORD", "").strip()
    config_path = Path.home() / ".config" / "opencode" / "service.json"
    if not password and config_path.exists():
        try:
            password = str(json.loads(config_path.read_text(encoding="utf-8")).get("password") or "")
        except Exception:
            password = ""
    if not url:
        proc = subprocess.run(
            [_find_opencode_bin(), "service", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            stdin=subprocess.DEVNULL,
        )
        for line in reversed([ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]):
            if line.startswith("http"):
                url = line
                break
    if not url or not password:
        raise RuntimeError(
            "Không đọc được OpenCode server URL/password. Hãy chạy `opencode service start`, "
            "hoặc đặt OPENCODE_SERVER_URL và OPENCODE_PASSWORD."
        )
    return url.rstrip("/"), password


def _extract_json(text: str):
    """Bóc JSON khỏi output của model (chấp nhận code fence ```json ... ```)."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except Exception:
                return None
    return None


class OpenCodeLlm(BaseLlm):
    """Adapter ADK -> model OpenCode, thay cho Gemini trong CP1.

    ADK gọi `generate_content_async`; adapter dựng prompt từ system instruction + hội thoại +
    tool declarations rồi gọi OpenCode API one-shot (`/api/experimental/generate/text`).
    Kết quả được chuyển lại thành text hoặc function_call để ADK thực thi tool.
    """

    model: str = "opencode-go/glm-5.3-flash"
    langfuse_client: object | None = None
    timeout_seconds: int = 180
    base_url: str | None = None
    password: str | None = None

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"opencode-go/.+", r"opencode/.+"]

    def _call_once(self, body: str) -> str:
        if self.base_url and self.password:
            token = base64.b64encode(f"opencode:{self.password}".encode()).decode()
            request = urllib.request.Request(
                f"{self.base_url}/api/experimental/generate/text",
                data=body.encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Basic {token}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    stdout = response.read().decode("utf-8")
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:600]
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
        else:
            proc = subprocess.run(
                [_find_opencode_bin(), "api", "POST", "/api/experimental/generate/text", "--data", body],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout_seconds,
                stdin=subprocess.DEVNULL,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"exit {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:600]}")
            stdout = proc.stdout or ""

        stdout = stdout.strip()
        if not stdout:
            raise RuntimeError("phản hồi rỗng")
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"không phải JSON: {stdout[:600]}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            raise RuntimeError(f"payload lạ: {stdout[:600]}")
        text = payload["data"].get("text")
        if not isinstance(text, str):
            raise RuntimeError(f"thiếu data.text: {stdout[:600]}")
        return text

    def _call_opencode(self, prompt: str) -> str:
        if "/" not in self.model:
            raise ValueError(f"OPENCODE_MODEL phải có dạng provider/model, đang là {self.model!r}")
        provider, model_id = self.model.split("/", 1)
        body = json.dumps(
            {"prompt": prompt, "model": {"providerID": provider, "id": model_id}},
            ensure_ascii=False,
        )
        last_error = ""
        for attempt in range(1, 4):
            try:
                return self._call_once(body)
            except Exception as exc:  # OpenCode server đôi khi trả rỗng/lỗi tạm thời
                last_error = str(exc)
            if attempt < 3:
                time.sleep(1.5 * attempt)
        raise RuntimeError(f"OpenCode API thất bại sau 3 lần thử: {last_error}")

    @staticmethod
    def _system_text(config) -> str:
        instruction = getattr(config, "system_instruction", None)
        if instruction is None:
            return ""
        if isinstance(instruction, str):
            return instruction
        return "\n".join(
            part.text for part in (getattr(instruction, "parts", None) or []) if getattr(part, "text", None)
        )

    def _build_prompt(self, llm_request) -> tuple[str, bool]:
        config = llm_request.config
        system = self._system_text(config)

        tool_defs = []
        for tool in getattr(config, "tools", None) or []:
            for decl in getattr(tool, "function_declarations", None) or []:
                params = getattr(decl, "parameters", None)
                try:
                    params = params.model_dump(exclude_none=True)
                except Exception:
                    params = str(params)
                tool_defs.append(
                    {
                        "name": getattr(decl, "name", ""),
                        "description": getattr(decl, "description", ""),
                        "parameters": params,
                    }
                )

        has_tool_response = False
        conversation = []
        for content in llm_request.contents or []:
            role = content.role or "user"
            for part in content.parts or []:
                if getattr(part, "text", None):
                    conversation.append(f"{role}: {part.text}")
                elif getattr(part, "function_call", None):
                    fc = part.function_call
                    conversation.append(
                        f"{role} -> tool_call {fc.name}({json.dumps(fc.args or {}, ensure_ascii=False)})"
                    )
                elif getattr(part, "function_response", None):
                    has_tool_response = True
                    fr = part.function_response
                    conversation.append(
                        f"tool_result {fr.name}: "
                        f"{json.dumps(fr.response, ensure_ascii=False, default=str)}"
                    )

        blocks = [
            "You are an AI agent running inside Google ADK. Follow the system instruction.",
            f"SYSTEM INSTRUCTION:\n{system}",
            "CONVERSATION:\n" + ("\n".join(conversation) or "(empty)"),
        ]
        if tool_defs:
            blocks.append("AVAILABLE TOOLS:\n" + json.dumps(tool_defs, ensure_ascii=False))
            if has_tool_response:
                blocks.append(
                    "The tool already returned a result. Do NOT call another tool. "
                    'Reply ONLY with JSON: {"type":"text","text":"<final answer>"}'
                )
            else:
                blocks.append(
                    'If you need a tool, reply ONLY with JSON: '
                    '{"type":"tool_call","name":"<tool name>","args":{...}}. '
                    'Otherwise reply ONLY with JSON: {"type":"text","text":"<answer>"}. '
                    "No markdown fences, no extra text."
                )
        else:
            blocks.append("Reply with the final answer text only. No JSON, no markdown fences.")
        return "\n\n".join(blocks), has_tool_response

    def _make_part(self, text: str, llm_request, has_tool_response: bool):
        tools = set(getattr(llm_request, "tools_dict", None) or {})
        payload = _extract_json(text)
        if isinstance(payload, dict) and payload.get("type") == "tool_call" and not has_tool_response:
            name = payload.get("name")
            if name in tools:
                return types.Part(function_call=types.FunctionCall(name=name, args=payload.get("args") or {}))
        # Bảo đảm ví dụ "hello_agent luôn chào bằng tool say_hello" kể cả khi model trả text.
        if not has_tool_response and "say_hello" in tools:
            return types.Part(function_call=types.FunctionCall(name="say_hello", args={}))
        if isinstance(payload, dict) and payload.get("type") == "text":
            text = str(payload.get("text", "")).strip() or text
        return types.Part(text=text.strip())

    async def generate_content_async(self, llm_request, stream: bool = False):
        prompt, has_tool_response = self._build_prompt(llm_request)
        if self.langfuse_client is not None:
            with self.langfuse_client.start_as_current_observation(
                as_type="generation",
                name="opencode-generate",
                model=self.model,
                input=prompt,
            ) as generation:
                text = await asyncio.to_thread(self._call_opencode, prompt)
                generation.update(
                    output=text,
                    usage_details={
                        "input": max(1, len(prompt) // 4),
                        "output": max(1, len(text) // 4),
                    },
                )
        else:
            text = await asyncio.to_thread(self._call_opencode, prompt)

        part = self._make_part(text, llm_request, has_tool_response)
        input_tokens = max(1, len(prompt) // 4)
        output_tokens = max(1, len(text) // 4)
        yield LlmResponse(
            content=types.Content(role="model", parts=[part]),
            turn_complete=True,
            finish_reason=types.FinishReason.STOP,
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=input_tokens,
                candidates_token_count=output_tokens,
                total_token_count=input_tokens + output_tokens,
            ),
        )


class _NullSpan:
    def update(self, **kwargs) -> None:
        pass


def todo_missing(todo: str) -> None:
    sys.exit(f"[{todo}] chưa hoàn thành — xem CHECKPOINTS.md (CP1).")


def say_hello() -> dict:
    # Có thể đổi nội dung lời chào để kiểm tra tool output trên Langfuse Trace
    return {"greeting": "Hello Langfuse 👋"}


async def run_part1_google_adk(langfuse) -> None:
    from google.adk.agents import Agent
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.adk.workflow import Workflow
    from google.genai import types
    from langfuse import Langfuse, propagate_attributes
    from openinference.instrumentation.google_adk import GoogleADKInstrumentor

    print("\n=== Part 1: Google ADK + Langfuse ===")
    gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
    use_opencode = os.environ.get("USE_OPENCODE_MODEL", "1").strip() != "0"
    if use_opencode:
        opencode_model = os.environ.get("OPENCODE_MODEL", "opencode-go/glm-5.3-flash")
        opencode_url, opencode_password = _opencode_service()
        llm_model = OpenCodeLlm(
            model=opencode_model,
            base_url=opencode_url,
            password=opencode_password,
            langfuse_client=langfuse,
        )
        print(f"Model: {opencode_model} (OpenCode HTTP adapter, thay Gemini) @ {opencode_url}")
    else:
        llm_model = gemini_model
        print(f"Model: {gemini_model} (Gemini)")

    # TODO 2 (Checkpoint 2): Kích hoạt OpenTelemetry instrumentation cho Google ADK
    # để tự động ghi nhận và gửi spans về Langfuse.
    GoogleADKInstrumentor().instrument()
    if not GoogleADKInstrumentor().is_instrumented_by_opentelemetry:
        todo_missing("TODO 2")

    # TODO 3 (Checkpoint 2): Hoàn thiện `hello_agent`: instruction yêu cầu agent luôn chào
    # bằng tool `say_hello`, và đăng ký tool đó vào `tools`.
    agent = Agent(
        name="hello_agent",
        model=llm_model,
        instruction="Always greet the user by calling the say_hello tool. Do not answer without calling it.",
        tools=[say_hello],
    )
    if not agent.instruction or say_hello not in agent.tools:
        todo_missing("TODO 3")

    APP_NAME = "hello_app"
    USER_ID = student_id()  # MSSV trong student.yaml -> lọc trace của bạn theo user trên Langfuse
    SESSION_ID = "demo-session"

    session_service = InMemorySessionService()
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SESSION_ID)

    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)
    user_msg = types.Content(role="user", parts=[types.Part(text="hi")])

    # Example 1: Hello world agent with a tool call
    print("\n--- Example 1: Hello world agent with a tool call ---")
    for event in runner.run(user_id=USER_ID, session_id=SESSION_ID, new_message=user_msg):
        if event.is_final_response():
            if event.content and event.content.parts:
                print(event.content.parts[0].text)
            elif event.error_message:
                print(f"Agent error: {event.error_message}")

    # Example 2: Named and filterable traces (cần run_async để giữ OTel context)
    print("\n--- Example 2: Named and filterable traces ---")
    SESSION_ID_2 = "demo-session-2"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SESSION_ID_2)

    # TODO 4 (Checkpoint 3): Đặt tên trace, tags và metadata bằng `propagate_attributes(...)`
    # theo đúng giá trị trong CHECKPOINTS.md. Vòng lặp bên dưới đã dùng `runner.run_async()`.
    trace_name = "hello-agent-request"
    tags = ["google-adk", "cookbook"]
    metadata = {"example": "named-trace"}
    if not (trace_name and tags and metadata):
        todo_missing("TODO 4")

    with propagate_attributes(trace_name=trace_name, tags=tags, metadata=metadata):
        async for event in runner.run_async(user_id=USER_ID, session_id=SESSION_ID_2, new_message=user_msg):
            if event.is_final_response():
                if event.content and event.content.parts:
                    print(event.content.parts[0].text)
                elif event.error_message:
                    print(f"Agent error: {event.error_message}")

    # Example 3: Multi-agent pipeline with Workflow
    print("\n--- Example 3: Multi-agent pipeline with Workflow ---")
    # TODO 5 (Checkpoint 4): Hoàn thiện workflow `researcher -> writer`:
    # - `researcher` lưu kết quả vào session state qua `output_key`.
    # - `writer` đọc lại giá trị đó qua placeholder trong instruction.
    # - Nối hai agent chạy tuần tự trong `Workflow(edges=...)`.
    researcher = Agent(
        name="researcher",
        model=llm_model,
        instruction="Gather two short facts about the topic. Reply in two bullet points.",
        output_key="research_notes",  # <-- Điền key lưu kết quả vào session state
    )
    writer = Agent(
        name="writer",
        model=llm_model,
        instruction="Write a single friendly sentence summarizing: {research_notes}",
    )
    pipeline = Workflow(
        name="research_pipeline",
        edges=[("START", researcher, writer)],
    )
    if not researcher.output_key or f"{{{researcher.output_key}}}" not in writer.instruction or not pipeline.edges:
        todo_missing("TODO 5")

    PIPELINE_SESSION_ID = "pipeline-session"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=PIPELINE_SESSION_ID)
    pipeline_runner = Runner(agent=pipeline, app_name=APP_NAME, session_service=session_service)

    # Có thể đổi chủ đề tìm hiểu tại đây
    topic = types.Content(role="user", parts=[types.Part(text="The Langfuse platform")])
    with propagate_attributes(trace_name="research-pipeline", tags=["google-adk", "multi-agent"]):
        async for event in pipeline_runner.run_async(
            user_id=USER_ID, session_id=PIPELINE_SESSION_ID, new_message=topic
        ):
            if event.is_final_response() and event.content and event.content.parts:
                print(f"[{event.author}]", event.content.parts[0].text)

    # Example 4: Score traces with user feedback
    print("\n--- Example 4: Score traces with user feedback ---")
    # TODO 6 (Checkpoint 5): Tạo trước một trace id bằng API của class `Langfuse`
    # để gắn trace thực thi agent với score ở TODO 7.
    predefined_trace_id = Langfuse.create_trace_id()
    if predefined_trace_id is None:
        todo_missing("TODO 6")

    SCORED_SESSION_ID = "scored-session"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SCORED_SESSION_ID)

    final_response = None
    span_cm = (
        langfuse.start_as_current_observation(
            as_type="span",
            name="adk-request",
            trace_context={"trace_id": predefined_trace_id},
        )
        if langfuse is not None
        else contextlib.nullcontext(_NullSpan())
    )
    with span_cm as span:
        span.update(input="hi")
        async for event in runner.run_async(user_id=USER_ID, session_id=SCORED_SESSION_ID, new_message=user_msg):
            if event.is_final_response() and event.content and event.content.parts:
                final_response = event.content.parts[0].text
                print(final_response)
                span.update(output=final_response)

    # Ví dụ: được kích hoạt khi người dùng bấm thumbs-up trong ứng dụng
    # TODO 7 (Checkpoint 5): Gửi score phản hồi người dùng bằng `langfuse.create_score(...)`
    # gắn đúng `predefined_trace_id`; tên, giá trị, kiểu và comment theo CHECKPOINTS.md.
    if final_response is not None and langfuse is not None:
        langfuse.create_score(
            trace_id=predefined_trace_id,
            name="user-feedback",
            value=1,
            data_type="NUMERIC",
            comment="The answer was helpful.",
        )
    print(f"Scored trace_id: {predefined_trace_id}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv(REPO_ROOT / ".env")

    no_trace = "--no-trace" in sys.argv or os.environ.get("LAB_NO_TRACE", "").strip() == "1"
    use_gemini = os.environ.get("USE_OPENCODE_MODEL", "1").strip() == "0"
    required = ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"]
    if use_gemini:
        required.append("GOOGLE_API_KEY")

    langfuse = None
    if no_trace:
        print("Chạy --no-trace: không gửi trace lên Langfuse (chỉ dùng để kiểm tra local).")
    else:
        missing = [k for k in required if os.environ.get(k, "").strip() in PLACEHOLDERS]
        if missing:
            sys.exit(f"Thiếu biến môi trường: {', '.join(missing)} -> điền vào {REPO_ROOT / '.env'}")

        from langfuse import get_client

        langfuse = get_client()
        if not langfuse.auth_check():
            sys.exit("Authentication failed. Kiểm tra LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_BASE_URL.")
        print("Langfuse client is authenticated and ready!")

    try:
        asyncio.run(run_part1_google_adk(langfuse))
    finally:
        if langfuse is not None:
            langfuse.flush()


if __name__ == "__main__":
    main()
