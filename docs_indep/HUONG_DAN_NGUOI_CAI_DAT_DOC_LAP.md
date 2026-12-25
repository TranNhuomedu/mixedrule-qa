# Hướng dẫn tổ chức việc cài đặt độc lập ngữ nghĩa quy tắc (mục 5 danh sách trước khi nộp)

## Mục đích
Reviewer có thể phê: "ground truth của benchmark và oracle pandas đều do cùng nhóm viết từ cùng Definition 3, nên việc
chúng khớp nhau 960/960 không chứng minh cách đọc chính sách là đúng". Cách khép lại lời phê: nhờ **một người ngoài
nhóm** (không đọc bài báo, không xem mã) tự đọc các câu quy định, tự quyết định cách tính và viết chương trình của riêng
họ; sau đó so sánh kết quả của họ với benchmark. Khớp → cách đọc chính sách không phải riêng của nhóm. Lệch → ghi nhận
nguyên văn trong bài như một điểm mơ hồ của văn bản (đây cũng là kết quả có giá trị).

## Chọn người
Một người biết lập trình cơ bản (Python/R/Excel), không tham gia dự án, không phải hai người đã viết bộ quy tắc độc lập
(để tránh họ "biết trước" ý của mình). Sinh viên năm cuối ngành CNTT hoặc kế toán có dùng Excel là phù hợp.
Thời gian ước tính 3–6 giờ.

## Các bước

1. **Xuất gói mù** (không chứa đáp án, không chứa Rule IR) cho từng tập cần kiểm tra. Tối thiểu là tập test Viet Nam;
   nên làm cả Kenya và tập độc lập 1 (các quy tắc do người khác viết):
   ```
   run_paper2_indep_export.bat
   ```
   tạo các thư mục `indep\vnm_test`, `indep\ken_test`, `indep\human1`, mỗi thư mục gồm `items.jsonl`, `prices.csv`,
   `policy\*.md`, `README.md` (bản mô tả nhiệm vụ bằng tiếng Anh). Gửi **nguyên thư mục** cho người cài đặt; không gửi
   thêm gì khác (không gửi bài báo, không gửi mã, không giải thích cách hệ thống tính).

2. **Khi nhận lại** `outputs.jsonl` + `SEMANTICS.md` + mã của họ: chép `outputs.jsonl` vào đúng thư mục `indep\<tập>\`
   rồi chạy
   ```
   run_paper2_indep_compare.bat
   ```
   Kết quả trong `results\indep_<tập>\summary.json`: số câu khớp kết luận, số câu khớp đại lượng, theo họ quy tắc, và
   danh sách bất đồng **gộp theo đoạn quy tắc** (một cách đọc khác nhau chỉ đếm một lần, không đếm theo số câu).

3. **Phân xử bất đồng.** Với mỗi đoạn có bất đồng, đọc `SEMANTICS.md` của họ và câu quy định; xếp vào một trong ba loại:
   (a) lỗi lập trình của họ (ví dụ lọc nhầm cột) → họ sửa và chạy lại, ghi nhận là đã sửa;
   (b) lỗi của benchmark → **phải sửa benchmark và ghi vào bảng "Changes made after seeing data"**;
   (c) hai cách đọc đều hợp lý → giữ nguyên, báo cáo trong mục oracle và mục hạn chế.
   Không được thuyết phục người cài đặt đổi cách đọc để khớp với mình.

4. **Đưa vào bài** (mục 7.1 oracle, hoặc Supplementary): một đoạn kiểu
   "A third implementation, written by X from the policy text alone without access to Definition 3 or to the code,
   agrees with the reference outcome on a/240 (Viet Nam test) and b/240 (Kenya test) items; the c disagreements
   concern d passages: ... [liệt kê cách đọc khác]". Mọi con số lấy từ `summary.json`, kể cả khi bất lợi.

## Những điều KHÔNG làm
- Không gửi Definition 3 hay bất kỳ phần nào của bài báo cho người cài đặt trước khi họ nộp kết quả.
- Không "gợi ý" cửa sổ thời gian, điểm neo, cách tính trung bình toàn quốc.
- Không chỉ báo cáo tập có kết quả tốt; đã xuất tập nào thì báo cáo tập đó.
