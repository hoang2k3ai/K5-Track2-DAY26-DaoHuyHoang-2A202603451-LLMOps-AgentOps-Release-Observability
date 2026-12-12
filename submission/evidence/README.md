# Evidence · Day26

`.env` đã cấu hình Langfuse (`auth_check=True`). CP1 và CP2–CP5 đã chạy lại **có trace**.
Ảnh chụp UI Langfuse và ảnh PR GitHub vẫn cần bổ sung vì chưa push.

## Log / dữ liệu

| File | Nội dung |
|---|---|
| `github-actions-eval-gate.png` | Ảnh GitHub Actions: run xanh PR #1 (v2) và run đỏ PR #2 (v3-hotfix) |
| `github-pr-list-checks.png` | Ảnh danh sách PR: #1 ✓ 1/1 (xanh), #2 ✗ 0/1 (đỏ) |
| `cp1-langfuse.log` | CP1 gửi 4 trace thật lên Langfuse bằng OpenCode `glm-5.3-flash` |
| `cp1-no-trace-opencode.log` | Lần chạy local trước đó (không trace) |
| `langfuse_trace_ids.json` | Trace id + URL + version/tags của các trace trọng tâm |
| `cp2-init.log` | Đăng ký v1 + gắn nhãn production |
| `cp2-eval-baseline.log` | Eval v1 có trace (20 ticket) |
| `cp2-immutability.log` | So digest v1 đã sửa với digest bất biến; file khôi phục byte-identical |
| `cp3-eval-limit10.log` | Eval v1 với 10 ticket (dùng cho INCONCLUSIVE) |
| `cp3-eval-temp.log` | Eval `scratch/v1-temp.yaml` |
| `cp3-gate-inconclusive.log` | Gate `INCONCLUSIVE` vì candidate chỉ có 10 mẫu (< 15) |
| `cp3-gate-temp-fail.log` | Gate `FAIL` cho `scratch/v1-temp.yaml` (score_drop 0.0833 > 0.02) |
| `cp4-release-paused.log` | Release v2 với `--judge-timeout 0.3` → `paused` (coverage 65%) |
| `cp4-release-promoted.log` | Release v2 → `promoted` (PASS, baseline v1), có trace |
| `cp5-make-fault.log` | Sinh `v3-hotfix.yaml` từ production v2 |
| `cp5-diff.log` | Diff v2 → v3: `order_id` → `orderId` |
| `cp5-ci-red.log` | CI local cho v3-hotfix → FAIL (tool_error 1.0, score_drop 0.1167, p95 ratio 1.8683) |
| `cp5-release-blocked.log` | Release v3-hotfix → `blocked`, có trace |
| `cp5-release-override.log` | Release v3-hotfix với override + reason + ticket → `override-promoted`, có trace |
| `cp5-eval-regression.log` | Eval production sau override → score 85.0%, tool_error 100%, có trace |
| `cp5-rollback.log` | Rollback về v2 → `rolled-back` |
| `b2-drift.log` | PSI 1.2733 → drift |
| `b2-eval-peak.log` | Eval production trên dataset peak → score 90.0%, có trace |

## Trace trọng tâm (chi tiết trong `langfuse_trace_ids.json`)

| Mục | Trace id |
|---|---|
| CP1 Example 1 (tool span) | `08fd7a7b7c1f03b9bd7c833d748e330c` |
| CP1 Example 2 (named/tags/metadata) | `fa0f58e52503709bfdab7f8c4948de12` |
| CP1 Example 3 (researcher/writer) | `beb08f2ae87c143ab2111c6fa496c903` |
| CP1 Example 4 (score) | `8a4fa07eb07405f1b77588140f02f965` |
| CP2 v1 T001 (escalate sai) | `8f5ef26c9c9b3d0de2a206da855dd1b3` |
| CP2 v1 T006 (escalate sai) | `b40489e19b8db6c878a04d7a845ca05a` |
| CP4 v2 T001 (escalate đúng) | `b4fcc03bc5574e090483a18049208632` |
| CP5 v3 T001 (tool error) | `ce50df88b835a1050eb0b8e0d7e9fa9d` |
| CP5 v3 T003 (tool error) | `1292249bb8aa552504e1d74ce20dda60` |
| CP5 production v3 eval T001 | `a2d0abf9720d0ff13b698d8f5b484aec` |

## Còn thiếu

1. **Ảnh chụp PR**: đã có `github-actions-eval-gate.png` và `github-pr-list-checks.png`.
   Nếu muốn khớp tuyệt đối rubric, có thể chụp thêm tab **Checks** của từng PR
   (`cp4-pr-green.png`, `cp5-pr-red.png`) — tùy chọn.
2. Nộp link repo trên LMS.

## Lưu ý OpenCode

- CP1 mặc định dùng `opencode-go/glm-5.3-flash` qua HTTP API của OpenCode server.
- Cần OpenCode server đang chạy: `opencode service status`.
- Đổi model: `$env:OPENCODE_MODEL='opencode-go/qwen3.8-flash'`.
- Quay lại Gemini: `$env:USE_OPENCODE_MODEL='0'` + `GOOGLE_API_KEY` trong `.env`.
