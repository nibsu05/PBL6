# Mưa tại trạm gần và toàn mạng bổ sung được gì cho dự báo theo giờ?

Thực nghiệm bổ sung PBL6, ngày 19/12/2026. SG là tên cấu hình đặc trưng do nhóm đặt trong thí nghiệm này. Phần thuật toán sử dụng LightGBM. Đóng góp của nhóm là cách khai thác dữ liệu trạm, kiểm tra ảnh hưởng của độ trễ và xác định giới hạn theo hạn dự báo.

## Câu hỏi và giao thức

Giữ nguyên 79 trạm đích, cửa sổ 24 giờ, nhãn Vrain và các mẫu của giao thức giờ. Sáu đầu ra là sáu lượng riêng từng giờ. Học trên 1.032.811 mẫu 2021–2022 và chọn số cây theo 676.870 mẫu 2023. Từng mô hình xác suất chọn ngưỡng trên 2023 để có 14.346 cảnh báo, bằng mốc giữ mưa. Các năm sau dùng ngưỡng đã khóa. Số lần báo có thể thay đổi.

| Cấu hình | Các biến ngoài 31 biến gốc R |
|---|---|
| R | Chỉ dùng mưa trạm đích, tháng và mã trạm |
| S | 16 biến từ hai nhóm tối đa 3 và 8 trạm gần nhất trong 40 km, kết thúc lúc t |
| L | Huấn luyện lại như S nhưng dữ liệu trạm gần chỉ đến t−1 |
| G | 5 biến tổng hợp trên những trạm khác toàn mạng |
| SG | Cả 16 biến lân cận và 5 biến toàn mạng, tổng 52 biến |

Hai tập lân cận được chọn theo khoảng cách Haversine trên 79 trạm có mẫu học. Ở từng tập, tính số trạm có số đo, trung bình, cực đại, tỷ lệ từ 0,1 mm, trung bình có trọng số 1/(1 + km), trung bình giờ trước, trung bình và cực đại của các tổng mưa ba giờ đầy đủ. G dùng bốn biến đầu và trung bình giờ trước trên tất cả các trạm ngoài trạm đích. Giữ số trạm bằng 0 và các thống kê không xác định ở dạng khuyết. Mọi đầu vào đều có thời gian kết thúc không quá t. Dữ liệu lịch sử chưa phản ánh đầy đủ độ trễ truyền tin.

Mỗi hạn có hai mô hình độc lập, hồi quy L2 và phân loại quan trắc từ 5 mm trong giờ đó. LightGBM 4.5.0, 31 lá, tối thiểu 128 mẫu/lá, 63 khoảng chia, tốc độ 0,07, tối đa 250 cây, dừng sau 20 vòng không cải thiện. Dự báo chính dùng seed 17. Độ nhạy theo năm seed 7, 17, 29, 42, 2024 chỉ áp dụng cho hồi quy Giờ 1 của R, S, G và SG. Với cấu hình này các seed chủ yếu thay đổi lấy mẫu chia khoảng. Các năm chung thời tiết giữa các lần chạy.

## Kết quả và giới hạn

Vòng 1 đặt trước phép so RMSE Giờ 1 của S trừ R trong năm 2025. Chênh lệch −0,03822 mm, khoảng 95% khối 7 ngày [−0,05408, −0,02176] và 14 ngày [−0,05663, −0,01788], 71/79 trạm giảm. L chỉ cải thiện 0,00251 mm và khoảng 14 ngày chứa 0. G cũng cải thiện. Mỗi khoảng dùng 5.000 lần lấy lại các khối ngày liên tiếp theo giờ Việt Nam, giữ chung mọi trạm. Khoảng này mô tả biến động theo các ngày quan sát.

Nhóm thử SG sau khi thấy kết quả S và G, mở rộng từ Giờ 1–2 sang đủ sáu hạn. Các năm 2024 và 2025 đã được dùng trong nghiên cứu trước. Hồi cứu 2026 dùng kênh modern từ 25/01 đến 28/11, yêu cầu đủ 24 giờ và sáu nhãn cùng nguồn, không yêu cầu ERA5. Ba giai đoạn đều so trên cùng mẫu trong từng cột. Các so sánh bổ sung mang tính thăm dò, chưa hiệu chỉnh đồng thời theo số phép thử.

| Giai đoạn | Số mẫu | RMSE Giờ 1 R | RMSE Giờ 1 SG | Trạm giảm |
|---|---:|---:|---:|---:|
| 2024 | 680.282 | 1,7733 | 1,7099 | 76/79 |
| 2025 | 679.461 | 2,1509 | 2,0807 | 75/79 |
| 2026 một phần | 541.296 | 1,7681 | 1,7147 | 73/79 |

Năm 2025, Giờ 1 giảm 3,26% RMSE và 4,85% MAE. Chênh lệch RMSE SG trừ R là −0,07017 mm, khoảng 95% theo khối 14 ngày [−0,09348, −0,04796]. Bộ phân loại SG báo đúng 9.694 thay vì 9.134, báo nhầm 8.546 thay vì 8.714, tổng số báo tăng 392. Điểm Brier giảm 6,31%. Sau một giờ khô, SG chỉ bắt 99/2.545 lượt mưa mạnh, báo nhầm 226 lượt. Từ Giờ 3 trở đi, MAE năm 2025 tăng. Ở Giờ 6 năm 2026, SG chỉ giảm RMSE tại 8/79 trạm. Ưu tiên kiểm chứng trực tiếp Giờ 1–2, giữ nguyên mô hình chính trên web.

Trong 440.035 mẫu chung của nghiên cứu 56 trạm, SG đạt RMSE Giờ 1 là 2,0106 mm và M5 đạt 2,0852 mm. M5 có điểm thấp hơn SG ở Giờ 3 và 6, khoảng 95% của hai chênh lệch đều chứa 0. SG được phép dùng trạm khác ngoài 56 trạm và lịch sử 24 giờ. M5 dùng ERA5 và cửa sổ 12 giờ. Phép so này đánh giá giải pháp hoàn chỉnh. Chỉ so M5 với M4 mới tách gần đúng tác động của attention trong cùng cụm.

Phát lại 178 lượt đã có kiểm chứng trước 19/12 cho 13.786 cặp đủ sáu nhãn. R khớp dự báo đã lưu đến độ chính xác làm tròn 0,001 mm. Giờ 1 của SG đạt 1,5052 mm so với R 1,5491 mm, G 1,5043 mm. Đầu vào lưu trữ chỉ gồm các trạm có đủ 24 giờ. Không gọi SG là dự báo được phát thật. Một phần tháng 11 trùng hồi cứu 2026.

## Tái hiện tại thư mục gốc dự án

Cần hai bản Parquet ngày 17/11 và 28/11 trong data/processed, các tệp mô hình R, mô hình sự kiện và manifest tương ứng của ngày 24/11, bảng dự báo M2–M6, tệp lưu đầu vào và kết quả tại trạm. Tệp riêng nằm trong data/operational. Không đưa các tệp này lên Git. Chạy lại từ đầu ở một bản sao dự án chưa có thư mục kết quả gauge_neighbors_2026_12_19 trong data/operational. Khi đã khóa mô hình, bỏ qua bước prepare và fit.

```powershell
.venv\Scripts\python.exe -B scripts/run_gauge_neighbors.py prepare
.venv\Scripts\python.exe -B scripts/run_gauge_neighbors.py fit
.venv\Scripts\python.exe -B scripts/run_gauge_neighbors.py predict
.venv\Scripts\python.exe -B scripts/run_gauge_neighbors.py score
.venv\Scripts\python.exe -B scripts/compare_gauge_scales.py
.venv\Scripts\python.exe -B scripts/complete_gauge_nowcast.py
.venv\Scripts\python.exe -B scripts/replay_gauge_neighbors.py
.venv\Scripts\python.exe -B -m unittest tests.test_gauge_neighbors
```

Vòng 1 dùng 12 mô hình gốc và huấn luyện 24 mô hình. Vòng G, SG bổ sung 14 lượt và hoàn thiện SG thêm 8 lượt. Tổng cộng 46 lượt mới. Các tệp protocol.json, scales_protocol.json và SG_protocol.json ghi nội dung từng vòng. Mỗi lần chọn ngưỡng và dừng sớm chỉ dùng dữ liệu 2023.

| Tệp | Cách đọc |
|---|---|
| SG_six.csv và SG_paired.csv | Sai số SG so với R, từng năm và từng hạn, chênh lệch tính SG trừ R |
| common56.csv | So cùng mẫu với nhóm mạng, chênh lệch tính mỗi dòng trừ M5 |
| scales_metrics.csv và scales_intervals.csv | R, S, G và SG cho hai giờ đầu, nhóm all và dry |
| scales_seeds.csv | RMSE riêng từng lần chạy Giờ 1 |
| metrics.csv, alerts.csv, paired.csv | Đối chứng vòng đầu, gồm cả L. Phân biệt ngưỡng 5 mm, ngưỡng lượng hiệu chỉnh và xác suất |
| replay_scales.csv | Phát lại với các đầu vào lưu từ 24/11 đến 17/12 |

## Chạy thử SG độc lập

Trong gói mô hình, chạy từ thư mục chứa predict_gauge_sg.py và thư mục models. Dùng Python 3.12 có numpy, pandas, pyarrow, lightgbm 4.5.0 và tzdata. Tệp đầu vào Parquet có các cột station_id, period_end_utc (múi giờ UTC), rain_mm (mm trong một giờ). Dùng chuỗi mưa đã kiểm tra chất lượng của cùng một kênh và các mã trạm chuẩn của dự án. Thay mốc phát và đường dẫn theo tệp thực tế. Dùng tên đầu ra mới cho mỗi lượt.

```powershell
python predict_gauge_sg.py observations_private.parquet --issue 2026-12-19T09:00:00+07:00 --out du_bao_thu.csv
```

Mỗi trạm đủ lịch sử trả về sáu dòng, gồm thời gian, lượng dự báo, xác suất đạt 5 mm, ngưỡng 2023 và cờ nghiên cứu. Chương trình đọc 24 giờ kết thúc tại mốc đã chọn, không ghi lên website hoặc gửi thông báo. Khi độ phủ trạm thấp, cần xem số trạm có dữ liệu trước khi dùng kết quả. Chỉ chia sẻ gói mô hình trong nhóm vì có danh sách láng giềng và khoảng cách.
