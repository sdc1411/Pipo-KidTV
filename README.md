# Pipo KidTV

Hệ thống **quản lý thời gian xem TV & học tập trước khi mở khóa** dành cho Android TV **FPT Play 650** (Android 11 / `API 30`, `armeabi-v7a`).

## Kiến trúc 3 thành phần

| Thư mục | Vai trò | Công nghệ |
|---|---|---|
| `server/` | Companion Server, SQLite WAL, WebSocket Hub, bộ sinh đề Toán + ngân hàng câu hỏi động, Telegram Bot & AI sinh đề | FastAPI, Python 3.12, `aiosqlite`, `httpx` |
| `parent-web/` | Web PWA quản lý toàn diện cho bố mẹ (chuẩn **PIPO Light Luxury**, truy cập LAN & từ xa qua Cloudflare Tunnel) | React 19, Vite, TypeScript |
| `tv-app/` | Ứng dụng khóa & bài tập trên FPT Play 650 (`AccessibilityService` + Overlay + TTS + HDMI-CEC) | Kotlin, Jetpack Compose for TV (`armeabi-v7a`) |
| `deploy/lxc/` | Bộ cài systemd, Nginx (`:8091` / `:8444`) cho Proxmox LXC `smarthome` (`192.168.1.22`) | Bash, systemd, Nginx |
| `tools/` | Script PowerShell cài APK & cấp quyền ADB trên FPT Play 650 (`192.168.1.65:5555`) | PowerShell |

## Quy hoạch cổng cô lập trên LXC `192.168.1.22`

| Dịch vụ | Loopback | HTTP LAN | HTTPS LAN | Ghi chú |
|---|---|---|---|---|
| **Phincomm R1** (không chạm) | `127.0.0.1:18000` | `:80` / `:8000` | `:443` | Tuyệt đối không sửa/restart |
| **PipoKaraoke** (không chạm) | `127.0.0.1:18100` | `:8090` | `:8443` | Chạy song song độc lập |
| **Pipo KidTV** | `127.0.0.1:18200` | `:8091` | `:8444` | Dùng lại TLS cert read-only, không HSTS |

## Phát triển & Kiểm thử (Milestone 1 — Backend Server)

```powershell
cd "c:\PROJETCS\Pipo KidTV\server"
C:\Users\mouri\AppData\Local\Programs\Python\Python312\python.exe -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\pytest.exe -q
```

Chạy dev server cục bộ:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --host 0.0.0.0 --port 18200
```

## Tài liệu

- Kế hoạch tổng thể & đặc tả kỹ thuật: [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md)
