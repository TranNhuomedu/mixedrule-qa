# Nghiên cứu người dùng nhỏ: quản lý SME so sánh câu trả lời LLM với kết luận có dấu vết tính toán

(Mục 4 danh sách trước khi nộp. Toàn bộ vật liệu do `make_user_study.py` sinh từ **kết quả đã chạy**; không có câu trả
lời nào được viết tay hay sinh mới.)

## Câu hỏi nghiên cứu
Với cùng một câu hỏi áp dụng quy tắc, người quản lý (không phải lập trình viên) có **kiểm tra được** câu trả lời đúng
hay sai hay không, khi câu trả lời là (A) một câu trả lời trần của hybrid RAG và (B) kết luận của module quy tắc kèm các
đại lượng đã tính, mức chênh lệch và điều kiện của quy tắc? Bài báo hiện chỉ *khẳng định* dấu vết giúp kiểm tra; nghiên
cứu này đo điều đó.

Lưu ý quan trọng: cấu hình (B) dùng để sinh dấu vết là cấu hình **triển khai được** (IR do mô hình 7B trích xuất), nên
có cả câu kết luận sai (ví dụ hệ thống đọc sai quy tắc 8: mức thay đổi -16 % nhưng kết luận "giữ nguyên chỉ tiêu"). Đó
là chủ ý: nếu người đọc bắt được lỗi này nhờ dấu vết, đó chính là giá trị của dấu vết; nếu không bắt được, bài phải nói
như vậy.

## Thiết kế
- Within-subject: mỗi người xem **12 câu hỏi**, mỗi câu có hai câu trả lời A và B; hệ thống nào là A hay B được
  **hoán đổi ngẫu nhiên theo từng câu và từng người** (file `key_P*.csv` giữ ánh xạ, không đưa cho người tham gia).
- 12 câu được chọn phân tầng theo (B đúng/sai, A đúng/sai) từ tập quy tắc độc lập thứ hai (câu tiếng Việt, quy chế do
  người ngoài nhóm viết): 4 câu cả hai sai, 4 câu chỉ B đúng, 4 câu cả hai đúng (không có câu "A đúng, B sai" trong
  dữ liệu; ghi rõ điều này trong bài). Bốn quy tắc (1, 4, 7, 8).
- Người tham gia: 5–8 quản lý/kế toán/kinh doanh của doanh nghiệp nhỏ có đọc bảng giá, **không** thuộc nhóm nghiên cứu,
  **không** phải hai người đã viết quy tắc.
- Thời lượng: 30–40 phút/người, trực tiếp hoặc qua gọi video, một điều phối viên bấm giờ.

## Vật liệu (thư mục `user_study/`)
- `participant_P1.csv` … `participant_P8.csv`: phiếu cho từng người (mở bằng Excel; cột `governing passage` là đoạn
  quy chế liên quan; **hai cột `answer A`, `answer B`** là hai câu trả lời).
- `key_P*.csv`, `items_master.csv`: khoá và đáp án. Chỉ điều phối viên giữ.
- `QUESTIONNAIRE_vi.md`: lời dẫn, hướng dẫn điền và câu hỏi sau nghiên cứu (dưới đây).
- `post_study.csv` (điều phối viên tạo, một dòng/người): `participant, trust_llm, trust_trace, prefer, comment`.
  `trust_*` thang 1–5 theo câu hỏi cuối; `prefer` ∈ {llm, trace, none} — điều phối viên điền sau khi **tiết lộ** hệ thống
  nào là kiểu nào ở cuối buổi (để người tham gia trả lời câu "bạn muốn dùng kiểu nào trong công việc").

## Quy trình cho điều phối viên
1. Đọc lời dẫn trong `QUESTIONNAIRE_vi.md`. Nhấn mạnh: không có câu trả lời "đúng" cho người tham gia; chúng tôi đo xem
   họ có *kiểm tra được* hay không. Cho phép dùng máy tính bỏ túi. Không được tra bảng giá gốc (chỉ dựa vào những gì
   trên phiếu), vì mục tiêu là đo tính tự kiểm chứng của câu trả lời.
2. Với mỗi câu, với mỗi câu trả lời A rồi B (thứ tự A–B cố định trên phiếu, nhưng A/B đã được hoán đổi ngẫu nhiên):
   - bấm giờ từ khi người tham gia bắt đầu đọc câu trả lời đến khi điền xong 3 ô của câu trả lời đó; ghi số giây vào ô
     `A: seconds` / `B: seconds`;
   - người tham gia điền `verifiable? (yes/no)`: *với những gì có trên màn hình, bạn có kiểm tra được câu trả lời này
     không?*; `correct? (yes/no/unsure)`: *theo bạn, câu trả lời này đúng hay sai so với quy chế?*; `confidence 1-5`.
3. Sau 12 câu: hỏi hai câu tin cậy (thang 1–5) cho "kiểu trả lời ngắn" và "kiểu trả lời có bảng tính", rồi tiết lộ
   kiểu nào là hệ thống nào, hỏi sở thích và ghi nhận xét tự do. Điền `post_study.csv`.
4. Không sửa phiếu sau khi người tham gia đã điền. Không loại bỏ người tham gia vì kết quả "xấu".

## Phân tích
```
python -m agrisme_open.analyze_user_study --dir user_study --out results\user_study_summary.json
```
Báo cáo: tỷ lệ "kiểm tra được", **độ chính xác phát hiện** (phán đoán đúng/sai của người tham gia khớp với đáp án; chia
theo câu trả lời thật sự đúng và thật sự sai), tin cậy trung bình, thời gian trung vị, và chênh lệch theo cặp từng
người với kiểm định dấu (n = 5–8 nên chỉ kết luận được khi chênh lệch lớn và cùng chiều ở hầu hết người). Số liệu được
đưa vào bài nguyên văn, kể cả khi dấu vết không giúp gì hoặc làm người đọc tin nhầm câu sai (đây là kết quả đáng
báo cáo nhất).

## Đưa vào bài
Một đoạn ở mục 7 (hoặc Supplementary) "A small user study": thiết kế một câu, con số chính (phát hiện đúng/sai: x % với
dấu vết so với y % không dấu vết; thời gian trung vị), nhận xét tiêu biểu; và trong Limitations: n nhỏ, một tập quy tắc,
câu hỏi trong phiếu không phải tình huống công việc thật.
