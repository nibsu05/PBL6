# Dự báo mưa cực ngắn

## Một lần dự báo gồm những gì?

Một lượt dự báo ở một trạm trả về lượng mưa của Giờ 1, 3 và 6. Nếu phát lúc 11:00, các khoảng tương ứng là **11:00–12:00**, **13:00–14:00** và **16:00–17:00** theo giờ Việt Nam. Mỗi giá trị tính bằng mm trong một giờ.

M5-Vrain dùng 13 số đo liên tiếp để dựng 12 bước gồm lượng mưa, thay đổi lượng mưa và tháng. Mỗi cụm cần đủ chuỗi của các trạm trong cụm. Phạm vi nghiên cứu M5 gồm 56 trạm. Các mô hình và dữ liệu ở vòng 79 trạm là phép thử có tiêu chí lấy mẫu khác.

## Đọc bằng chứng

| Câu hỏi | Nơi đọc |
| --- | --- |
| Vì sao dùng mưa trạm và khí tượng ERA5? | [Mô tả bộ dữ liệu trạm giờ](../reports/station_hourly_era5_2026_11_17/MO_TA_DU_LIEU.md) |
| Chia cụm và attention có đóng góp gì? | [Thiết kế đối chứng và năm lần khởi tạo](../reports/m5_vrain_2026_12_19/README.md#giao-thức-đối-chiếu) |
| Mô hình chỉ dùng Vrain khác bản có ERA5 ra sao? | [So sánh M5-Vrain với M5-E0](../reports/m5_vrain_2026_12_19/README.md#so-sánh-sau-khi-học-lại-đủ-40-lượt) |
| So sánh trước đó trên 79 trạm ra sao? | [Kết quả dự báo giờ của LightGBM, Bi-LSTM và giữ mưa](../reports/station_nowcast_2026_11_24/README.md) |
| Xem M5 trên bản đồ ra sao? | Mở [demo](https://www.dut2315-dubaoluongmua.click/) rồi chọn **Bi-LSTM M5**. Nếu chưa có số ở kỳ đang xem, nút mở lượt M5 đã lưu và ghi rõ giờ phát. |

Đọc cùng chỉ số và tập mẫu. Chẳng hạn, thêm attention tăng CSI 5 mm ở Giờ 1 trong phép so mạng theo cụm, còn lợi ích tại các hạn xa thiếu nhất quán. ERA5 đến trễ theo lịch xuất bản nên mô hình dùng trực tiếp trên demo chỉ cần mưa trạm và lịch.

## Mã và dữ liệu để làm lại

Xem [hướng dẫn tái hiện](../reports/m5_vrain_2026_12_19/README.md#tái-hiện), [mã tạo cụm](../scripts/prepare_regional_5seed.py), [huấn luyện M5-Vrain](../scripts/train_m5_vrain.py) và [suy luận M5-Vrain](../scripts/predict_m5_vrain.py). [Trang dữ liệu](../docs/du-lieu.md) mô tả gói bàn giao có dữ liệu huấn luyện và bản xem nhanh.
