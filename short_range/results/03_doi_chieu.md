# Năm đối chiếu đạt tiêu chí kiểm định 2025

Chênh lệch bằng điểm mô hình trừ điểm đối chứng. Giá trị âm nghiêng về mô hình. Khoảng đồng thời 95% dùng 5.000 lần lấy mẫu lại theo khối 14 ngày. Các giá trị p đã hiệu chỉnh Holm.

| Mô hình | Đối chứng | Ngày | Chỉ số | Chênh lệch (mm) | Khoảng đồng thời | p Holm |
|---|---|---:|---|---:|---|---:|
| LGB_N1 | LGB_N0 | 2 | RMSE kỳ vọng | -0,829 | [-1,350, -0,185] | 0.00179964 |
| LGB_N1 | LGB_N0 | 3 | RMSE kỳ vọng | -0,833 | [-1,432, -0,024] | 0.00319936 |
| GRU_N5 | MOS | 1 | MAE trung vị | -1,050 | [-1,837, -0,436] | 0.00239952 |
| GRU_N5 | MOS | 3 | MAE trung vị | -0,627 | [-1,355, -0,139] | 0.03439312 |
| LGB_N3 | MOS | 3 | RMSE kỳ vọng | -1,701 | [-3,036, -0,615] | 0.00299940 |

[Toàn bộ phép kiểm tra, gồm cả các so sánh chưa đạt tiêu chí](../../reports/gfs_station_final_2026_11_17/paired_bootstrap.csv).
