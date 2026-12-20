# Kiểm chứng sáu lượt ngắn hạn đã phát trước 19h

Đã kiểm tra các mốc 30/11, 01/12, 04/12, 05/12, 07/12 và 09/12/2026. Mỗi lượt có dự báo lưu trước giờ phát, tệp khớp mã kiểm tra khi đối chiếu và nhãn được nhận sau khi kết thúc cả ba kỳ. Chỉ giữ những cặp trạm và ngày phát đủ ba nhãn. Bốn lượt đầu có 56 trạm mỗi lượt, hai lượt cuối có 55 trạm mỗi lượt. Tổng cộng 334 mẫu mỗi hạn, 1.002 nhãn.

| RMSE gộp, mm/24 giờ | Ngày 1 | Ngày 2 | Ngày 3 |
|---|---:|---:|---:|
| Giữ mưa | 32,241 | 32,298 | 30,371 |
| GFS | 11,364 | **8,340** | 9,976 |
| MOS bốn năm | 12,272 | 11,591 | 11,338 |
| LightGBM B | **10,353** | 8,477 | **8,947** |

| MAE của dự báo kỳ vọng, mm/24 giờ | Ngày 1 | Ngày 2 | Ngày 3 |
|---|---:|---:|---:|
| GFS | 4,245 | 4,323 | 5,241 |
| LightGBM B | 4,242 | 5,485 | 5,137 |

Ở Ngày 2, B dự báo thừa trung bình 4,458 mm. Chỉ 8/1.002 nhãn đạt 50 mm. Các lượt có thể chung ngày đích và chịu cùng đợt thời tiết. Chưa đủ căn cứ kết luận mô hình cảnh báo tốt các đợt mưa lớn. Bảng dùng RMSE gộp trên cặp trạm và ngày phát. Các bảng hồi cứu tính RMSE riêng từng trạm rồi lấy trung bình.

Nguồn đối chiếu nội bộ gồm nhật ký phát, dự báo và tệp kiểm chứng trong `gfs_training_window_2026_11_18/live`. Không công bố số đo hay dự báo từng trạm.
