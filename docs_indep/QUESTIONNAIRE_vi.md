# Phiếu khảo sát: kiểm tra câu trả lời về giá theo quy chế nội bộ

## Lời dẫn (điều phối viên đọc)
Cảm ơn anh/chị đã tham gia. Chúng tôi đang đánh giá hai cách một phần mềm trả lời câu hỏi về giá gạo theo quy chế
nội bộ của một doanh nghiệp. Anh/chị sẽ xem 12 câu hỏi. Mỗi câu có: đoạn quy chế liên quan, câu hỏi, và **hai câu trả
lời A và B** do hai phần mềm khác nhau đưa ra. Với mỗi câu trả lời, xin anh/chị cho biết:

1. **Kiểm tra được không?** Với những gì có trên màn hình (không tra thêm bảng giá), anh/chị có đủ thông tin để tự kiểm
   tra câu trả lời này đúng hay sai không? — ghi `yes` hoặc `no`.
2. **Đúng hay sai?** Theo anh/chị, câu trả lời này đúng hay sai so với đoạn quy chế? — ghi `yes` (đúng), `no` (sai) hoặc
   `unsure` (không biết).
3. **Mức tin chắc** vào phán đoán ở (2): từ 1 (đoán mò) đến 5 (chắc chắn).

Không có "đáp án" cho anh/chị; chúng tôi đo xem câu trả lời của phần mềm có **tự kiểm chứng được** hay không. Anh/chị có
thể dùng máy tính bỏ túi. Điều phối viên sẽ bấm giờ từng câu trả lời; xin cứ làm với tốc độ bình thường như khi đọc
một báo cáo ở cơ quan. Hãy chú ý khoảng thời gian, mốc tháng, chiều so sánh (tăng/giảm, trên/dưới) và ngưỡng trong
đoạn quy chế.

Thông tin thu thập không gắn với tên; kết quả tổng hợp sẽ được báo cáo trong một bài báo khoa học.

## Sau 12 câu (điều phối viên hỏi, ghi vào `post_study.csv`)
1. Trong hai kiểu trả lời anh/chị đã thấy — kiểu **trả lời ngắn** (chỉ có/không hoặc một con số) và kiểu **có phần
   "cách tính"** (các con số đã tính, mức chênh lệch, điều kiện của quy tắc) — anh/chị tin cậy mỗi kiểu ở mức nào, từ 1
   đến 5? (`trust_llm` cho kiểu ngắn, `trust_trace` cho kiểu có cách tính.)
2. *(Điều phối viên tiết lộ: kiểu ngắn là câu trả lời của mô hình ngôn ngữ; kiểu có cách tính là của chương trình tính
   theo quy tắc, trong đó con số do chương trình tính còn việc đọc quy tắc do mô hình thực hiện và có thể sai.)*
   Nếu dùng trong công việc, anh/chị muốn nhận kiểu nào? (`prefer`: llm / trace / none)
3. Có câu nào anh/chị thấy phần "cách tính" **không giúp** hoặc **gây hiểu nhầm** không? Vì sao? (ghi nguyên văn vào
   `comment`)
4. Phần "cách tính" còn thiếu thông tin gì để anh/chị kiểm tra nhanh hơn? (ví dụ: tên tháng cụ thể của cửa sổ, đơn vị
   tiền, giá từng tháng) (ghi vào `comment`)
