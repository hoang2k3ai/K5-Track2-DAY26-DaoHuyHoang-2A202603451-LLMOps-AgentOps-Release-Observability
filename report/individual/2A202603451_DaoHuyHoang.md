# Báo cáo cá nhân · Day26 Release gate — DaoHuyHoang-2A202603451

> Mọi số liệu dưới đây lấy từ report/audit do CLI sinh trong chính repo này. Các lần chạy đều đã gửi trace
> thật lên Langfuse; trace id/URL nằm trong từng mục và `submission/evidence/langfuse_trace_ids.json`.

## 1. Thông tin

- Họ tên: Đào Huy Hoàng
- MSSV (trùng `student.yaml`): 2A202603451
- Email: (điền khi nộp LMS)
- Link repository: https://github.com/hoang2k3ai/K5-Track2-DAY26-DaoHuyHoang-2A202603451-LLMOps-AgentOps-Release-Observability
- Dataset version (in ra khi chạy `eval`): `ds-9009cddfc4` (main), `ds-03f464405a` (peak)
- Hệ điều hành / Python: Windows 11 / Python 3.12.10 (đề khuyến nghị 3.11; phần lõi CP2–CP5 chạy được trên 3.12)

## 2. CP1 — Trace agent ADK

Đã hoàn thành code TODO 2–7 trong `src/part1_adk_tracing.py`, và **thay Gemini bằng model OpenCode**
theo yêu cầu: thêm adapter `OpenCodeLlm(BaseLlm)` gọi OpenCode HTTP API
(`/api/experimental/generate/text`) với model `opencode-go/glm-5.3-flash`.

- TODO 2: `GoogleADKInstrumentor().instrument()`.
- TODO 3: `hello_agent` có instruction bắt buộc gọi tool và `tools=[say_hello]`.
- TODO 4: trace `hello-agent-request`, tags `["google-adk", "cookbook"]`, metadata `{"example": "named-trace"}`.
- TODO 5: `researcher.output_key = "research_notes"`, writer đọc `{research_notes}`, pipeline `Workflow(edges=[("START", researcher, writer)])`.
- TODO 6: `predefined_trace_id = Langfuse.create_trace_id()`.
- TODO 7: `langfuse.create_score(trace_id=..., name="user-feedback", value=1, data_type="NUMERIC", comment="The answer was helpful.")`.

**Vì sao Example 2 phải dùng `run_async()`:** `runner.run()` chạy agent trên background worker thread, nên
OpenTelemetry context — và mọi thứ đặt bằng `propagate_attributes` (tên trace, tags, metadata) — không đi vào
các span do ADK tạo. `runner.run_async()` chạy trong context hiện tại nên trace name/tags/metadata mới gắn đúng
vào trace. Nếu dùng `run()`, trace vẫn có thể xuất hiện nhưng bị đặt tên mặc định và thiếu tag/metadata.

**Đã chạy gửi trace thật lên Langfuse:** `python src/part1_adk_tracing.py` (không `--no-trace`) →
log `submission/evidence/cp1-langfuse.log`; danh sách trace/URL ở `submission/evidence/langfuse_trace_ids.json`.

| Ví dụ | Trace id | Nội dung đã kiểm tra trên Langfuse |
|---|---|---|
| Example 1 | `08fd7a7b7c1f03b9bd7c833d748e330c` | trace `invocation [hello_app]`, có span tool `say_hello`, generation và agent_run |
| Example 2 | `fa0f58e52503709bfdab7f8c4948de12` | trace `hello-agent-request`, tags `google-adk`, `cookbook`, metadata `example=named-trace` |
| Example 3 | `beb08f2ae87c143ab2111c6fa496c903` | trace `research-pipeline`, tags `google-adk`, `multi-agent`, span riêng `researcher`/`writer` + generation |
| Example 4 | `8a4fa07eb07405f1b77588140f02f965` | trace `adk-request`, score `user-feedback = 1` (NUMERIC) |

Link trace (project `cmxk455re042dad0g30uhngbm`):
- https://us.cloud.langfuse.com/project/cmxk455re042dad0g30uhngbm/traces/08fd7a7b7c1f03b9bd7c833d748e330c
- https://us.cloud.langfuse.com/project/cmxk455re042dad0g30uhngbm/traces/fa0f58e52503709bfdab7f8c4948de12
- https://us.cloud.langfuse.com/project/cmxk455re042dad0g30uhngbm/traces/beb08f2ae87c143ab2111c6fa496c903
- https://us.cloud.langfuse.com/project/cmxk455re042dad0g30uhngbm/traces/8a4fa07eb07405f1b77588140f02f965

- Ảnh chụp UI: **không bắt buộc** vì cả 4 trace đã bật public; link mở được không cần đăng nhập
  (đã kiểm tra HTTP 200). Nếu muốn nộp kèm ảnh, chụp 4 trace theo link ở trên.
  `GOOGLE_API_KEY` không còn cần thiết ở chế độ OpenCode; đặt `USE_OPENCODE_MODEL=0` nếu muốn quay lại Gemini.

## 3. CP2 — Release unit và baseline

- Digest của v1: `sha256:417e8368e80dc27a` (file `release/bundles/v1.yaml`, đã đăng ký trong `release/registry.json`).
- `compute_digest` chỉ băm `PINNED_FIELDS = ("model", "params", "prompt", "tools")`, chuẩn hóa JSON có
  `sort_keys=True` (đệ quy, kể cả key lồng trong `params`/`tools`) rồi lấy 16 hex đầu của SHA-256.
- Các trường mô tả như `name`, `description`, `commit_message` **không** vào digest vì không đổi hành vi;
  đổi `temperature` 0.2 → 0.3 làm digest đổi thành `sha256:f749318531a3be89` (đã kiểm chứng, xem
  `submission/evidence/cp2-immutability.log`).

**Metric baseline v1** (`submission/reports/eval-v1-417e8368.json`):

| n | score | category | priority | escalate | json_valid | tool_error | p95 | cost/item |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 80.0% | 100.0% | 80.0% | **60.0%** | 100.0% | 0.0% | 1073.5 ms | $0.000065 |

**Field yếu nhất: `escalate` (60%)**, sau đó `priority` (80%). Hai ticket minh họa (gold `escalate=false`
nhưng v1 trả `true`):

- `T001` — đơn `LX730226` giao trễ 2 ngày, khách chỉ hỏi trạng thái; v1 trả
  `{"category":"giao_tre","priority":"P2","escalate":true,...}` → sai `escalate`.
- `T006` — đơn `LX518144` đã trả hàng, đang chờ hoàn tiền; v1 trả `escalate:true` → sai.

- Trace id của 2 ticket này (version `v1-417e8368`):
  - `T001`: `8f5ef26c9c9b3d0de2a206da855dd1b3`
  - `T006`: `b40489e19b8db6c878a04d7a845ca05a`

**Vì sao không được sửa `v1.yaml` sau khi đăng ký:** registry lưu digest bất biến. Khi file bị sửa,
`run.py` so digest file với digest trong registry và dừng với thông báo “đã bị sửa sau khi đăng ký”, thay vì
eval một bundle không còn là version đã phát hành. Muốn thay đổi phải tạo bundle mới (v2), còn version cũ vẫn
là mốc rollback. Đã thử sửa tạm rồi khôi phục byte-identical (`restored=True`), file v1 hiện vẫn khớp digest.

## 4. CP3 — Eval gate

- **Lần INCONCLUSIVE** (`submission/evidence/cp3-gate-inconclusive.log`):
  `gate --baseline eval-v1-417e8368.json --candidate cp3-v1-limit10.json` → `INCONCLUSIVE`,
  lý do `candidate có 10 mẫu < min_samples 15`, exit code 2.
- **Lần thử bundle `scratch/v1-temp.yaml`** (chỉ đổi `temperature` 0.2 → 0.5, digest
  `sha256:594ca56e14ea33a1`; `submission/evidence/cp3-gate-temp-fail.log`): gate → `FAIL`.
  `score_drop = 0.0833 > 0.02`; các check còn lại đạt (`json_valid 1.0`, `tool_error 0.0`,
  `p95_ratio 1.0`, `cost_ratio 1.0`). Report candidate: score 71.7% (cat 95%, pri 65%, esc 55%).
- **INCONCLUSIVE khác FAIL:** FAIL nghĩa là “đủ bằng chứng và có check không đạt”; INCONCLUSIVE nghĩa là
  “chưa đủ bằng chứng để kết luận” (thiếu metric, quá ít mẫu, judge coverage thấp, baseline không có p95/cost).
  Không được coi INCONCLUSIVE là PASS vì chưa chứng minh được candidate an toàn — cho đi tiếp là quyết định
  không có căn cứ.
- **Vì sao `score_drop` so với baseline:** ngưỡng tuyệt đối không bắt được “tụt vài điểm nhưng vẫn trên ngưỡng”.
  Với bundle temp, điểm 71.7% vẫn có thể qua một ngưỡng tuyệt đối đặt ở 70%, nhưng tụt 8.33 điểm so với
  production v1 (80%) là regression rõ ràng. So với baseline neo theo đúng thứ đang chạy production.

## 5. CP4 — Candidate và phát hành

**`v2.yaml` sửa gì:** giữ `model: logix-mini`, `temperature: 0.2`, `max_tokens: 256`; bổ sung vào prompt
định nghĩa đầy đủ 5 category, luật `P1/P2/P3`, luật `escalate` (khi nào true/false), một ví dụ và yêu cầu
chỉ trả JSON. Mục tiêu trực tiếp: sửa `escalate` 60% và `priority` 80% của v1.

| Metric | v1 | v2 |
|---|---:|---:|
| score | 80.0% | **96.7%** |
| category / priority / escalate | 100% / 80% / 60% | 100% / **100%** / **90%** |
| p95 latency | 1073.5 ms | 1174.7 ms |
| cost / item | $0.000065 | $0.000103 |

- Gate v2: `PASS`; `score_drop = -0.1667`, `json_valid 1.0`, `tool_error 0.0`, `p95_latency_ratio 1.0943`
  (giới hạn 1.3), `cost_ratio 1.5846` (giới hạn 2.0). Đánh đổi: chậm hơn ~9.4%, đắt hơn ~58.5% nhưng vẫn
  còn dư địa so với policy; đổi lại `priority` +20 điểm và `escalate` +30 điểm.
- Release `paused`: `rel-1c125f577a` (08:03:31 UTC), `judge-timeout 0.3` → coverage 65% < 90% →
  `INCONCLUSIVE` → action `paused`, production vẫn v1 (`submission/evidence/cp4-release-paused.log`).
- Release `promoted`: `rel-8965749947` (08:03:39 UTC) → `PASS` → `promoted`, production v2
  (`submission/evidence/cp4-release-promoted.log`).
- PR có check `eval-gate` xanh: **PR #1** https://github.com/hoang2k3ai/K5-Track2-DAY26-DaoHuyHoang-2A202603451-LLMOps-AgentOps-Release-Observability/pull/1
  (`day26/v2` → `main`, check `gate` = **success**; ảnh `github-actions-eval-gate.png`,
  `github-pr-list-checks.png`). Log release v1 → v2 PASS là `cp4-release-promoted.log`;
  bản đỏ của v3 là `cp5-ci-red.log`.
- So sánh cùng ticket `T001`: v1 trả `escalate:true` (sai) tại trace `8f5ef26c9c9b3d0de2a206da855dd1b3`;
  v2 trả `escalate:false` (đúng) tại trace `b4fcc03bc5574e090483a18049208632` (version `cand-b71bee6b`).

## 6. CP5 — Báo cáo sự cố hotfix

**Timeline (UTC, từ `release/audit_log.jsonl`):**

| Giờ | Sự kiện | Release id |
|---|---|---|
| 08:03:31 | v2 `paused` (thiếu judge coverage) | `rel-1c125f577a` |
| 08:03:39 | v2 `promoted` | `rel-8965749947` |
| 08:03:52 | hotfix v3 bị gate chặn (`blocked`) | `rel-6a5cf68c2e` |
| 08:04:04 | Sales ép override, `override-promoted` | `rel-b9d1f3d00d` |
| 08:04:11 | rollback về v2, `rolled-back` | `rel-b90fdaf892` |

**Thay đổi trong hotfix** (`diff v2 → v3-hotfix`, digest `sha256:50d0a7e459c96e1f`): chỉ trường pinned
`tools` đổi — tham số `order_id` → `orderId` trong schema `lookup_order`, commit message
“Đồng bộ naming camelCase theo Order API v2”.

**Nguyên nhân gốc và chuỗi bằng chứng:**

1. Bundle đổi schema tool nhưng backend vẫn nhận `order_id`.
2. Mọi ticket cần tra cứu đơn đều tool error: `tool_error_rate = 1.0` (11/11 ticket `needs_lookup`).
3. `priority_acc` rơi 100% → 65%, score 96.7% → 85.0% (`score_drop = 0.1167`), p95 1174.7 → 2194.7 ms
   (`p95_latency_ratio = 1.8683`) vì tool error cộng 1200 ms.
4. Gate FAIL ở 3 check: `tool_error_rate`, `score_drop`, `p95_latency_ratio`
   (`submission/evidence/cp5-ci-red.log`, `cp5-release-blocked.log`).
5. Hai ticket minh họa (report `rel-6a5cf68c2e-candidate.json`, version `cand-50d0a7e4`): `T001` và `T003`,
   đều `tool_error=true`, `needs_lookup=true`, priority bị hạ xuống P3.
   Trace id: `T001` = `ce50df88b835a1050eb0b8e0d7e9fa9d`, `T003` = `1292249bb8aa552504e1d74ce20dda60`.
   Trace production sau override (version `v3-50d0a7e4`): `T001` = `a2d0abf9720d0ff13b698d8f5b484aec`.

**Nếu policy chỉ có ngưỡng tuyệt đối:** với ngưỡng tuyệt đối kiểu `score >= 80%`, hotfix **không bị bắt**
vì score vẫn 85%; `json_valid_rate` cũng vẫn 100%. Trong policy hiện tại, may mắn có thêm
`tool_error_rate <= 0.05` nên lỗi bị bắt (1.0 > 0.05). Bài học: cần cả absolute cho chỉ số an toàn
(tool error, JSON) và relative `score_drop` để bắt tụt chất lượng dù vẫn “trên ngưỡng”.

**Override:** `--override emergency-promotion-v1 --reason "Sales yeu cau phat hanh khan cap trong toi nay; da xac nhan rollback nhanh ve v2" --ticket INC-20261212-01` → `OVERRIDE-PROMOTED`, production v3.
Override chỉ nên cho phép qua allowlist có tên, bắt buộc reason + ticket, ghi audit, có người duyệt thứ hai,
hết hạn theo thời gian và tự động cảnh báo khi dùng.

**Rollback:** `rollback --to-version 2 --reason "..." --ticket INC-20261212-01` → production về v2 trong
~7 giây (08:04:04 → 08:04:11). Rollback chỉ dời nhãn `production`, không build/deploy lại, nên nhanh hơn
rollback code (không chờ CI, không chờ artifact, không có bước deploy).

**Phòng ngừa đề xuất:** thêm contract test schema tool ↔ backend vào CI; chặn thay đổi `tools`/`model` nếu
không có eval; giữ `score_drop` và `tool_error_rate` là check bắt buộc; canary theo session + alert
`tool_error_rate`; review bắt buộc cho mọi thay đổi bundle sau giờ làm việc.

- PR check đỏ: **PR #2** https://github.com/hoang2k3ai/K5-Track2-DAY26-DaoHuyHoang-2A202603451-LLMOps-AgentOps-Release-Observability/pull/2
  (`day26/v3-hotfix` → `day26/v2`, check `gate` = **failure**; ảnh `github-actions-eval-gate.png`,
  `github-pr-list-checks.png`).

## 7. Bonus

**B1 — Canary sticky (`src/lab/canary.py`, `tests/test_my_canary.py`):** đã cài `assign`/`abort`.
4 test riêng kiểm tra: (1) session đã gán là stable vẫn stable khi tỉ lệ tăng 5% → 100% (test này sẽ fail
nếu `assign` bốc thăm lại mỗi lượt); (2) `abort` trả đúng danh sách session canary đang mở, session mới đi
stable; (3) `end_session` giải phóng assignment; (4) từ chối percent ngoài 0..100.
Hash ổn định theo `session_id` **chưa đủ** nếu mỗi lượt vẫn so bucket với tỉ lệ hiện tại: khi tỉ lệ tăng
5% → 25%, một session có bucket 10 sẽ đổi từ stable sang canary giữa ticket. Phải lưu cohort một lần.

**B2 — Drift (`src/lab/drift.py`, log `submission/evidence/b2-drift.log`):** PSI giữa phân phối category
của bộ ticket thường và mùa cao điểm = **1.2733 → `drift`**.

| category | của bạn | cao điểm |
|---|---:|---:|
| giao_tre | 35.0% | 57.5% |
| hang_hong | 30.0% | 5.0% |
| sai_dia_chi | 20.0% | 17.5% |
| hoan_tien | 15.0% | 10.0% |
| khac | 0.0% | 10.0% |

Không đổi bundle nhưng eval production trên `peak` (`b2-eval-peak.json`) tụt còn score **90.0%**
(category 80%, priority 95%, escalate 95%, json_valid 95%) so với 96.7% trên main. Đề xuất cảnh báo:
PSI < 0.1 ổn định, 0.1–0.2 theo dõi, > 0.2 drift — nhưng chỉ page khi PSI > 0.2 **và** metric nghiệp vụ
(score/category) tụt quá ngưỡng, để tránh báo động giả do mùa vụ.

## 8. Khó khăn và cách xử lý

- Máy chỉ có Python 3.12.10, không có 3.11; phần lõi CP2–CP5 không phụ thuộc phiên bản nên vẫn chạy.
- `.env` đã cấu hình Langfuse; `auth_check()` = True. CP1 và toàn bộ CP2–CP5 đã chạy lại **có trace**.
  Tất cả trace trọng tâm đã bật **public** (mở link không cần đăng nhập, đã kiểm tra HTTP 200);
  danh sách ở `submission/evidence/LANGFUSE_LINKS.md` và `langfuse_trace_ids.json`.
- Đã cài `langfuse`, `google-adk`, `openinference-instrumentation-google-adk`.
- Adapter OpenCode đọc URL/password từ `~/.config/opencode/service.json` + `opencode service status`;
  cần OpenCode server đang chạy. Model `deepseek-v4.1-flash` trả rỗng ở lượt 2 khi chạy trong ADK,
  nên đổi mặc định sang `opencode-go/glm-5.3-flash` (đã chạy hết 4 ví dụ).
- Langfuse Cloud đã bỏ API traces/scores v2–v3 từ 16/11/2026; dùng `/api/public/v2/observations` và
  `/api/public/v3/scores` để kiểm tra trace/score.
- Console Windows mặc định cp1252 gây `UnicodeEncodeError` khi in tiếng Việt; xử lý bằng
  `PYTHONIOENCODING=utf-8` khi chạy lệnh.
- **Đã push GitHub**: `main` có đầy đủ code/report/audit; PR #1 (v2) check xanh, PR #2 (v3-hotfix) check đỏ.
  Tài khoản dùng: `hoang2k3ai`; xem `submission/evidence/PR_CHECKS.md`,
  `github-actions-eval-gate.png`, `github-pr-list-checks.png`.
- Còn nộp link repo trên LMS (repo đã public).

## 9. Tự đánh giá

- C1: 10/10 — code TODO 2–7 + adapter OpenCode, 4 trace public (tool span, tag/metadata, pipeline, score).
- C2: 14/15 — digest + test + registry + report v1 + field yếu + 2 trace public; thiếu ảnh lọc version (tùy chọn).
- C3: 21/25 — test pass, có log INCONCLUSIVE và FAIL, giải thích đúng.
- C4: 20/20 — v2 PASS, số liệu trước/sau, đánh đổi, audit paused + promoted, trace v1/v2 public, PR #1 check xanh + ảnh.
- C5: 20/20 — blocked/override/rollback đúng, nguyên nhân gốc có diff + check + trace public, PR #2 check đỏ + ảnh.
- C6: 9/10 — repo đã push/public, report đúng tên; còn nộp link LMS.
- Bonus: B1 5/5 (code + 4 test riêng), B2 4–5/5 (PSI + log + diễn giải).
- Điều học được nhiều nhất: release unit phải là **config bundle có digest**; gate phải phân biệt
  “không đạt” với “chưa đủ bằng chứng”; và rollback bằng dời nhãn nhanh hơn rollback code rất nhiều.

## 10. Tài liệu tham khảo

- Langfuse cookbook “Observability for Google ADK” (GoogleADKInstrumentor, `run_async`, `create_trace_id`, `create_score`).
- Google ADK `BaseLlm` + OpenCode HTTP API one-shot (`POST /api/experimental/generate/text`, Basic auth từ `service.json`).
- Google ADK workflow docs (`Workflow(edges=[("START", researcher, writer)])`, `output_key`).
- Đề bài Day26: `README.md`, `CHECKPOINTS.md`, `RULES.md`, `RUBRIC.md`, `SUBMISSION.md`.
- Công cụ AI: trợ lý OpenCode được dùng để đọc đề, cài code CP2–CP5/bonus, chạy thử và soạn báo cáo;
  số liệu và quyết định release lấy từ chính các lần chạy trong repo này.
