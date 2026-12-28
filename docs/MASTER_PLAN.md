# Kế hoạch Tổng thể & Đặc tả Kỹ thuật — Pipo KidTV

## 1. Mục tiêu sản phẩm

Xây dựng hệ thống kiểm soát thời gian sử dụng TV **FPT Play 650** dành cho gia đình có **2 bé khác cấp học** (bé Tiểu học lớp 3–5 và bạn THCS lớp 8) dùng chung TV với bố mẹ:

- Mở TV phải làm ngắn gọn bài tập **Toán / Tiếng Anh / môn học tùy chỉnh** (Địa lý, Lịch sử, Khoa học...) trước khi truy cập ứng dụng giải trí.
- **100% thông số cấu hình linh hoạt trên Web PWA của bố mẹ**: chế độ mở khóa (*theo phiên* hoặc *1 lần đầu ngày*), hạn mức ngày thường/cuối tuần, khung giờ cấm (qua đêm & giờ học), mã PIN bố mẹ/bé, danh sách app chặn/cho phép trên Box 650, kho môn học & câu hỏi mở rộng, cảnh báo trước khi hết giờ, HDMI-CEC Standby, Telegram Bot, Zalo Bot, AI API Key. (Web Push **chưa làm**: hiện chỉ có chỗ lưu cấu hình.)
- **Xin thêm giờ tùy chỉnh hai chiều**: bé chọn nhanh (`+10p`, `+15p`, `+30p`) hoặc tự nhập số phút (`1–120p`); bố mẹ có thể duyệt đúng số phút bé xin, từ chối, hoặc tự nhập số phút cho phép khác (ví dụ duyệt `+5p` thay vì `10p`) qua cả Web PWA lẫn Telegram.
- **Tin nhắn từ bố mẹ lên TV**: chế độ *Banner mép trên* hoặc *Popup bắt bấm OK* (có biên nhận đã đọc), kèm tùy chọn đọc bằng giọng nói **Google TTS** Tiếng Việt.

## 2. Lộ trình 4 Milestone

| Milestone | Phạm vi | Tiêu chí hoàn tất |
|---|---|---|
| **M1 — Companion Server (`server/`)** | FastAPI, SQLite WAL, Auth/Session, Profiles/Schedules/Apps, Dynamic Subjects/Questions/Import/AI, Math Generator, Overtime, Messages/Templates, Control/Heartbeat, Analytics, WebSocket Hub, Telegram/Zalo Bot worker, CLI (Web Push chưa làm) | `ruff` 0 lỗi, `pytest` 100% xanh |
| **M2 — Parent Web PWA (`parent-web/`)** | React 19 + Vite + TS chuẩn **PIPO Light Luxury** (`SVN-Gilroy`, `CustomAlert`, Modal Safety, 5 tab: Live, Nhắn TV, Hồ sơ, Bài tập, Hệ thống), build ra `server/static/parent/` | `tsc --noEmit`, `vitest`, `vite build` xanh |
| **M3 — TV App (`tv-app/`)** | Kotlin + Jetpack Compose for TV (`armeabi-v7a`, giao diện **Pastel Sáng**), `AccessibilityService` + Overlay + `UsageStats` + TTS + HDMI-CEC, cache offline (tự cập nhật OTA APK chưa làm, cài bằng `tools/install_tv.ps1`) | Unit test & `assembleRelease` thành công |
| **M4 — Triển khai & Kiểm thử thực tế** | Deploy cô lập lên LXC `192.168.1.22` (`:18200` / `:8091` / `:8444`), cài & cấp quyền ADB lên FPT Play 650 (`192.168.1.65:5555`), cấu hình Cloudflare Tunnel/Telegram | E2E thực tế trên TV & điện thoại |

## 3. Quy hoạch Cơ sở dữ liệu (SQLite WAL)

- `system_settings`: cấu hình toàn cục (hash PIN bố mẹ, hash mật khẩu PWA, `tv_token`, cảnh báo 1/2, mini-timer, TTS, `standby_sec`, `hdmi_cec_enabled`, `adult_auto_lock`, Telegram, Zalo, AI provider/key, số phiên bản APK).
- `child_profiles`: hồ sơ từng bé + toàn bộ quy tắc mở khóa, hạn mức, phạt trả lời sai, PIN riêng, đổi Sao thưởng, `subject_weights_json`.
- `blocked_schedules`: các khung giờ cấm theo từng bé (`start_hhmm`, `end_hhmm`, `days_mask` bitmask `T2=1..CN=64`, hỗ trợ qua đêm).
- `tv_apps` & `child_app_rules`: danh sách app đồng bộ từ Box 650 và quy tắc Smart Blacklist theo từng bé.
- `subjects` & `questions`: môn học mở rộng động (`is_builtin`, `has_generator`, `tts_enabled`) và ngân hàng câu hỏi trắc nghiệm 4 đáp án.
- `daily_usage`: theo dõi thời gian sử dụng, số phiên đã mở, số lần xin thêm giờ, phút bonus và `session_expires_at` theo ngày (`Asia/Ho_Chi_Minh`).
- `overtime_requests`: yêu cầu xin thêm giờ (`requested_minutes`, `approved_minutes`, `reason`, `status`, `decided_by`).
- `tv_messages` & `message_templates`: lịch sử tin nhắn kèm biên nhận `ack` và mẫu tin 1 chạm.
- `quiz_attempts`: lịch sử trả lời câu hỏi phục vụ biểu đồ & thống kê chủ đề bé hay sai.
- `push_subscriptions`: để dành cho Web Push (chưa làm).

## 4. Giao thức WebSocket

- **TV Endpoint:** `GET /ws/tv?token=<tv_token>`
- **Parent Endpoint:** `GET /ws/parent` (yêu cầu cookie session hợp lệ hoặc `?token=<session>`)
- **Định dạng gói tin:** `{"event": "<name>", "payload": { ... }, "ts": "<ISO-8601>"}`
- **Sự kiện chính:**
  - Server → TV: `tv_message`, `overtime_decided`, `control_command` (`lock` | `add_minutes` | `adult_mode` | `standby`), `config_updated`.
  - Server → Parent: `live_update`, `overtime_created`, `overtime_decided`, `message_acked`, `tv_unlocked`, `config_updated`.

## 5. Bảo mật & Chống lách

- Mật khẩu PWA và PIN bố mẹ lưu dưới dạng hash `PBKDF2-HMAC-SHA256` kèm salt ngẫu nhiên.
- Session cookie `pipo_kidtv_session` ký HMAC-SHA256 (`HttpOnly`, `SameSite=Lax`, tự bật `Secure` qua HTTPS/Tunnel), kèm rate limit chống brute-force ở `/api/auth/login`.
- API điều khiển của TV tách riêng qua `X-TV-Token`.
- Trên Box 650: khóa cứng `com.android.settings`, `com.android.tv.settings`, `com.google.android.packageinstaller`, `com.android.packageinstaller`; `com.android.vending` (CH Play) mặc định tắt, bố mẹ có thể bật cho từng bé.
