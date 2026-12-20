# Dữ liệu dùng trong báo cáo PBL6

Giảng viên và thành viên được cấp quyền có thể xem hai gói nguồn nghiên cứu và một gói đối chiếu 56 trạm trên Drive của nhóm. Mỗi gói có hướng dẫn đọc, từ điển cột và mã SHA-256. Mở CSV xem nhanh để đọc ví dụ. Tải ZIP về để sử dụng bảng Parquet.

| Gói | Phạm vi |
| --- | --- |
| Cực ngắn theo giờ | Bảng ghép Vrain–ERA5 của 86 trạm, 4.454.112 dòng. Kèm tám gói đầu vào Bi-LSTM theo cụm của 56 trạm. |
| Ngắn hạn theo ngày | Bảng Vrain–GFS của 57 trạm, 323.466 dòng trạm, mốc phát và hạn. Kèm bảng đối chiếu kiểm định và hồi cứu. |
| Đồng bộ 56 trạm | Hai bảng theo giờ và theo ngày dùng cùng danh sách trạm. Gói dùng để đọc và đối chiếu giữa hai nhánh. Các thí nghiệm trong báo cáo giữ tập mẫu theo từng giao thức. |

## Nguồn và quy ước

- **Vrain** đo lượng mưa tại trạm. Mốc 10:00 là tổng lượng mưa từ 09:00 đến 10:00 giờ Việt Nam. Giá trị thiếu được giữ trống.
- **ERA5** bổ sung trạng thái khí quyển theo giờ cho nghiên cứu hồi cứu. Xem [thiết kế bảng trạm giờ](../reports/station_hourly_era5_2026_11_17/MO_TA_DU_LIEU.md).
- **GFS** cung cấp bản dự báo thời tiết dùng cho các kỳ 24 giờ từ 19:00 đến 19:00. Xem [quy trình nhánh ngày](../short_range/README.md).
- [Phần nghiệp vụ demo](../demo/station_map/README.md) phân biệt lượt phát trước kỳ đích, bản tính bù và phát lại lịch sử.

Đọc trước tệp hướng dẫn đi kèm ZIP để biết đường dẫn và cột đầu vào được chọn. Gói ZIP bàn giao có thể kiểm tra bằng `verify_sha256.py`. Kho nguồn cũ dạng `pbl6_data_v2_*.tar` dùng quy trình riêng trong [scripts/package_data.py](../scripts/package_data.py). Dữ liệu trạm, vị trí và trọng số được chia sẻ qua kênh nội bộ được cấp quyền.
