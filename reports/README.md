# Danh mục báo cáo thí nghiệm

Mỗi thư mục là một thí nghiệm, đặt tên theo ngày bắt đầu. Bên trong thường có giao thức (`protocol.json`), bảng chỉ số tổng hợp (`*.csv`) và kết luận (`*.md`). Dữ liệu từng trạm, mô hình và dự báo từng lượt không có ở đây.

## Dùng trong báo cáo cuối kỳ

### Nhánh ngắn hạn (1–3 ngày)

| Thư mục | Nội dung |
|---|---|
| [gfs_station_final_2026_11_17](gfs_station_final_2026_11_17/BAO_CAO_KIEM_DINH.md) | **Kiểm định khóa năm 2025**: 17 cấu hình, 15 phép so đặt trước |
| [gfs_training_window_2026_11_18](gfs_training_window_2026_11_18/) | Số năm huấn luyện và hàm mất mát (A–D), phương án vận hành **B**, hồi cứu 2026, lượt phát thật |
| [gfs_short_range_closeout_2026_11_24](gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md) | **Kết luận chốt** nhánh ngắn hạn và kiểm tra tái lập |
| [gfs_cluster_pilot_2026_12_22](gfs_cluster_pilot_2026_12_22/README.md) | **Thử nghiệm bổ sung trên 56 trạm**. So sánh mô hình chung với 8 mô hình theo cụm và kiểm tra đóng góp của mưa ở trạm lân cận. |
| [gfs_temporal_2026_11_17](gfs_temporal_2026_11_17/) | Thử thêm diễn biến GFS trong ngày (49 biến), chưa cải thiện có ý nghĩa |
| [gfs_gated_amount_2026_11_24](gfs_gated_amount_2026_11_24/KET_LUAN.md), [gfs_neighborhood_2026_11_24](gfs_neighborhood_2026_11_24/), [gfs_weighted_amount_2026_11_24](gfs_weighted_amount_2026_11_24/) | Thử cải thiện mưa lớn: điều chỉnh lượng, GFS lân cận, tăng trọng số |
| [station_update_2026_11_16](station_update_2026_11_16/) | Dữ liệu Vrain và GFS cập nhật đến 2026 |

### Nhánh cực ngắn (1–6 giờ)

| Thư mục | Nội dung |
|---|---|
| [m5_vrain_2026_12_19](m5_vrain_2026_12_19/README.md) | **M5 (cụm + attention), 5 seed**; so sánh M5 có ERA5 và M5-Vrain chỉ dùng mưa trạm |
| [station_nowcast_2026_11_24](station_nowcast_2026_11_24/README.md) | LightGBM R, Bi-LSTM và giữ mưa trên 79 trạm |
| [station_nowcast_alerts_2026_11_24](station_nowcast_alerts_2026_11_24/KET_QUA.md) | Ngưỡng cảnh báo mưa theo giờ |
| [gauge_neighbors_2026_12_19](gauge_neighbors_2026_12_19/README.md) | LightGBM dùng mưa trạm lân cận (SG) |
| [station_hourly_era5_2026_11_17](station_hourly_era5_2026_11_17/MO_TA_DU_LIEU.md) | Bộ dữ liệu giờ Vrain + ERA5 theo trạm |

### Hệ thống và website

| Thư mục | Nội dung |
|---|---|
| [danang_system_2026_11_24](danang_system_2026_11_24/THIET_KE_HE_THONG.md) | Thiết kế hệ thống, sơ đồ, xử lý khi nguồn thiếu |
| [station_forecast_unified_2026_11_24](station_forecast_unified_2026_11_24/BAO_CAO_CHI_TIET.md) | Bản đồ chung hai nhánh và đối chiếu giờ–ngày |
| [station_forecast_reviewed_2026_11_24](station_forecast_reviewed_2026_11_24/DE_XUAT_MO_RONG.md) | Đề xuất mở rộng sang Huế |

## Lịch sử phát triển

Các thư mục còn lại ghi lại những hướng nhóm đã thử trước khi chốt cách làm hiện tại. Kết quả của chúng **không** dùng để kết luận trong báo cáo cuối, nhưng được giữ để truy vết.

| Giai đoạn | Hướng thử | Ví dụ thư mục |
|---|---|---|
| 09–10/2026 | Dự báo mưa **trung bình toàn vùng** bằng dữ liệu lưới (ERA5, GSMaP), mô hình Bi-LSTM, Informer, TFT | `professor_report`, `followup_danang`, `regional_*`, `informer_*`, `short_range_*_2026_10_*` |
| 04/11/2026 | Dự báo ngày bằng mưa lưới CPC | `daily_gauge_2026_11_04`, `daily_gauge_slides_2026_11_04` |
| 09–11/11/2026 | Chuyển sang **dự báo tại trạm Vrain**; thử GFS trên 20 rồi 57 trạm | `vrain_*`, `station_data_handoff_*`, `gfs_station_pilot_*`, `gfs_station_57_*`, `gfs_station_daily_v2_*` |
| 18/11/2026 | Slide giải thích nhánh ngắn hạn | `short_range_comprehensive_2026_11_18`, `short_range_explained_v2_2026_11_18` |

Một số tệp trong `reports/` bị khóa mã băm (xem `.gitattributes`). Không đổi tên hay di chuyển các thư mục đang dùng, vì tác vụ dự báo và các script kiểm chứng đọc theo đúng đường dẫn này.
