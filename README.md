# PBL6 · Dự báo lượng mưa tại Đà Nẵng

Đồ án xây dựng và kiểm chứng dự báo lượng mưa tại trạm cho hai khoảng thời gian. Lượng mưa đo tại trạm Vrain là giá trị đối chiếu của cả hai bài toán.

[**Mở demo**](https://www.dut2315-dubaoluongmua.click/) · [Cực ngắn](nowcast/README.md) · [Ngắn hạn](short_range/README.md) · [Dữ liệu và cách đối chiếu](docs/du-lieu.md)

| Bài toán | Đầu ra | Phương pháp và nguồn dữ liệu |
| --- | --- | --- |
| Cực ngắn | Lượng mưa của từng giờ đích ở hạn 1, 3 và 6 giờ | Bi-LSTM M5-Vrain dùng lịch sử mưa và thông tin trong cùng cụm trạm. ERA5 được dùng trong thí nghiệm hồi cứu. LightGBM R làm đối chứng và cấp sáu hạn cho thông báo tự động. |
| Ngắn hạn | Ba tổng mưa 24 giờ tại từng trạm, phát lúc 19:00 | LightGBM B hiệu chỉnh dự báo GFS bằng lịch sử Vrain, khí tượng, vị trí và địa hình. Demo cũng cho xem lượng mưa GFS gốc. |

## Đọc theo mục đích

- **Xem kết quả nghiên cứu.** Phần [cực ngắn](nowcast/README.md) trình bày các phép so cùng mẫu và thí nghiệm năm lần khởi tạo. Phần [ngắn hạn](short_range/README.md) tách kiểm định năm 2025, hồi cứu năm 2026 và các lượt phát thật.
- **Chạy và thử giao diện.** Xem [hướng dẫn chạy bản phát lại](demo/station_map/README.md#chạy-bản-phát-lại-trên-máy-khác). Bản đồ có kỳ dự báo, thực đo đã lưu, lựa chọn mô hình và chế độ điện thoại.
- **Kiểm tra dữ liệu.** [Hướng dẫn dữ liệu](docs/du-lieu.md) ghi phạm vi trạm, mốc tích lũy, các gói riêng theo giờ và ngày trên Drive cùng cách kiểm tra SHA-256.
- **Đọc các thiết kế trước.** [Tổng hợp hệ thống](reports/station_forecast_unified_2026_11_24/BAO_CAO_CHI_TIET.md) mô tả bản đồ hai nhánh. [Sơ đồ hệ thống](reports/danang_system_2026_11_24/THIET_KE_HE_THONG.md) giải thích nguồn, mô hình và giao diện.

## Sửa web cùng nhóm

Dùng nhánh `web/local` làm cơ sở cho nhánh sửa riêng. Khi hoàn thành, gửi pull request về `web/local` để người vận hành kiểm tra trước khi đưa lên máy chạy demo.

```powershell
git fetch origin
git switch -c feature/ten-phan-can-sua origin/web/local
```

Mã giao diện nằm trong [demo/station_map](demo/station_map), máy chủ ở [demo/station_map.py](demo/station_map.py), các tác vụ thu dữ liệu và chạy mô hình ở [scripts](scripts), và các kiểm tra ở [tests](tests). Xem [cách vận hành qua tên miền](demo/station_map/REMOTE.md) khi cần triển khai.
