# YT Saver — Ứng dụng web tải video YouTube cục bộ

Ứng dụng web đơn giản chạy trên máy cá nhân (FastAPI + `yt-dlp`) với giao diện tiếng Việt hiện đại để phân tích và tải các video YouTube công khai không có DRM.

> **Lưu ý sử dụng:** Công cụ này chỉ hỗ trợ tải các video công khai **không có DRM** mà bạn sở hữu, được cấp phép sử dụng hoặc thuộc giấy phép Creative Commons / phạm vi công cộng. Các nội dung có DRM (như phim mua/thuê trên YouTube Movies), video riêng tư hoặc dành riêng cho hội viên không được hỗ trợ.

## Tính năng chính

- Dán liên kết YouTube (`youtube.com`, `youtu.be`, Shorts, v.v.) để xem trước ảnh thu nhỏ, tiêu đề, kênh, thời lượng và lượt xem.
- Chọn chất lượng video MP4 (tự động, 2160p/4K, 1440p/2K, 1080p, 720p, 480p, 360p) hoặc chỉ tải âm thanh (`M4A` / `MP3`).
- Tùy chọn tải kèm phụ đề tiếng Việt (`vi`) hoặc tiếng Anh (`en`) khi video có sẵn.
- Hàng đợi tải xuống hiển thị tiến trình %, tốc độ, thời gian còn lại theo thời gian thực và hỗ trợ **hủy tác vụ**.
- Quản lý thư viện tệp đã tải trong `downloads/`: tải lại qua trình duyệt, xóa tệp hoặc mở thẳng thư mục lưu trữ.
- Tự động phát hiện trạng thái `FFmpeg`: vẫn tải bình thường ngay cả khi chưa cài `FFmpeg`.

## Yêu cầu hệ thống

- Python 3.10 trở lên (đã kiểm thử với Python 3.13)
- *(Khuyến nghị, không bắt buộc)* **FFmpeg** để ghép hình + tiếng độ phân giải cao (1080p/2K/4K) và xuất âm thanh `MP3`:
  ```powershell
  winget install Gyan.FFmpeg
  ```

## Cài đặt & chạy nhanh

### Cách 1: Chạy bằng `start.bat` (Windows)
Nhấp đúp vào `start.bat`. Script sẽ tự kiểm tra/cài đặt phụ thuộc, chạy máy chủ cục bộ và mở trình duyệt tại `http://127.0.0.1:8000`.

### Cách 2: Chạy bằng dòng lệnh
```powershell
pip install -r requirements.txt
python run.py
```

Sau đó truy cập `http://127.0.0.1:8000` (hoặc `http://<IP-LAN>:8000` từ thiết bị khác cùng Wi-Fi/mạng LAN).

## Chia sẻ trang web cho máy khác truy cập

- **Cùng Wi-Fi / mạng LAN:** Mở `http://<IP-LAN>:8000` (địa chỉ IP LAN sẽ được in ra khi chạy `python run.py`).
- **Qua Internet (link HTTPS công khai tạm thời):** Giữ server đang chạy, sau đó nhấp đúp `share.bat` để tạo đường dẫn `https://*.trycloudflare.com` qua Cloudflare Quick Tunnel (không cần mở port router).
- **Bảo mật:** Tính năng **Mở thư mục** trên máy chủ tự động bị khóa với mọi kết nối từ xa (mạng LAN hoặc tunnel) để tránh máy khác mở cửa sổ trên máy của bạn; máy khác vẫn tải tệp trực tiếp về thiết bị qua nút **Tải về máy**.

## Cấu trúc thư mục

```text
movie-dowload/
├── app/
│   ├── config.py        # Cấu hình đường dẫn, kiểm tra URL YouTube, phát hiện FFmpeg
│   ├── downloader.py    # Wrapper yt-dlp, quản lý hàng đợi và tiến trình nền
│   ├── main.py          # API FastAPI và phục vụ giao diện web
│   └── static/
│       ├── index.html   # Giao diện chính tiếng Việt
│       ├── styles.css   # Giao diện tối hiện đại, responsive
│       └── app.js       # Logic tương tác frontend
├── downloads/           # Thư mục lưu tệp tải xuống
├── requirements.txt
├── run.py
├── start.bat
└── README.md
```

## Cập nhật `yt-dlp`

YouTube thường thay đổi cấu trúc trang, nếu gặp lỗi khi phân tích liên kết bạn nên cập nhật `yt-dlp`:

```powershell
pip install -U yt-dlp
```
