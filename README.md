# VideoLingo × Chatlocal (bản Việt hóa, lồng tiếng, dịch lá số)

Bản tùy biến của [VideoLingo](https://github.com/Huanshere/VideoLingo) (Apache-2.0, giữ nguyên `VideoLingo/LICENSE`) để dịch và lồng tiếng video tiếng Trung sang tiếng Việt, kèm giao diện hàng đợi `work/chatlocal-videolingo-demo` (dịch bằng ChatGPT qua Chatlocal, nhận dạng giọng nói Qwen3-ASR, dịch ảnh lá số Tử Vi/Bát Tự bằng Gemini → ChatGPT → Claude, đăng YouTube).

## Có gì trong repo
- `VideoLingo/`: mã VideoLingo đã sửa (không gồm `.venv`, kết quả, model).
- `work/chatlocal-videolingo-demo/`: giao diện và hàng đợi (`demo.py`, `index.html`, `bat_tu_overlay.py`...).
- `videolingo.py`: mở/tắt mọi thứ trên macOS, Windows, Linux. Bấm đúp `Mo VideoLingo.command` (Mac) hoặc `Mo VideoLingo.bat` (Windows); tắt bằng `Tat VideoLingo.*`. Lần đầu tự tạo môi trường Python và cài thư viện (cần Python 3.10+ và Internet).
- Cần Python **3.10, 3.11 hoặc 3.12** (bản mới hơn như 3.13 đến 3.15 chưa cài được torch; app tự tìm đúng bản, hoặc đề nghị cài 3.12 bằng winget). Nếu máy báo "Python was not found" (chỉ có lối tắt Microsoft Store), `Mo VideoLingo.bat` sẽ hỏi tự cài Python 3.12 bằng winget; hoặc cài tay từ python.org và nhớ tick "Add python.exe to PATH".

## Không có trong repo (phải tự chuẩn bị)
- Cookie đăng nhập: `youtube-cookies.txt`, `bilibili-cookies.txt` (đặt ở thư mục gốc, đã bị `.gitignore` chặn).
- `VieNeu-TTS` (clone từ https://github.com/pnnbao97/VieNeu-TTS), `runtime/` (ollama, uv), `models/`, `.venv`.
- Chatlocal và các phiên/khóa ChatGPT, Gemini của riêng bạn.

## Máy chủ sửa dịch và key
Các luật thuật ngữ, sửa lỗi nghe nhầm, năm, giới tính, bảng từ khóa nhận dạng và hướng dẫn đọc lá số **không nằm trong repo này**. Chúng chạy trên máy chủ riêng của chủ dự án (repo private `VideoLingo-Fix-Server`). Máy khách (`VideoLingo/core/fixes.py`) chỉ gửi câu cần sửa kèm key và nhận câu đã sửa, không bao giờ nhận file luật.

Cần có key do chủ dự án cấp:
```bash
echo "VL-xxxxxxxx" > license.key                      # key được cấp
```
Địa chỉ máy chủ đã có sẵn trong `license-server.txt` (`https://dich-ai-fix.fly.dev`). Muốn dùng máy chủ khác thì sửa file này hoặc đặt biến môi trường `VIDEOLINGO_LICENSE_URL`.
Web chỉ mở sau khi nhập key đúng. Key hết hạn hoặc bị thu hồi thì web quay về màn nhập key. Các luật dịch chuyên biệt chỉ có khi key còn hiệu lực; không có thì bước dịch chạy bằng prompt chung.

## Lần đầu mở
1. Mở **Mo VideoLingo.command** (Mac) hoặc **Mo VideoLingo.bat** (Windows), vào http://127.0.0.1:8786/. Trang đầu tiên bắt nhập **key**; chưa có key hợp lệ thì không vào được giao diện.
2. Sau khi vào, bạn **tự nhập** các thứ sau (repo không chứa gì của chủ dự án):
   - accessToken ChatGPT (mục Phiên ChatGPT dự phòng) và Gemini API key. Chưa có cả hai thì nút Bắt đầu báo lỗi, không chạy.
   - Đăng nhập YouTube bằng OAuth client của chính bạn (tùy chọn, chỉ cần khi muốn đăng lên YouTube).
   - File cookie Bilibili/YouTube của bạn nếu cần tải video cần đăng nhập.

Những dữ liệu cá nhân (phiên ChatGPT, Gemini key, đăng nhập YouTube, cookie) nằm ngoài repo: `~/.config/ai-video/`, `work/chatlocal-videolingo-demo/demo-data/`, `*cookies*.txt`. Chúng đã bị `.gitignore` chặn.

## Windows và macOS
- Giao diện, hàng đợi, khóa file, tìm công cụ `agy`/`codex`/`claude`, hộp chọn folder đều đã tách theo hệ điều hành (`work/chatlocal-videolingo-demo/portable.py`).
- Nhận dạng giọng nói: Mac Apple Silicon dùng MLX, Windows/Linux dùng `qwen-asr` (cần GPU NVIDIA mới nhanh).
- Đọc chữ trên ảnh lá số bằng OCR của macOS chỉ có trên Mac; Windows để Codex/Gemini đọc thẳng ảnh.
- Chatlocal và `VieNeu-TTS` là phần riêng, tự cài theo hướng dẫn của từng dự án.
- Bản Windows chưa được thử trên máy Windows thật.

## Tải model lần đầu
Lần mở đầu tiên `videolingo.py` tự gọi `setup_models.py`: tải Qwen3-ASR (nhận dạng giọng nói), giọng đọc VieNeu-TTS (tải zip từ GitHub) và Ollama cùng model tóm tắt `qwen3.5:4b`. Tổng vài chục GB nên có thể mất lâu; mỗi bước chỉ làm một lần (đánh dấu trong `models/.ready`), bước lỗi sẽ được thử lại ở lần mở sau. Chạy riêng một bước: `python setup_models.py asr` (hoặc `tts`, `ollama`).

## Đăng nhập Claude, ChatGPT, Gemini (bước rà lại 80 câu)
Bước rà lại gọi các công cụ dòng lệnh đã đăng nhập sẵn trên máy bạn; app không tự đăng nhập hộ và không kiểm tra gói trả phí. Chỉ tick ô "Tôi có gói ... trả phí" cho dịch vụ bạn thật sự có.
- **Claude** (gói Pro/Max): cài Claude Code, chạy `claude auth login`, kiểm tra `claude auth status` (`loggedIn: true` và `subscriptionType` là gói trả phí).
- **ChatGPT** (gói Plus/Pro): Mac cài ứng dụng ChatGPT và đăng nhập (app tự tìm `codex` trong ứng dụng); Windows/Linux cài Codex CLI rồi chạy `codex login`. Kiểm tra `codex login status`.
- **Gemini** (gói trả phí): cài ứng dụng Gemini và đăng nhập, nếu cần chạy `agy login`. Trên Mac `agy` nằm ở `/Applications/Gemini.app/Contents/Helpers/agy`, không nằm trong PATH nên gõ `agy` trần sẽ báo not found, vẫn bình thường. Xem model: `agy models`.
