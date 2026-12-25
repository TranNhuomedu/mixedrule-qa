# Hướng dẫn cho người viết quy tắc độc lập (tập kiểm thử "human-written")

Mục đích: tạo một tập quy tắc và câu hỏi **không do nhóm tác giả viết**, để kiểm tra xem hệ thống có đọc được
chính sách do người khác soạn thảo hay không. Người viết KHÔNG cần biết hệ thống hoạt động thế nào và KHÔNG nên
nhìn các file trong thư mục `docs/` hay `docs_ext/`.

## Bạn cần viết gì
1. **Từ 8 đến 12 quy tắc định lượng** về giá nông sản, theo cách bạn sẽ viết trong một văn bản nội bộ của doanh
   nghiệp (mỗi quy tắc một câu, hoặc một đoạn ngắn 2 câu). Mỗi quy tắc phải thuộc một trong bốn kiểu, nhưng bạn
   tự chọn từ ngữ, con số, cửa sổ thời gian và cách diễn đạt:
   - **So sánh**: một thị trường (hoặc mặt hàng) so với mức trung bình toàn quốc trong một khoảng thời gian, với
     một ngưỡng phần trăm (hoặc một số tiền VND/kg) và một chiều (cao hơn / thấp hơn).
   - **Đếm**: "có bao nhiêu thị trường ..." thỏa một quy tắc so sánh.
   - **Thay đổi**: giá tăng/giảm bao nhiêu phần trăm trong N tháng thì kích hoạt một hành động.
   - **Công thức**: một con số tính từ 2–3 mức giá trung bình ở các khoảng thời gian khác nhau (ví dụ: giá dự toán,
     giá tham chiếu, chỉ số).
   Có thể viết bằng **tiếng Anh hoặc tiếng Việt** (ghi rõ). Mỗi quy tắc có thể kèm 1–2 câu "nhiễu" không định
   lượng (điều kiện thủ tục, người ký duyệt, v.v.) để giống văn bản thật.
2. Với mỗi quy tắc, **3 câu hỏi** mà một quản lý sẽ hỏi để áp dụng quy tắc đó, dùng các chỗ trống `{c}` cho mặt hàng,
   `{m}` cho thị trường (nếu quy tắc có thị trường) — ví dụ: "Theo quy định mua hàng, {m} có đang bị coi là thị trường
   giá cao cho {c} không?". Không cần viết tháng tham chiếu; hệ thống sẽ tự thêm ("tính đến tháng 3/2019").
3. Một **bản đặc tả bằng lời** ngắn cho mỗi quy tắc (để nhóm tác giả mã hóa quy tắc tham chiếu và để kiểm tra chéo):
   đại lượng là gì (giá trung bình, mức giá tại thời điểm, phần trăm thay đổi), khoảng thời gian (bao nhiêu tháng,
   tính đến tháng tham chiếu hay cùng kỳ năm trước), so với cái gì (trung bình toàn quốc / khoảng trước đó / không),
   phép so sánh (lớn hơn / từ ... trở lên / nhỏ hơn), ngưỡng và chiều; với công thức: công thức bằng lời.

## Điền vào đâu
- Văn bản quy tắc: file `human_policy.md` (chỉ file này được đưa vào kho tài liệu của hệ thống) (mỗi quy tắc là một gạch đầu dòng "- ...", có thể nhiều mục).
- Câu hỏi và đặc tả: file `human_rules_spec.md` theo mẫu dưới đây.

```
## R1  (kiểu: so sánh)   ngôn ngữ: vi
Câu trong văn bản: <chép lại câu quy tắc>
Đặc tả: giá trung bình của thị trường trong 6 tháng gần nhất; so với trung bình toàn quốc cùng kỳ; "giá cao" khi cao hơn từ 7% trở lên.
Câu hỏi:
1. ...
2. ...
3. ...
```

## Sau đó
Nhóm tác giả sẽ mã hóa đặc tả thành quy tắc tham chiếu (`rules.json`), sinh câu hỏi có đáp án thực thi trên dữ liệu
WFP, chạy hệ thống, và gửi lại cho bạn **20 câu trả lời ngẫu nhiên kèm số liệu** để bạn xác nhận bằng tay rằng
cách áp dụng quy tắc đúng với ý bạn (không cần xem mã nguồn). Kết quả xác nhận được báo cáo trong bài.
