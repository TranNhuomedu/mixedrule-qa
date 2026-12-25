# Hướng dẫn cho người viết quy tắc độc lập (lần 2)

Cảm ơn bạn đã nhận viết giúp. Mục đích: tạo một bộ quy tắc về giá nông sản **do một người ngoài nhóm nghiên cứu viết**,
để kiểm tra xem hệ thống có áp dụng được các quy định do người khác soạn thảo hay không. Bạn không cần biết hệ thống
hoạt động thế nào, và không cần đạt kết quả nào.

## 1. Nguyên tắc
- **Tự viết bằng lời của bạn.** Không dùng AI để soạn quy tắc hay câu hỏi.
- **Không xem** các file trong thư mục `docs`, `docs_ext`, `docs_vi`, `docs_human`, cũng như bản thảo bài báo hay các
  câu trả lời của hệ thống. Nếu bạn đã đọc chúng, hãy báo lại để chúng tôi cân nhắc.
- **Viết trước khi có số liệu.** Không cần kiểm tra quy tắc có "đúng dữ liệu" hay không; **không cần** chọn ngưỡng để
  quy tắc nào đó chắc chắn xảy ra.
- Bạn **không** chọn mặt hàng, chợ hay tháng cụ thể. Nhóm nghiên cứu sẽ tự chọn các tổ hợp đó từ dữ liệu.
- Hạn nộp: ........................ (ngày). Sau hạn, chúng tôi sẽ không nhận thêm quy tắc.

## 2. Dữ liệu bạn cần biết (chỉ để viết quy tắc có thể tính được)
Dữ liệu là giá lương thực hằng tháng của WFP tại Việt Nam, từ 2008 đến 2024. Mỗi dòng là một quan sát: mặt hàng,
chợ (thuộc tỉnh/thành), tháng, loại giá (bán lẻ "Retail" hoặc bán buôn "Wholesale"), giá (VND/kg). Quy tắc có thể dùng:
- giá trung bình của một chợ trong N tháng gần nhất, hoặc trong một quý;
- giá trung bình toàn quốc (tất cả các chợ) trong cùng khoảng thời gian;
- cùng kỳ năm trước, hoặc quý trước đó;
- số lượng chợ thỏa một điều kiện.
Không cần biết chi tiết hơn; bạn không cần đưa mã hay công thức SQL.

## 3. Bạn cần viết gì

### 3.1. 10 đến 12 quy tắc
Viết như văn bản nội bộ của một doanh nghiệp mua lương thực hoặc một cơ quan quản lý dự trữ. Mỗi quy tắc 1–3 câu.
Bảo đảm có **đủ các loại** dưới đây (một quy tắc có thể thuộc nhiều loại):

- Ít nhất **3 quy tắc so sánh** với mức trung bình toàn quốc, dùng các khoảng thời gian khác nhau (ví dụ 3 tháng, 6 tháng, 12 tháng), với chiều "cao hơn" và "thấp hơn", và có ít nhất một ngưỡng dạng "từ ... trở lên" hoặc "dưới ...".
- Ít nhất **1 quy tắc đếm**: ví dụ "có bao nhiêu chợ ..." thỏa một điều kiện, và hành động phụ thuộc vào con số đó.
- Ít nhất **2 quy tắc thay đổi**: giá tăng hoặc giảm bao nhiêu phần trăm trong một khoảng thời gian, so với tháng trước, quý trước, hoặc cùng kỳ năm trước.
- Ít nhất **2 công thức**: một con số tính từ hai hoặc nhiều mức giá trung bình (ví dụ: giá dự toán cho kỳ sau, giá tham chiếu, chỉ số giá của một chợ).
- Ít nhất **1 ngưỡng tuyệt đối** (đơn vị VND/kg, không phải phần trăm).
- Có thể thêm **1–2 quy tắc** có điều kiện mà bạn thấy khó tính theo dữ liệu (ví dụ: ngoại lệ, mức trung vị, nhiều tháng liên tiếp). Đây là bình thường và được chúng tôi giữ lại để kiểm tra.

Bạn có thể viết bằng **tiếng Việt, tiếng Anh, hoặc trộn lẫn** (ghi rõ ở mỗi quy tắc). Thêm vào mỗi quy tắc 1–2 câu thủ tục
không định lượng (ai ký duyệt, khi nào gửi báo cáo) để giống văn bản thật.

### 3.2. Với mỗi quy tắc: 3 câu hỏi
Câu hỏi mà một quản lý sẽ hỏi để áp dụng quy tắc. Dùng `{c}` cho mặt hàng và `{m}` cho chợ khi cần. Không cần ghi
tháng: hệ thống sẽ tự thêm tháng tham chiếu. Ví dụ:
- "Theo quy định mua hàng, {m} có đang bị xếp vào nhóm giá cao cho {c} không?"
- "Có bao nhiêu chợ đang thuộc nhóm cần ưu tiên thu mua đối với {c}?"

Viết ít nhất 1 câu hỏi có/không và 1 câu hỏi yêu cầu một con số, cho mỗi quy tắc khi có thể.

### 3.3. Với mỗi quy tắc: bản đặc tả bằng lời
Dùng mẫu trong file `MAU_DAC_TA_2.md`. Đặc tả phải nêu rõ:
- đại lượng (giá trung bình, giá tại tháng, phần trăm thay đổi, số lượng chợ, công thức);
- khoảng thời gian và điểm neo (tính đến tháng hiện tại, quý trước, cùng kỳ năm trước);
- so với cái gì (toàn quốc, khoảng thời gian trước, không so sánh);
- phép so sánh (lớn hơn, từ ... trở lên, dưới ..., ít nhất ...) và ngưỡng, kèm đơn vị;
- nếu là công thức: công thức bằng lời, nêu rõ từng thành phần.

## 4. Nộp lại
Hai file:
1. `human_policy_2.md`: các quy tắc, mỗi quy tắc một gạch đầu dòng `- ...`, có tiêu đề mục tùy ý.
2. `human_rules_spec_2.md`: đặc tả và câu hỏi của từng quy tắc, theo mẫu `MAU_DAC_TA_2.md`.

Nếu bạn sửa một quy tắc sau khi đã nộp, hãy ghi rõ "đã sửa" và giải thích vì sao. Chúng tôi sẽ báo cáo số lần sửa
trong bài. Sau khi chạy hệ thống, chúng tôi sẽ gửi 20 câu trả lời để bạn xác nhận bằng tay có đúng ý của bạn hay không.
Bạn không cần xem mã nguồn cho bước này.

## 5. Cảm ơn
Kết quả sẽ được nêu tên người viết ở mức bạn đồng ý, hoặc ẩn danh theo yêu cầu.
