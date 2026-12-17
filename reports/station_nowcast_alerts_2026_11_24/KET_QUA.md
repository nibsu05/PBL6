# Cảnh báo mưa từ 5 mm trong một giờ tại trạm

LightGBM dự báo lượng với ngưỡng đã hiệu chỉnh bắt được nhiều ca mưa hơn ở Giờ 6. Mô hình dự báo xác suất trực tiếp cho kết quả gần với phương án này. Hai năm hồi cứu cho hướng chênh lệch khác nhau, với khoảng bất định đều chứa 0.

## Cách thực hiện

- Dùng cùng 79 trạm, sáu lượng mưa một giờ và cùng đầu vào của LightGBM R. Huấn luyện sáu bộ phân loại trên 1.032.811 mẫu 2021–2022. Chọn số cây bằng log-loss trên 676.870 mẫu năm 2023.
- Lấy số lần mốc giữ mưa vừa đo đạt 5 mm trên năm 2023 làm ngân sách. Mỗi phương án được phép báo **14.346 lần trên 676.870 lượt**, khoảng **21,2 lần trên 1.000 lượt** mỗi hạn. Khóa riêng ngưỡng lượng và ngưỡng xác suất của từng hạn, rồi giữ chúng khi chấm 2024 và 2025. Số lần thực tế có thể thay đổi theo năm.
- Sự kiện luôn là **Vrain thực đo từ 5 mm trong đúng một giờ đích**. Ở Giờ 6, bộ ngưỡng 2023 báo sự kiện khi LightGBM dự báo lượng từ 2,49 mm hoặc xác suất dự báo từ 17,65%, tùy phương án. Cả hai dùng ngưỡng 5 mm cho nhãn và cách đếm sự kiện.

## Giờ 6 trên 679.461 lượt trạm–giờ của năm 2025

Có 17.034 lượt thực đo đạt 5 mm. POD là phần ca mưa bắt được, FAR là phần báo nhầm trong các lần đã báo và CSI tính cả bỏ sót lẫn báo nhầm.

| Phương án | Lượt báo | Trúng | Bỏ sót | Báo nhầm | POD | FAR | CSI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Giữ mưa vừa đo từ 5 mm | 17.026 | 4.659 | 12.375 | 12.367 | 27,4% | 72,6% | 0,158 |
| Lượng dự báo từ 5 mm | 3.681 | 1.464 | 15.570 | 2.217 | 8,6% | **60,2%** | 0,076 |
| Lượng với ngân sách báo động | 18.695 | **5.715** | **11.319** | 12.980 | **33,6%** | 69,4% | **0,190** |
| Xác suất với ngân sách báo động | 18.516 | 5.470 | 11.564 | 13.046 | 32,1% | 70,5% | 0,182 |

So với cắt lượng trực tiếp ở 5 mm, cắt theo ngân sách bắt thêm 4.251 ca và báo nhầm thêm 10.763 lần. Đây là đánh đổi chính cần xem khi chọn chính sách báo. So xác suất với lượng theo ngân sách, POD Giờ 6 chênh **+1,80 điểm phần trăm** ở 2024 và **−1,44 điểm phần trăm** ở 2025. Các khoảng 95% lần lượt là [−0,39, +4,44] và [−6,19, +1,61] điểm phần trăm, tính từ 4.000 lượt lấy mẫu lại theo khối 14 ngày, ghép cặp các phương án. Ngân sách khớp trên 2023. Ở Giờ 6 năm 2025 có 27,51 lượt báo trên 1.000 mẫu của phương án lượng và 27,25 lượt của phương án xác suất.

## Kiểm chứng tiếp

Hai năm 2024–2025 đã được xem trong dự án và được dùng ở đây cho đánh giá hồi cứu. Tác vụ giờ thử cả bốn phương án cạnh dự báo lượng, lưu xác suất và quyết định trước khi có nhãn. Sau sáu giờ, tác vụ chấm trên các ca có số đo Vrain, theo cùng mẫu cho bốn phương án. Nhật ký và kết quả theo trạm nằm trong vùng dữ liệu nội bộ. Cần tích lũy các đợt mưa mới để đánh giá sự đánh đổi và tính ổn định của mức cải thiện.

Thiết kế và số tổng hợp ở [protocol](protocol.json), [đủ sáu hạn](event_metrics.csv) và [khoảng bất định Giờ 6](paired_pod_h6.csv). Tái chạy bằng `.venv\Scripts\python.exe -X utf8 scripts/run_station_nowcast_alerts.py` với gói quan trắc và mô hình LightGBM R đã khóa.
