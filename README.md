# Auto Dubber Pro: Tool Lồng Tiếng Video Tự Động (English -> Vietnamese)

Dự án này là một phần mềm Desktop mạnh mẽ giúp bạn tự động lồng tiếng (dubbing) các video từ tiếng Anh sang tiếng Việt. Ứng dụng được thiết kế với giao diện đồ hoạ hiện đại (PySide6/Qt), tích hợp khả năng chạy đa luồng cực kỳ ổn định để xử lý tốt cả những video dài (1-2 tiếng) nhờ khả năng quản lý rate limit, tăng tốc phần cứng (GPU) và đồng bộ âm thanh độ chính xác cao.

## 🌟 Tính Năng Nổi Bật

- **Giao Diện Trực Quan (GUI)**: Trải nghiệm sử dụng mượt mà với Dark Mode, chọn file bằng hộp thoại, thanh tiến trình (Progress Bar) và cửa sổ theo dõi log theo thời gian thực.
- **Tăng tốc GPU (Apple Silicon)**: Tự động nhận diện và sử dụng Metal Performance Shaders (MPS) trên máy Mac (chip M1/M2/M3) để tăng tốc độ nhận dạng giọng nói bằng AI lên nhiều lần so với CPU.
- **Nhận diện giọng nói (STT)**: Trích xuất và nhận diện lời thoại tiếng Anh bằng mô hình [OpenAI Whisper](https://github.com/openai/whisper). Cho phép chọn linh hoạt các model (`tiny`, `base`, `small`, `medium`) trực tiếp trên giao diện.
- **Dịch thuật tối ưu**: Dịch lời thoại sang tiếng Việt qua `deep-translator` (Google Translate). Tự động gộp câu (batching) và exponential backoff để chống lỗi chặn API (Too Many Requests).
- **Chuyển văn bản thành giọng nói (TTS)**: Tạo giọng đọc tiếng Việt vô cùng tự nhiên với `edge-tts`. Hỗ trợ chuyển đổi giọng Nam (`NamMinhNeural`) và Nữ (`HoaiMyNeural`) trực tiếp trên giao diện.
- **Đồng bộ hóa âm thanh chuẩn xác**: Sử dụng bộ lọc `atempo` của [FFmpeg](https://ffmpeg.org/), âm thanh tiếng Việt được co giãn thời lượng để khớp hoàn toàn 100% với khung thời gian của câu nói gốc mà không bị méo tiếng.
- **Luồng xử lý an toàn (Thread-Safe)**: Lõi xử lý video nặng được tách hoàn toàn khỏi giao diện người dùng (thông qua `QThread`), giúp ứng dụng không bao giờ bị đơ (freeze) khi render video.

## 💻 Yêu cầu hệ thống

- Python 3.8 trở lên.
- **FFmpeg**: Yêu cầu bắt buộc phải cài đặt FFmpeg trên hệ điều hành của bạn.

## ⚙️ Cài đặt

1. **Cài đặt FFmpeg**:
   - **macOS**: `brew install ffmpeg`
   - **Ubuntu/Debian**: `sudo apt install ffmpeg`
   - **Windows**: Tải file executable từ trang chủ FFmpeg, hoặc dùng `winget install ffmpeg` / `choco install ffmpeg`.

2. **Cài đặt các thư viện Python**:
   Khuyến khích tạo một môi trường ảo (virtual environment) trước khi cài đặt:
   ```bash
   pip install -r requirements.txt
   ```

## 🚀 Cách sử dụng

Mở terminal/command prompt và chạy lệnh sau để khởi chạy giao diện ứng dụng:

```bash
python dubber.py
```

### Hướng dẫn thao tác trên giao diện:
1. Click **Select Input Video** để chọn video tiếng Anh cần lồng tiếng (hỗ trợ .mp4, .mkv, .mov).
2. Click **Select Output Folder** để chọn thư mục lưu file sau khi hoàn thành.
3. Trong phần **Settings**, bạn có thể:
   - **Whisper Model**: Chọn `tiny` hoặc `base` cho tốc độ siêu nhanh; chọn `small` hoặc `medium` để độ dịch AI chuẩn xác nhất (yêu cầu máy mạnh/có GPU).
   - **TTS Voice**: Chọn giọng đọc Nam hoặc Nữ.
4. Click **Start Dubbing** và chờ đợi. Thanh tiến trình và cửa sổ log sẽ cập nhật liên tục tiến độ làm việc cho bạn.

## 📦 Đóng gói thành phần mềm độc lập (Standalone App)

Nếu bạn muốn tạo ra một ứng dụng `.app` (trên macOS) có thể nhấp đúp để mở mà không cần chạy qua Terminal, bạn có thể sử dụng file build có sẵn:

```bash
chmod +x build_app.sh
./build_app.sh
```

Quá trình này sẽ sử dụng `PyInstaller` để gom toàn bộ thư viện Python, Qt, Whisper và FFmpeg vào một file duy nhất. File kết quả sẽ nằm trong thư mục `dist/AutoDubber.app`.

## 📝 Lưu ý

- **API Dịch thuật**: Nếu bạn dub video quá dài và liên tục nhiều lần, Google Translate miễn phí có thể sẽ tạm thời chặn IP của bạn. Kỹ thuật chia batch đã hạn chế đáng kể việc này, nhưng nếu xảy ra lỗi, hệ thống sẽ báo đỏ và in thẳng lỗi ra màn hình Log cho bạn.
- Trong quá trình chạy, một thư mục `temp_audio` sẽ được tạo để chứa các file mp3 tạm thời. Hệ thống sẽ tự dọn dẹp sạch sẽ toàn bộ rác sau khi ghép video xong.
