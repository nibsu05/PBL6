# Dự báo lượng mưa ngắn hạn tại 57 trạm ở Đà Nẵng

Đây là mục lục cho phần dự báo ngày của báo cáo PBL6. Câu hỏi nghiên cứu chính là liệu khí tượng dự báo từ GFS có giúp hiệu chỉnh lượng mưa tại trạm tốt hơn so với chỉ dùng mưa GFS, thông tin trạm, lịch và mưa quá khứ.

## Từ dữ liệu tới kết quả

Phát lúc 19h giờ Việt Nam. Mỗi trạm có ba nhãn Vrain riêng cho các khoảng 0–24, 24–48 và 48–72 giờ. Nếu phát tối thứ Hai thì Ngày 2 là tổng mưa từ 19h thứ Ba đến 19h thứ Tư. Không cộng dồn ba ngày. Không thay số đo thiếu bằng 0 hay mưa lưới.

1. Nhận GFS chu kỳ 00 UTC đã có trước giờ phát và nội suy tới vị trí trạm. Mưa GFS được quy về đúng từng cửa sổ 24 giờ. Trạng thái khí quyển +24, +48 và +72 giờ đại diện cho giữa từng cửa sổ.
2. Ghép bảy tổng mưa ngày trong lịch sử, các tổng 1, 6, 24 giờ gần nhất theo giả định trễ một giờ, biến lịch, vị trí và mã trạm. Cấu hình N0 có 16 biến.
3. N1 bổ sung nhiệt độ, độ ẩm tương đối, hai thành phần gió 850 hPa và hơi nước toàn cột, thành 21 biến. N3 bổ sung năm biến địa hình vào N1, thành 26 biến. N5 có 32 biến, gồm các dẫn xuất gió, ẩm và địa hình. Xem [danh mục](../reports/gfs_training_window_2026_11_18/feature_sets.json) và [thiết kế đối chứng](../reports/gfs_station_final_2026_11_17/BAO_CAO_KIEM_DINH.md).
4. So sánh GFS gốc, hiệu chỉnh thống kê MOS, LightGBM và GRU trên cùng mẫu trong từng giao thức. Đánh giá lượng kỳ vọng bằng RMSE, trung vị bằng MAE, sự kiện bằng CSI, POD và FAR. Xét độ nhạy với ba seed 17, 29 và 43 trong các thí nghiệm có lặp. Năm seed thuộc đợt nghiên cứu cực ngắn.

## Những kết quả nên dùng khi viết báo cáo

| Phạm vi | Câu hỏi | Kết quả và tài liệu |
|---|---|---|
| Kiểm định 2025 sau khóa | Khí tượng GFS giúp được gì? | [17 cấu hình](results/01_kiem_dinh_2025.md) và [năm phép so đạt tiêu chí](results/03_doi_chieu.md). Khi giữ LightGBM, thêm năm biến khí tượng N1 giảm RMSE 0,829 và 0,833 mm ở Ngày 2 và 3 so với N0. |
| Hồi cứu 2026 | Đổi số năm học và hàm mất mát có lợi không? | [14 cấu hình](results/02_hoi_cuu_2026.md). LightGBM B giảm RMSE 23,3%, 11,5% và 18,8% so với GFS. C có điểm tốt hơn ở Ngày 1, D ở Ngày 2 trong nhóm A–D. |
| Lượt phát thật | Vận hành có giữ được hiệu quả không? | [Sáu lượt đủ nhãn](results/04_phat_that.md). B có RMSE thấp hơn GFS ở Ngày 1 và 3, cao hơn ở Ngày 2. Số ngày còn ít. |

### Vì sao đưa B và GFS lên web?

GFS gốc là đầu vào số trị và mốc đối chiếu. LightGBM B dùng N3, Tweedie và dữ liệu 2021–2024. Lựa chọn dựa trên kiểm tra trong tập huấn luyện, sau đó hiệu chỉnh xác suất trên 2025. B là cấu hình theo dõi. GRU N5 có kết quả tốt ở giao thức hai năm nhưng chưa có phép so huấn luyện bốn năm tương đương với B.

Ở giao thức ban đầu, 2021–2022 có 35.116 mẫu huấn luyện, 2023 có 18.365 mẫu hiệu chỉnh, 2024 có 19.405 mẫu phát triển và 2025 có 18.723 mẫu kiểm định sau khóa. Vòng B dùng lại 2025 cho hiệu chỉnh. Không gọi 2025 là kiểm định độc lập của B, hoặc lấy chênh lệch giữa điểm GRU năm 2025 và B năm 2026 để xếp hạng.

## Tái hiện và hình cho báo cáo

- [Notebook tổng hợp có kết quả](notebooks/01_Tong_hop_ngan_han.ipynb) chạy trên các bảng đã công bố trong kho. Từ gốc dự án chạy `python short_range/summarize.py` để tạo lại các bảng 01–03, không cần GPU. Bảng 04 ghi cố định sáu lượt có đủ nhãn.
- [Hình kiểm định 2025](../reports/gfs_station_final_2026_11_17/rmse_test2025.png), [khoảng tin cậy](../reports/gfs_station_final_2026_11_17/feature_test_ci.png), [cửa sổ và hàm mất mát](../reports/gfs_training_window_2026_11_18/rmse_factorial.png), [phân tích mưa lớn](../reports/gfs_training_window_2026_11_18/dry_heavy.png).
- [Kết luận tổng hợp](../reports/gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md), [mã chấm kiểm định](../scripts/score_gfs_final.py), [mã thí nghiệm A–D](../scripts/run_gfs_window.py), [mã thu và kiểm chứng từng lượt](../scripts/track_gfs_window_issue.py). Dữ liệu nguồn, dự báo từng trạm và trọng số chỉ chia sẻ nội bộ.
