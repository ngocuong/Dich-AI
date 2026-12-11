# VideoLingo × Chatlocal

Mở **VideoLingo** trong Applications hoặc bấm đúp **Mo VideoLingo.command**. Cả hai mở cùng một giao diện và tự khởi động các dịch vụ cần thiết. Giữ ổ **Untitled** kết nối trong lúc chạy.

1. Dán link video, mỗi link một dòng, hoặc dán link playlist YouTube/Bilibili. Link video Facebook và Reels dùng cùng ô nhập link.
2. Chọn giọng đọc. Mặc định là **Adam**, giọng nam miền Nam.
3. Bấm **Bắt đầu / Tiếp tục từ link**. Khi chạy lại cùng link, app dùng các câu đã lưu và bỏ qua video đã có MP4.
4. Ở phần 2, chọn video để xem tiến độ, thư mục kết quả hoặc tải MP4.

Kết quả của từng video nằm trong **Ket-qua**, gồm MP4 lồng tiếng, bản Trung `.goc.srt`, bản Việt `.vi.srt`, bản song ngữ `.song-ngu.srt` và `nguon.txt`. Bản dịch đầu dùng ChatGPT qua Chatlocal. Chỉ khi phiên chính và các Access Token ChatGPT dự phòng đều không dùng được, app mới dùng Gemini API 3.8 Flash. Bước kiểm tra lại từng nhóm 40 câu dùng thứ tự Claude → Gemini Argon cài trên máy → ChatGPT. Bước dịch cần mạng.

Khi chạy playlist, app tạo một thư mục riêng trong **Ket-qua**, đánh số các video theo thứ tự và đặt tên tiếng Việt cho thư mục, MP4 và phụ đề. Video đã xuất được đưa vào đúng playlist và dùng lại bản dịch đã lưu.

## Tự dịch lá số Tử Vi và Bát Tự trong video

Dán link video, playlist hoặc chọn folder video như bình thường. Trong khung **Lá số tiếng Việt trong video**, chọn **ChatGPT đọc và dịch ảnh lá số** hoặc **Gemini đọc và dịch ảnh lá số**, chọn kiểu chèn rồi bấm **Bắt đầu**. Bạn cũng có thể chọn dịch vụ trước khi bấm **Làm tiếp** cho video đang dở. Chọn **Góc nhỏ trên bên trái** khi bảng gốc nằm bên phải. Phụ đề và giọng lồng tiếng vẫn chạy.

Bấm **Quét và dựng lá số** nếu chỉ cần làm sẵn ảnh và mốc cho cả playlist. Khi bấm **Bắt đầu**, VideoLingo chuẩn bị lá số cho video đầu rồi tiếp tục quét các video sau trong lúc video đầu được dịch. Ảnh và mốc đã xác minh được lưu trong **La-so-tieng-Viet** của playlist và được dùng lại khi xuất. Hướng dẫn đọc ảnh dùng chung nằm trong [HUONG-DAN-DOC-LA-SO.md](work/chatlocal-videolingo-demo/HUONG-DAN-DOC-LA-SO.md).

Với playlist Bát Tự có bảng cố định, VideoLingo dò chữ tại máy và gom các khung có cùng bộ trụ. Nếu chữ gốc của bộ trụ vẫn nhận ra được sau khi thêm nét khoanh, mũi tên hoặc ghi chú, app dùng lại lá số đó. Dịch vụ được chọn chỉ đọc khung đại diện và khung đối chiếu của mỗi nhóm cần xác minh. Chỗ chưa xác minh được bảng hoặc nội dung lá số thì giữ hình gốc. Với playlist Tử Vi, VideoLingo tiếp tục gom theo lưới 12 cung và mũi tên trên lá số. Khi lấy ảnh và mốc từ **La-so-tieng-Viet**, app đối chiếu nguồn để chỉ dùng lại dữ liệu của đúng video đang xử lý.

Với Tử Vi 12 cung, dịch vụ đã chọn nhận khung lá số và ảnh đối chiếu để đọc nhãn ngoài đường viền và đường phi hóa. VideoLingo dựng chữ dọc, giữ màu niên hóa và tự hóa, đồng thời lưu ảnh riêng cho từng trạng thái mũi tên đã dò được. Ảnh nguồn, mốc và nội dung dịch lưu trong thư mục **la-so-goc**. Với Bát Tự viết tay trên bảng, VideoLingo lấy các khung để đối chiếu Thiên Can, Địa Chi và dựng khung tiếng Việt. Chỗ không đọc rõ giữ ở trạng thái **Chưa xác minh**.

Mở **Trích ảnh hoặc chèn ảnh có sẵn** nếu muốn kiểm tra mẫu riêng hoặc dùng ảnh đã chuẩn bị.

Mẫu dựng dùng lại cho các video sau. Mỗi sao xếp theo cột từ trên xuống, các cột đọc từ phải sang trái. Giữ vị trí 12 cung, số liệu và chiều mũi tên. Niên hóa dùng nhãn đỏ ngay dưới sao, tự hóa dùng nhãn xanh sát phía cung. Tra chữ bị che qua ảnh đối chiếu trước khi ghi **Chưa xác minh**.
