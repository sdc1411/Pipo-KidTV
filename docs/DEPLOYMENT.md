# Hướng dẫn Triển khai Production — Pipo KidTV

Triển khai **Pipo KidTV Companion Server + Parent Web PWA** lên LXC `smarthome` (`192.168.1.22`) song song cô lập với `phincomm-r1.service` và `pipo-karaoke.service`, sau đó cài đặt & cấp quyền sâu APK **PIPO KidTV** lên **FPT Play 650** (`192.168.1.65:5555`).

## 1. Quy hoạch cổng cô lập

| Dịch vụ | Loopback | HTTP LAN | HTTPS LAN | Ghi chú |
|---|---|---|---|---|
| Phincomm R1 | `127.0.0.1:18000` | `80`, `8000` | `443` | Không chạm |
| PipoKaraoke | `127.0.0.1:18100` | `8090` | `8443` | Không chạm |
| **Pipo KidTV** | `127.0.0.1:18200` | **`8091`** | **`8444`** | `MemoryHigh=256M`, `MemoryMax=384M` |

## 2. Build Parent Web PWA & APK trước khi deploy

```powershell
# 1. Build Web PWA -> server/static/parent/
cd "c:\PROJETCS\Pipo KidTV\parent-web"
npm ci
npm run typecheck
npm test
npm run build

# 2. Build APK Android TV (armeabi-v7a)
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-17.0.19.10-hotspot"
$env:ANDROID_HOME = "C:\Users\mouri\AppData\Local\Android\Sdk"
cd "c:\PROJETCS\Pipo KidTV\tv-app"
.\gradlew.bat :app:testDebugUnitTest :app:assembleRelease --no-daemon
```

## 3. Triển khai lên LXC `smarthome` (`192.168.1.22`)

```bash
tar --exclude='server/.venv' --exclude='server/.pytest_cache' --exclude='server/.ruff_cache' \
    --exclude='__pycache__' -czf pipo-kidtv-deploy.tar.gz deploy/lxc server/app server/pyproject.toml server/static/parent
scp -o ProxyJump=none -i ~/.ssh/smarthome pipo-kidtv-deploy.tar.gz root@192.168.1.22:/tmp/
ssh -o ProxyJump=none -i ~/.ssh/smarthome root@192.168.1.22 "
  rm -rf /tmp/pipo-kidtv-deploy && mkdir -p /tmp/pipo-kidtv-deploy &&
  tar -xzf /tmp/pipo-kidtv-deploy.tar.gz -C /tmp/pipo-kidtv-deploy &&
  PIPO_KIDTV_INITIAL_ADMIN_PASSWORD='mat-khau-manh-cua-ban' bash /tmp/pipo-kidtv-deploy/deploy/lxc/install.sh &&
  rm -rf /tmp/pipo-kidtv-deploy /tmp/pipo-kidtv-deploy.tar.gz
"
```

Sau khi cài xong, lấy `TV Token` bằng lệnh:

```bash
ssh -o ProxyJump=none -i ~/.ssh/smarthome root@192.168.1.22 "pipo-kidtv-admin show-tv-token"
```

## 4. Cài đặt & Cấp quyền sâu lên FPT Play 650

```powershell
cd "c:\PROJETCS\Pipo KidTV"
.\tools\install_tv.ps1 -Device 192.168.1.65:5555 -ServerUrl "http://192.168.1.22:8091" -TvToken "<TV_TOKEN_CUA_BAN>"
```

Script tự động:
1. Cài APK `app-release.apk`.
2. Cấp `SYSTEM_ALERT_WINDOW` (lớp phủ cảnh báo, mini-timer & popup tin nhắn).
3. Cấp `GET_USAGE_STATS` & thêm `com.pipo.kidtv` vào danh sách miễn tối ưu pin.
4. Bật `KidTvAccessibilityService` (giữ nguyên các accessibility service khác đang bật).
5. Khởi chạy và ghép đôi tự động với server LXC.

## 5. Truy cập từ xa (Cloudflare Tunnel) & Telegram Bot

- **Cloudflare Tunnel (`cloudflared`):** trỏ hostname riêng (ví dụ `kidtv.tenmien.com`) về `http://127.0.0.1:18200` khi `cloudflared` chạy ngay trên LXC (khuyên dùng). Nếu `cloudflared` chạy trên máy khác thì trỏ về `http://192.168.1.22:8091` và thêm IP máy đó vào khối `geo` trong `pipo-kidtv.nginx.conf`, nếu không mọi người dùng từ xa sẽ chung một giới hạn đăng nhập. Session cookie tự bật cờ `Secure` khi đi qua HTTPS.
- **Telegram Bot:** mở Web PWA → tab **Hệ thống** → bật Telegram Bot → nhập Token từ `@BotFather` và Chat ID của bố/mẹ → bấm **Test** → **Lưu cấu hình**.
  - Các lệnh hỗ trợ: `/status`, `/msg <nội dung>`, `/popup <nội dung>`, `/lock`, `/adult`, `/standby`, `/approve <mã> <số_phút>`.

## 6. Kiểm tra sống chung an toàn & Rollback

```bash
systemctl status pipo-kidtv.service --no-pager
systemctl show phincomm-r1.service pipo-karaoke.service -p ActiveState,MainPID
curl -fsS http://192.168.1.22:8091/health
curl -fsSk https://192.168.1.22:8444/health

# Rollback khẩn cấp nếu cần
rm -f /etc/nginx/conf.d/pipo-kidtv.conf && nginx -t && systemctl reload nginx
systemctl stop pipo-kidtv.service
```
