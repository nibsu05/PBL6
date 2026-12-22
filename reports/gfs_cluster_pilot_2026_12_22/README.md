# Có nên phân cụm trạm cho cả hai hạn dự báo mưa ở Đà Nẵng?

Ngày 22/12/2026 · Thử nghiệm hồi cứu bổ sung · Không thay đổi mô hình đang chạy

**Đề xuất giữ mô hình chung cho vận hành nhánh ngày và đưa kết quả phân cụm vào phần thảo luận.** Ở Ngày 3, huấn luyện riêng theo cụm giảm RMSE khoảng 0,33–0,35 mm/24 giờ trên hai giai đoạn đã xem. Ngày 1 cho kết quả ngược lại. Chưa có cơ sở chuyển cả ba hạn sang mô hình riêng theo cụm.

## 1. Câu hỏi chung và hai cơ chế khác nhau

Đích dự báo ở cả hai nhánh vẫn là **lượng mưa tại từng trạm**. Việc chia cụm có thể thay đổi hai điều độc lập.

- **Học riêng theo vùng** quyết định những trạm nào cùng góp dữ liệu để học một bộ tham số. Khi phát dự báo, mô hình vẫn có thể chỉ đọc số đo của trạm đích.
- **Đọc thêm số đo lân cận** thay đổi thông tin mô hình được phép dùng lúc phát. Một mô hình chung toàn vùng cũng có thể làm việc này.

Ở hạn giờ, một trạm đang khô có thể nằm gần nơi đang mưa. Trong dữ liệu thăm dò năm 2025 của dự án, tỷ lệ trạm đang khô có mưa từ 1 mm trong giờ kế tiếp là 5,78% nếu có trạm khác cùng cụm đang mưa và 0,49% nếu cả cụm khô. Đây là liên hệ quan sát, có thể chịu ảnh hưởng của thời tiết chung. Chưa thể suy ra hướng di chuyển của mưa.

[Đối chiếu Bi-LSTM theo giờ](../m5_vrain_2026_12_19/README.md) dùng cùng bộ đầu vào E0 có khí tượng lịch sử, 5 seed và 440.035 mẫu trạm–giờ năm 2025. CSI đo khả năng phát hiện mưa từ 5 mm trong **từng giờ đích**, càng cao càng tốt.

| Bi-LSTM trên E0 | Giờ 1 | Giờ 3 | Giờ 6 |
| --- | ---: | ---: | ---: |
| M3 · Mạng chung, đọc riêng từng trạm | 0,3498 | 0,2473 | 0,1660 |
| M4 · Mạng riêng mỗi cụm, đọc riêng từng trạm | 0,3414 | 0,2473 | 0,1766 |
| M5 · Mạng riêng mỗi cụm, thêm cross-attention giữa trạm | 0,3592 | 0,2551 | 0,1740 |

Ở Giờ 1, chỉ tách mạng làm CSI giảm 0,0084. Khi M5 đọc thêm tín hiệu trong cụm qua attention, CSI tăng 0,0178 so với M4, khoảng 95% từ +0,0095 đến +0,0253. Ở Giờ 3 và 6, khoảng chênh lệch M5 với M4 đều chứa 0. Attention đồng thời làm thay đổi số tham số và quyền truy cập thông tin. Muốn quy tác dụng riêng cho trọng số attention, cần thêm đối chứng lấy trung bình tín hiệu. Muốn kết luận tương tự cho M5-Vrain trên web, cần đối chiếu M3, M4 và M5 cùng đầu vào mưa và tháng. [Bảng chênh lệch CSI](../m5_vrain_2026_12_19/regional_csi_contrasts.csv).

Ở hạn ngày, 19h hôm nay phát ba tổng mưa 24 giờ liên tiếp. Ví dụ, Ngày 3 bắt đầu sau 48 giờ và kết thúc sau 72 giờ. Mưa vừa đo ở trạm bên cạnh có thể ít đại diện cho thời tiết của khoảng này. GFS đã cung cấp dự báo cho đúng kỳ đích. Mô hình chung LightGBM B còn biết mã trạm, vị trí và địa hình. Mỗi hạn có một mô hình riêng học từ toàn bộ trạm. Việc chia nhỏ có thể giúp học sai lệch dự báo theo vùng, đồng thời giảm số đợt mưa mà từng mô hình được học. Cả hai khả năng đều cần kiểm tra.

Trước đây nhóm đã thử [trung bình và cực đại mưa dự báo GFS trong bán kính 25 và 50 km](../gfs_neighborhood_2026_11_24/protocol.json). Trên 57 trạm, RMSE thay đổi −0,014 / −0,105 / +0,024 mm theo từng hạn, [cả ba khoảng đồng thời đều chứa 0](../gfs_neighborhood_2026_11_24/paired_comparisons.csv). Phép thử đó giữ mô hình chung và chỉ bổ sung thông tin GFS.

## 2. Thử nghiệm mới trên cùng 56 trạm

Dùng đúng 8 cụm đã lập từ vị trí và thống kê khí tượng ERA5 giai đoạn 2021–2022 của nhánh giờ. Tất cả cấu hình cùng loại một trạm trong bộ 57 trạm chưa có cụm, kể cả khi huấn luyện. Không cần ERA5 của ngày dự báo. Mỗi hạn có 71.599 mẫu huấn luyện 2021–2024. Cụm nhỏ nhất có 2 trạm với 2.405 mẫu, cụm lớn nhất có 10 trạm với 12.685 mẫu. Nhiều trạm có thể cùng trải qua một đợt mưa.

| Ký hiệu | Cách huấn luyện mỗi hạn | Số đo Vrain dùng khi phát |
| --- | --- | --- |
| G | Một mô hình chung | Lịch sử trạm đích |
| L | Một mô hình cho mỗi cụm | Lịch sử trạm đích |
| GN | Một mô hình chung | Thêm mưa của các trạm khác cùng cụm |
| LN | Một mô hình cho mỗi cụm | Thêm mưa của các trạm khác cùng cụm |

Giữ cấu hình dự báo lượng kỳ vọng của [LightGBM B](../gfs_training_window_2026_11_18/KET_LUAN.md), gồm 26 biến gốc, hàm mất mát Tweedie với p = 1,5 và 171 / 109 / 76 cây theo từng hạn. Các biến gốc gồm mưa dự báo và khí tượng GFS, lịch, mã trạm, tọa độ, địa hình và lịch sử mưa Vrain. Dùng cùng 5 seed 17, 29, 43, 7, 42 cho mọi cấu hình. Ba seed đầu kế thừa từ nhánh ngày. Tính trung bình dự báo trước khi chấm. Số cây giữ cố định trên **mỗi mô hình**, nên phương án tách cụm có tổng cộng tám lần số mô hình. Đây là phép kiểm tra cách tổ chức huấn luyện khi giữ nguyên cấu hình B, chưa tối ưu riêng từng cụm.

GN và LN thêm sáu biến, gồm trung bình và cực đại tổng mưa của **các trạm khác** cùng cụm trong 1, 6 và 24 giờ kết thúc lúc 18h. Tính trực tiếp từ kênh Vrain tương ứng trước khi xét nhãn tương lai của trạm bên cạnh. Chỉ tính một trạm nếu đủ số giờ trong cửa sổ đó. Giữ giá trị thiếu nếu tất cả trạm bên cạnh đều khuyết. Ba tổng mưa tự dựng tại trạm đích đã được đối chiếu với đầu vào gốc trên mọi hàng. Đây là cách tổng hợp đơn giản để kiểm tra giá trị của số đo lân cận. Chưa thử cross-attention ở hạn ngày và chưa kiểm chứng độ trễ nhận dữ liệu trong vận hành.

## 3. Kết quả và độ chắc chắn

RMSE tính riêng từng trạm rồi lấy trung bình đều giữa 56 trạm, đơn vị mm/24 giờ, càng thấp càng tốt. So sánh trong từng hàng. Năm 2025 đã được dùng cho hiệu chỉnh ở nghiên cứu B. Năm 2026 là hồi cứu một phần năm. Cả hai giai đoạn đều đã được xem trước đó.

| Giai đoạn | Hạn | G | L | GN | LN | Chênh lệch L − G | Khoảng đồng thời 95% của L − G |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2025 | Ngày 1 | 25,551 | 25,749 | 25,417 | 26,023 | +0,198 | [−0,112, +0,630] |
| 2025 | Ngày 2 | 28,647 | 28,242 | 28,669 | 28,410 | −0,404 | [−0,887, +0,062] |
| 2025 | Ngày 3 | 30,915 | 30,562 | 30,907 | 30,659 | −0,352 | [−0,680, −0,002] |
| 2026 | Ngày 1 | 15,449 | 15,787 | 15,546 | 15,951 | +0,338 | [−0,204, +1,104] |
| 2026 | Ngày 2 | 17,348 | 17,147 | 17,330 | 17,149 | −0,201 | [−0,665, +0,501] |
| 2026 | Ngày 3 | 20,164 | 19,837 | 20,174 | 19,907 | −0,327 | [−0,627, +0,031] |

- **Ngày 1** có RMSE cao hơn khi tách cụm ở cả 5 seed trong hai giai đoạn. Thêm mưa lân cận vào mô hình chung giúp trong năm 2025 nhưng đổi chiều năm 2026.
- **Ngày 2** giảm RMSE trung bình khi chia cụm, song chỉ 26/56 trạm cải thiện trong năm 2026. Với những mẫu thực đo từ 50 mm/24 giờ, MAE gộp tăng từ 57,66 lên 58,15 mm năm 2026. Chưa thể suy ra cảnh báo mưa lớn tốt hơn từ RMSE chung.
- **Ngày 3** có tín hiệu đáng theo dõi nhất. Tách cụm giảm RMSE ở cả 5 seed trong từng giai đoạn và ở 46/56 trạm năm 2025, 37/56 trạm năm 2026. Mức giảm tương đối khoảng 1,14% và 1,62%. Thêm mưa lân cận vào mô hình theo cụm lại làm tăng RMSE Ngày 3 ở cả hai giai đoạn.

Năm 2025 có 18.372 mẫu mỗi hạn từ 362 ngày phát thuộc kênh Vrain cũ. Năm 2026 có 14.210 mẫu mỗi hạn từ 280 ngày phát thuộc kênh hiện hành, từ 06/02 đến 12/11. Không cộng gộp hai kênh hoặc so mức sai số giữa hai năm để suy ra tiến bộ. Đây là phép thử riêng trên 56 trạm, khác với bảng chính dùng 57 trạm và 3 seed.

Khoảng bất định dùng 10.000 lần lấy mẫu lại theo khối tròn 14 ngày phát liên tiếp. Giữ các trạm cùng ngày và dùng chung lần lấy mẫu cho các mô hình. Hiệu chỉnh Bonferroni cho 5 cặp so sánh × 3 hạn trong từng giai đoạn. Khoảng Ngày 3 năm 2025 chỉ vừa nằm dưới 0. Năm 2026 cả ba khoảng L − G đều chứa 0. Năm seed cùng quan sát một lịch thời tiết, nên độ ổn định theo seed chưa chứng minh khả năng lặp lại trên mùa mưa mới.

### Hai kiểm tra bổ sung sau khi thấy tín hiệu Ngày 3

1. **Cụm thực so với chia ngẫu nhiên.** Giữ nguyên số mô hình, kích thước từng cụm, siêu tham số và 5 seed. Xáo thành viên trạm 20 lần với hạt giống 22122026. Nhóm cố định có RMSE 30,562 năm 2025 và 19,837 năm 2026. [Hai mươi cách chia ngẫu nhiên](partition_check_d3.csv) lần lượt nằm trong khoảng 30,711–30,867 và 20,009–20,213. Đáng chú ý, 20/20 và 19/20 cách chia ngẫu nhiên cũng có RMSE thấp hơn mô hình chung. Một phần lợi ích có thể đến từ việc có nhiều mô hình. Cách chia theo vùng vẫn cho điểm tốt hơn cả 20 cách xáo trộn trong hai giai đoạn. Chưa tách được vai trò của địa lý và khí hậu ERA5.
2. **Ảnh hưởng của từng tháng.** Giữ nguyên dự báo, lần lượt bỏ một tháng phát khi chấm điểm. [Chênh lệch L − G](month_sensitivity_d3.csv) giữ dấu âm trong 12/12 lần năm 2025 và 10/10 lần năm 2026. Mức giảm dao động 0,233–0,371 và 0,222–0,362 mm/24 giờ. Các lần kiểm tra có nhiều ngày trùng nhau, không tính như 22 tập kiểm định độc lập.

Hai kiểm tra này được chọn sau khi thấy kết quả. Chúng giúp xác định giả thuyết cần kiểm tra tiếp, chưa xác nhận hiệu quả trên dữ liệu mới.

## 4. Cách chốt nghiên cứu

**Đóng góp chính vẫn là giá trị của thông tin đầu vào theo từng hạn.** Ở hạn giờ, kết quả E0 ủng hộ việc đọc thêm tín hiệu qua attention rõ nhất ở Giờ 1. Ở hạn ngày, [thử nghiệm chính trên 57 trạm](../gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md) cho thấy thêm nhiệt độ, độ ẩm, gió 850 hPa và hơi nước toàn cột GFS vào bộ đã có mưa dự báo và mưa quan trắc giúp giảm RMSE khoảng 0,83 mm ở cả Ngày 2 và 3. Không cộng con số này với mức giảm của phép thử phân cụm do khác giai đoạn, tập trạm và mô hình đối chứng.

**Nếu làm tiếp, ưu tiên một phép so đã định trước ở Ngày 3.** Giữ nguyên G và L, thêm phương án một mô hình chung có mã cụm để đánh giá lợi ích của việc giữ chung dữ liệu huấn luyện. Có thể thêm cách chia chỉ theo tọa độ nếu muốn kiểm tra giá trị của ERA5 lịch sử khi tạo cụm. Chốt cách chia trước khi có nhãn mới, lưu dự báo song song và đánh giá trên các đợt mưa mới với cùng tập trạm. Theo dõi RMSE trung bình giữa trạm, sai số ở mưa từ 50 mm và độ phủ đầu vào. Muốn kết luận về cảnh báo, phải đánh giá riêng xác suất, tỷ lệ phát hiện và báo nhầm. Chưa cần mở rộng sang mạng attention cho cả ba hạn ngày.

**Câu trả lời ngắn khi bảo vệ**

> Cả hai nhánh đều dự báo tại từng trạm và đều kiểm tra giá trị của thông tin không gian. Với dự báo giờ, tín hiệu rõ nhất đến khi mô hình được đọc thêm trạng thái trạm bên cạnh ở Giờ 1. Với dự báo ngày, nhóm đã thử lại cùng tám cụm. Tách mô hình giúp giảm nhẹ sai số Ngày 3 nhưng làm tăng sai số Ngày 1. Vì vậy nhóm giữ mô hình chung cho hệ thống dự báo ngày và dành phương án theo cụm cho kiểm chứng tiếp theo.

### Cơ sở nghiên cứu để đối chiếu

- [Friedli, Ginsbourger và Bhend, 2021](https://link.springer.com/article/10.1007/s00477-020-01928-4) nghiên cứu hiệu chỉnh mưa dự báo theo ngày ở Thụy Sĩ bằng cách cho trọng số theo độ tương đồng địa hình. Đây là cơ sở để xem xét mức độ chia sẻ dữ liệu giữa các trạm, kể cả những cách chia sẻ mềm.
- [Postprocessing of NWP Precipitation Forecasts Using Deep Learning](https://journals.ametsoc.org/view/journals/wefo/38/3/WAF-D-21-0207.1.xml) so sánh mạng học từ dữ liệu gộp bốn trạm với cách học riêng theo trạm trong hiệu chỉnh dự báo mưa. Việc thử một mô hình chung có tiền lệ trong nghiên cứu.
- [A Convolutional Neural Network-Based Model for Precipitation Nowcasting Leveraging Data From Gauge Stations](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2025JH000962) ghi nhận trường hợp mô hình một trạm tốt hơn cấu hình nhiều trạm ở Ischia. Cần kiểm chứng theo địa điểm, cách tổng hợp và hạn dự báo. Các bài này cung cấp động cơ thiết kế thí nghiệm, còn mọi con số tại Đà Nẵng ở trên lấy từ dự án.

### Tái lập và kiểm tra

Từ thư mục gốc dự án, cần bốn bản đầu vào đúng mã băm ghi trong [giao thức](protocol.json). Lệnh thứ nhất chạy 270 lượt khớp mô hình và tính độ nhạy theo tháng. Lệnh thứ hai chỉ chạy đối chứng xáo trộn Ngày 3, gồm 20 cách chia và một lượt lặp lại cách chia cố định.

```powershell
.\.venv\Scripts\python.exe scripts/run_gfs_cluster_pilot.py
.\.venv\Scripts\python.exe scripts/run_gfs_cluster_pilot.py --check-partition
.\.venv\Scripts\python.exe -m unittest tests.test_gfs_cluster_pilot tests.test_gfs_window tests.test_gfs_daily_v2
```

[Mã thí nghiệm](../../scripts/run_gfs_cluster_pilot.py) · [Kiểm thử dữ liệu giả lập](../../tests/test_gfs_cluster_pilot.py) · [Quy mô huấn luyện](train_support.csv) · [Điểm tổng hợp](metrics.csv) · [Chênh lệch ghép cặp](contrasts.csv) · [Điểm từng seed](seeds.csv).

Các đầu ra chỉ có kết quả tổng hợp. Không ghi dự báo từng trạm, tọa độ hay bộ trọng số mới. Phép thử không can thiệp vào lịch cập nhật hay hệ thống thông báo.
