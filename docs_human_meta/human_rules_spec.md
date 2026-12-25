# Đặc tả và câu hỏi cho từng quy tắc

Dùng {c} cho mặt hàng, {m} cho chợ. Tổng cộng 11 quy tắc: kiểu A (R1, R2, R3), kiểu B (R4, R5), kiểu C (R6, R7, R8), kiểu D (R9, R10, R11).

## R1

**Kiểu (A/B/C/D):** A

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Chợ nào có giá bán buôn bình quân của một mặt hàng trong 3 tháng gần nhất cao hơn giá bình quân cả nước cùng kỳ từ 15% trở lên thì được xếp vào nhóm "chợ giá cao" đối với mặt hàng đó. Phòng Thu mua cập nhật danh sách chợ giá cao vào ngày 5 hằng tháng và gửi cho các bộ phận liên quan.

**Đặc tả:**

- Đại lượng: giá bán buôn bình quân (trung bình cộng giá hằng tháng) của mặt hàng tại chợ.
- Khoảng thời gian: 3 tháng gần nhất, tính đến và bao gồm tháng được hỏi (tháng hỏi và 2 tháng liền trước).
- So với: giá bình quân cả nước của cùng mặt hàng trong đúng 3 tháng đó.
- Phép so sánh và ngưỡng: (bình quân chợ − bình quân cả nước) / bình quân cả nước ≥ 15% → chợ giá cao. Chiều: cao hơn. Bằng đúng 15% vẫn tính là chợ giá cao.

**Câu hỏi:**

1. Theo quy định của công ty, hiện {m} có thuộc nhóm "chợ giá cao" đối với {c} không?
2. Giá {c} bình quân 3 tháng gần nhất tại {m} cao hơn hay thấp hơn bình quân cả nước bao nhiêu phần trăm, và có chạm ngưỡng 15% để bị xếp loại chợ giá cao không?
3. Tháng này Phòng Thu mua có phải đưa {m} vào danh sách chợ giá cao đối với {c} không?

## R2

**Kiểu (A/B/C/D):** A

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Một chợ được đưa vào danh sách "chợ ưu tiên thu mua" đối với một mặt hàng khi giá bình quân của mặt hàng đó tại chợ trong quý dương lịch gần nhất đã kết thúc thấp hơn giá bình quân cả nước cùng quý trên 10%. Danh sách này do Trưởng phòng Thu mua ký ban hành vào tháng đầu mỗi quý.

**Đặc tả:**

- Đại lượng: giá bình quân của mặt hàng tại chợ (trung bình cộng 3 tháng trong quý).
- Khoảng thời gian: quý dương lịch gần nhất đã kết thúc trước tháng được hỏi (ví dụ hỏi vào tháng 5 thì lấy quý 1: tháng 1–3; hỏi vào tháng 3 thì lấy quý 4 năm trước). Không lấy 3 tháng liền kề trượt.
- So với: giá bình quân cả nước của cùng mặt hàng trong cùng quý đó.
- Phép so sánh và ngưỡng: (bình quân cả nước − bình quân chợ) / bình quân cả nước > 10% → chợ ưu tiên thu mua. Chiều: thấp hơn. Bằng đúng 10% thì không đạt.

**Câu hỏi:**

1. Hiện {m} có nằm trong danh sách chợ ưu tiên thu mua đối với {c} theo quy định của ta không?
2. Trong quý vừa kết thúc, giá {c} tại {m} thấp hơn bình quân cả nước bao nhiêu phần trăm, và như vậy có đủ điều kiện để Trưởng phòng Thu mua đưa vào danh sách chợ ưu tiên không?
3. Nếu công ty muốn tăng mua {c}, {m} có được coi là chợ ưu tiên thu mua trong quý này không?

## R3

**Kiểu (A/B/C/D):** A

**Ngôn ngữ (vi/en):** en

**Câu quy tắc (chép lại từ human_policy.md):** A market is placed on the "watch list" for a commodity when its average wholesale price over the last 6 months is more than 2,000 VND/kg above the national average price for the same 6 months. The Finance Manager reviews the watch list every quarter; markets can only be removed from the list with the Finance Manager's written approval.

**Đặc tả:**

- Đại lượng: giá bán buôn bình quân (trung bình cộng theo tháng) của mặt hàng tại chợ, tính bằng đồng/kg.
- Khoảng thời gian: 6 tháng gần nhất, tính đến và bao gồm tháng được hỏi.
- So với: giá bình quân cả nước của cùng mặt hàng trong cùng 6 tháng.
- Phép so sánh và ngưỡng: bình quân chợ − bình quân cả nước > 2.000 đồng/kg (chênh lệch tuyệt đối, không phải phần trăm) → vào watch list. Chiều: cao hơn. Đúng 2.000 đồng/kg thì không vào danh sách.

**Câu hỏi:**

1. Is {m} currently on the watch list for {c} under our pricing policy?
2. By how many VND/kg is the 6-month average price of {c} at {m} above or below the national average, and does that put the market on the watch list?
3. Does the Finance Manager need to include {m} in this quarter's watch-list review for {c}?

## R4

**Kiểu (A/B/C/D):** B

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Nếu trong một tháng có từ 3 chợ trở lên bị xếp vào nhóm "chợ giá cao" (theo Quy tắc 1) đối với cùng một mặt hàng thì Phòng Thu mua phải lập báo cáo tình hình giá mặt hàng đó trình Ban Giám đốc trong vòng 5 ngày làm việc.

**Đặc tả:**

- Đại lượng: số lượng chợ thỏa điều kiện "chợ giá cao" của Quy tắc 1 (bình quân 3 tháng gần nhất tại chợ cao hơn bình quân cả nước cùng kỳ từ 15% trở lên).
- Khoảng thời gian: xét tại tháng được hỏi (cửa sổ 3 tháng gần nhất tính đến tháng hỏi, như Quy tắc 1).
- So với: từng chợ so với bình quân cả nước cùng kỳ; sau đó đếm số chợ đạt.
- Phép so sánh và ngưỡng: số chợ giá cao ≥ 3 → phải báo cáo Ban Giám đốc. Đúng 3 chợ vẫn phải báo cáo.

**Câu hỏi:**

1. Tháng này có bao nhiêu chợ bị xếp loại chợ giá cao đối với {c}, và Phòng Thu mua có phải báo cáo Ban Giám đốc không?
2. Số chợ giá cao đối với {c} hiện nay đã đến mức phải lập báo cáo theo quy định chưa?
3. Những chợ nào đang là chợ giá cao đối với {c}, và tổng số đó có từ 3 chợ trở lên không?

## R5

**Kiểu (A/B/C/D):** B

**Ngôn ngữ (vi/en):** en

**Câu quy tắc (chép lại từ human_policy.md):** Each month, the Purchasing Department counts the markets where a commodity's wholesale price in the latest month is at least 20% below the national average price for that same month. If fewer than 2 such markets exist, the commodity is marked "no low-cost source" for that month and the procurement plan for it must be re-approved by the Purchasing Manager.

**Đặc tả:**

- Đại lượng: số chợ có giá tại thời điểm (giá của riêng tháng được hỏi, không lấy bình quân nhiều tháng) thấp hơn bình quân cả nước.
- Khoảng thời gian: chỉ tháng được hỏi.
- So với: giá bình quân cả nước của mặt hàng trong cùng tháng đó.
- Phép so sánh và ngưỡng: một chợ được đếm khi (bình quân cả nước − giá chợ) / bình quân cả nước ≥ 20%. Nếu số chợ được đếm < 2 (tức 0 hoặc 1 chợ) → mặt hàng bị đánh dấu "no low-cost source".

**Câu hỏi:**

1. How many markets currently have {c} priced at least 20% below the national average, and is {c} marked "no low-cost source" this month?
2. Under our policy, does the procurement plan for {c} need to be re-approved by the Purchasing Manager this month?
3. Are there at least 2 low-cost markets for {c} this month, and which ones are they?

## R6

**Kiểu (A/B/C/D):** C

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Khi giá bình quân cả nước của một mặt hàng tăng từ 25% trở lên trong vòng 3 tháng (tức là giá tháng hiện tại so với giá của tháng cách đó 3 tháng), công ty tạm dừng ký hợp đồng mua mới mặt hàng đó. Việc ký lại hợp đồng chỉ được thực hiện khi có phê duyệt của Giám đốc.

**Đặc tả:**

- Đại lượng: phần trăm thay đổi của giá bình quân cả nước (giá tại thời điểm, không phải bình quân cửa sổ).
- Khoảng thời gian: giá tháng được hỏi so với giá của tháng cách đó 3 tháng (ví dụ hỏi tháng 7 thì so với tháng 4).
- So với: chính mặt hàng đó, mức giá cả nước ở tháng trước đó 3 tháng (không so với chợ nào).
- Phép so sánh và ngưỡng: (giá tháng hỏi − giá tháng t−3) / giá tháng t−3 ≥ 25% → tạm dừng ký hợp đồng mới. Chiều: tăng. Đúng 25% vẫn kích hoạt.

**Câu hỏi:**

1. Theo quy định, hiện công ty có đang phải tạm dừng ký hợp đồng mua mới {c} không?
2. Giá bình quân cả nước của {c} đã tăng bao nhiêu phần trăm trong 3 tháng qua, và có vượt ngưỡng 25% dẫn đến tạm dừng mua không?
3. Nếu muốn ký hợp đồng mua {c} tháng này thì có cần xin phê duyệt của Giám đốc theo quy tắc tạm dừng không?

## R7

**Kiểu (A/B/C/D):** C

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Tại một chợ, nếu giá bán buôn của một mặt hàng trong tháng hiện tại giảm trên 15% so với cùng tháng năm trước thì Phòng Kế hoạch phải tổ chức họp xem xét việc tăng lượng mua tại chợ đó. Biên bản họp gửi Phó Giám đốc phụ trách thu mua.

**Đặc tả:**

- Đại lượng: phần trăm thay đổi của giá bán buôn tại chợ (giá tại thời điểm).
- Khoảng thời gian: tháng được hỏi so với cùng tháng của năm trước (cách 12 tháng).
- So với: chính chợ đó, chính mặt hàng đó, cùng kỳ năm trước (không so với cả nước).
- Phép so sánh và ngưỡng: (giá cùng tháng năm trước − giá tháng hỏi) / giá cùng tháng năm trước > 15% → phải họp xem xét tăng lượng mua. Chiều: giảm. Đúng 15% thì không kích hoạt.

**Câu hỏi:**

1. Giá {c} tại {m} tháng này so với cùng tháng năm ngoái thay đổi bao nhiêu phần trăm, và Phòng Kế hoạch có phải họp xem xét tăng mua không?
2. Theo quy định của ta, {m} có thuộc diện phải họp xem xét tăng lượng mua {c} trong tháng này không?
3. Giá {c} ở {m} có giảm quá 15% so với cùng kỳ năm trước không?

## R8

**Kiểu (A/B/C/D):** C

**Ngôn ngữ (vi/en):** en

**Câu quy tắc (chép lại từ human_policy.md):** If a commodity's wholesale price at a market increases by more than 10% compared with the previous month, and this happens in two consecutive months (the latest month and the month before it), the purchasing officer in charge must issue an early price warning for that market and commodity. Early warnings are logged in the monthly operations meeting minutes.

**Đặc tả:**

- Đại lượng: phần trăm thay đổi giá tại chợ so với tháng liền trước (giá tại thời điểm), xét hai lần liên tiếp.
- Khoảng thời gian: hai bước tháng-so-tháng: (tháng hỏi so với tháng t−1) và (tháng t−1 so với tháng t−2).
- So với: chính chợ đó, chính mặt hàng đó, tháng liền trước (không so với cả nước).
- Phép so sánh và ngưỡng: cả hai mức tăng đều > 10% (mỗi tháng tăng trên 10% so với tháng ngay trước nó) → phát cảnh báo sớm. Chỉ một trong hai tháng đạt thì không cảnh báo. Chiều: tăng. Đúng 10% không tính.

**Câu hỏi:**

1. Does the purchasing officer have to issue an early price warning for {c} at {m} this month?
2. What were the month-on-month price changes of {c} at {m} in each of the last two months, and were both above 10%?
3. Has the price of {c} at {m} risen by more than 10% for two months in a row, triggering an early warning under our policy?

## R9

**Kiểu (A/B/C/D):** D

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Giá tham chiếu của một mặt hàng là trung bình cộng của hai con số: giá bình quân cả nước trong 3 tháng gần nhất và giá bình quân cả nước trong 12 tháng gần nhất. Giá trần thu mua bằng giá tham chiếu cộng thêm 10%. Mọi đơn hàng có đơn giá vượt giá trần thu mua phải được Kế toán trưởng ký xác nhận trước khi thanh toán.

**Đặc tả:**

- Đại lượng: giá bình quân cả nước (trung bình cộng theo tháng) của mặt hàng, dùng cho hai cửa sổ khác nhau.
- Khoảng thời gian: cửa sổ 1 = 3 tháng gần nhất tính đến tháng hỏi; cửa sổ 2 = 12 tháng gần nhất tính đến tháng hỏi (cả hai đều bao gồm tháng hỏi).
- So với: không so sánh với chợ; chỉ tính công thức trên số liệu cả nước.
- Công thức: Giá tham chiếu = (BQ_3tháng + BQ_12tháng) / 2. Giá trần thu mua = Giá tham chiếu × 1,10. Đơn giá > giá trần → cần Kế toán trưởng ký.

**Câu hỏi:**

1. Giá tham chiếu và giá trần thu mua của {c} tại thời điểm hiện nay là bao nhiêu đồng/kg?
2. Nếu mua {c} với đơn giá bằng giá hiện tại ở {m} thì có vượt giá trần thu mua và phải xin Kế toán trưởng ký xác nhận không?
3. Theo công thức của công ty, giá trần thu mua {c} tháng này được tính ra bao nhiêu?

## R10

**Kiểu (A/B/C/D):** D

**Ngôn ngữ (vi/en):** en

**Câu quy tắc (chép lại từ human_policy.md):** The market price index for a commodity at a market equals the average price at that market over the latest 3 months divided by the average price at the same market over the same 3 months of the previous year, multiplied by 100. An index above 120 means any new purchase at that market requires approval from the Deputy Director; an index below 90 means the market is a "recommended source" for the commodity.

**Đặc tả:**

- Đại lượng: giá bình quân tại chợ (trung bình cộng theo tháng) của mặt hàng, ở hai cửa sổ.
- Khoảng thời gian: cửa sổ 1 = 3 tháng gần nhất tính đến tháng hỏi; cửa sổ 2 = đúng 3 tháng đó của năm trước (cùng kỳ năm trước).
- So với: chính chợ đó, cùng kỳ năm trước (không dùng số liệu cả nước).
- Công thức: Chỉ số = (BQ_3tháng_gần_nhất_tại_chợ / BQ_cùng_kỳ_năm_trước_tại_chợ) × 100. Chỉ số > 120 → cần Phó Giám đốc duyệt; chỉ số < 90 → chợ là "recommended source"; từ 90 đến 120 → bình thường.

**Câu hỏi:**

1. What is the current market price index of {c} at {m}, and does a new purchase there need the Deputy Director's approval?
2. Is {m} a "recommended source" for {c} right now according to our index rule?
3. How does the 3-month average price of {c} at {m} compare with the same period last year, expressed as our market price index?

## R11

**Kiểu (A/B/C/D):** D

**Ngôn ngữ (vi/en):** vi

**Câu quy tắc (chép lại từ human_policy.md):** Giá dự toán của một mặt hàng cho kỳ tiếp theo được tính như sau: lấy giá bình quân cả nước trong 6 tháng gần nhất, nhân với tỷ lệ giữa giá bình quân cả nước 6 tháng gần nhất và giá bình quân cả nước 6 tháng liền trước đó. Giá dự toán được Phòng Tài chính dùng để lập ngân sách thu mua và được điều chỉnh mỗi 6 tháng.

**Đặc tả:**

- Đại lượng: giá bình quân cả nước (trung bình cộng theo tháng) của mặt hàng, ở hai cửa sổ liền nhau.
- Khoảng thời gian: cửa sổ 1 = 6 tháng gần nhất tính đến tháng hỏi (tháng t−5 đến t); cửa sổ 2 = 6 tháng liền trước cửa sổ 1 (tháng t−11 đến t−6).
- So với: không so sánh với chợ; chỉ dùng số liệu cả nước.
- Công thức: Giá dự toán = BQ_6tháng_gần_nhất × (BQ_6tháng_gần_nhất / BQ_6tháng_liền_trước). Nói cách khác, giá dự toán = giá bình quân 6 tháng gần nhất được nhân thêm cùng tỷ lệ tăng/giảm mà kỳ 6 tháng gần nhất đã có so với kỳ trước.

**Câu hỏi:**

1. Giá dự toán của {c} cho kỳ tới theo công thức của Phòng Tài chính là bao nhiêu đồng/kg?
2. Giá bình quân cả nước 6 tháng gần nhất của {c} tăng hay giảm bao nhiêu so với 6 tháng liền trước, và từ đó giá dự toán tính ra bao nhiêu?
3. Để lập ngân sách thu mua {c}, Phòng Tài chính nên dùng giá dự toán là bao nhiêu tại thời điểm này?
