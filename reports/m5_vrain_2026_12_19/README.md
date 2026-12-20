# Mưa đo ở các trạm có đủ để dự báo Giờ 1, 3 và 6?

## Thông tin có thể dùng ở giờ phát

Giả sử phát lúc 10h. Tại mỗi trạm, số đo ghi lúc 10h là lượng mưa từ 9h đến 10h. Với 13 số đo liên tiếp kết thúc lúc 10h, ta tính được 12 thay đổi so với giờ liền trước. Mỗi bước của mạng nhận số mm vừa đo, mức thay đổi và tháng theo giờ Việt Nam. Ví dụ, nếu ba số cuối là 0, 2 và 7 mm, thì hai mức thay đổi tương ứng là +2 và +5 mm. Mô hình còn học một mã riêng cho từng trạm trong cụm.

| Đầu ra | Khoảng cần dự đoán khi phát 10h | Nhãn Vrain |
|---|---|---|
| Giờ 1 | 10h–11h | Số đo ghi lúc 11h |
| Giờ 3 | 12h–13h | Số đo ghi lúc 13h |
| Giờ 6 | 15h–16h | Số đo ghi lúc 16h |

Khi học, nhóm biết lượng mưa đã thực sự xảy ra trong ba giờ đích. Khi chạy, mô hình chỉ thấy lịch sử. Ba giá trị được dự báo đồng thời tại từng trạm. Cả hai chiều của Bi-LSTM đều đọc cùng một đoạn quá khứ. Tổng mưa ba giờ hoặc sáu giờ cần nhãn và phép đánh giá khác.

### Tín hiệu có sẵn trong quan trắc

Xét 441.814 mẫu trạm–giờ của 56 trạm trong năm 2025. Có 380.493 mẫu mà trạm đích khô trong giờ vừa qua, tức dưới 0,1 mm. Phân tách theo việc trạm khác trong cùng cụm đã đo được ít nhất 0,1 mm trong giờ đó hay chưa. Bảng ghi số mẫu và tỷ lệ trạm đích có mưa từ 1 mm trong từng giờ đích.

| Điều kiện lúc phát | Mẫu trạm–giờ | Giờ 1 | Giờ 3 | Giờ 6 |
|---|---:|---:|---:|---:|
| Cả cụm khô | 317.638 | 1.566 (0,49%) | 5.027 (1,58%) | 7.459 (2,35%) |
| Trạm đích khô, có trạm khác mưa | 62.855 | 3.630 (5,78%) | 4.969 (7,91%) | 5.271 (8,39%) |

Ở Giờ 1, tỷ lệ ở hàng thứ hai cao gấp 11,7 lần hàng đầu. Tuy vậy, trên 94% mẫu ở hàng thứ hai vẫn dưới 1 mm. Chỉ thấy trạm bên cạnh có mưa mà phát cảnh báo cho tất cả các trạm đích đang khô sẽ gây rất nhiều báo nhầm. Khi cả cụm khô vẫn có 511 trường hợp Giờ 1 đạt ít nhất 5 mm. Mưa tại trạm chỉ biểu hiện khi mưa đã đến mặt đất. Mô hình khó phát hiện những đám mây mới đang phát triển hoặc một vùng mưa chưa chạm vào mạng trạm.

Các tỷ lệ trên mô tả quan trắc. Một đợt mưa có thể tạo nhiều mẫu. Tín hiệu có thể một phần đến từ mùa mưa, địa hình và thời tiết chung. Bảng này không xác định hướng di chuyển của mưa hoặc mức đóng góp riêng của attention.

## Vai trò còn lại của ERA5

M5-E0 dùng 11 biến mỗi bước, gồm ba biến kể trên, nhiệt độ, gió gần mặt đất, độ ẩm, áp suất và chênh lệch của bốn biến khí tượng. [Copernicus](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=overview) nêu độ trễ cập nhật ERA5 sơ bộ khoảng 5 ngày. Bản ghép 28/11 của nhóm có Vrain đến 19h ngày 28/11, trong khi hàng khí tượng đủ cuối cùng kết thúc lúc 7h ngày 23/11. Dùng ERA5 vừa hoàn thiện sau ngày phát để tái hiện một lượt cũ là hồi cứu.

M5-Vrain giữ tám cụm dựa trên khoảng cách và thống kê ERA5 lịch sử 2021–2022. Sáu biến để lập cụm là nhiệt độ, độ ẩm tương đối, áp suất, CAPE, hơi nước toàn cột và độ ẩm riêng 850 hPa. Danh sách trạm đã được cố định. Việc chọn mẫu so sánh vẫn yêu cầu đủ dữ liệu khí tượng lịch sử theo giao thức cũ. Mô hình mới được huấn luyện lại với ba biến động theo thời gian, không cần tải ERA5 lúc chạy. Không chèn số 0 thay tám biến vào trọng số cũ.

### Từ một cụm tới dự báo tại từng trạm

1. Mỗi cụm có một mạng riêng. Mỗi trạm đi qua cùng bộ mã hóa Bi-LSTM một lớp, 128 nút mỗi chiều. Đầu ra của bộ mã hóa có 256 phần tử cho từng trạm.
2. Attention học cách kết hợp các trạm trong cụm, bao gồm chính trạm đích. Đóng góp của từng trạm có thể thay đổi theo chuỗi mưa đầu vào. Không có véc-tơ gió hay quỹ đạo của mây trong đầu vào trực tiếp.
3. Mạng ghép 256 phần tử của trạm đích, 32 phần tử tổng hợp từ cả cụm và 16 phần tử nhận diện trạm. Lớp ẩn 32 nút và đầu ra Softplus cho ba lượng mưa không âm. Hàm mất mát Tweedie có p = 1,2. CSI được tính sau khi dự đoán, với ngưỡng cố định.
4. Lấy trung bình dự báo theo mm của năm seed 7, 17, 29, 42, 2024. Tám cụm nhân năm seed thành 40 lượt huấn luyện. Huấn luyện trên 2021–2022, chọn epoch theo 2023. Các năm 2024 và 2025 đã được nhóm xem ở những thí nghiệm trước nên phần so sánh mới là hồi cứu.

## Giao thức đối chiếu

So M5-Vrain với M5-E0 trên cùng trạm, thời điểm và nhãn để đo tác động của việc bỏ khí tượng trực tiếp. M5-E0 và M4-E0 là cặp phù hợp để kiểm tra attention khi giữ các cụm. LightGBM R dùng 24 giờ tại trạm và SG còn khai thác trạm khác trong mạng 79 trạm. So với R và SG là so giải pháp trọn vẹn. Chênh lệch đó còn phụ thuộc cửa sổ, tập trạm, kiến trúc và hàm mất mát.

Chấm trên 416.485 mẫu chung năm 2024 và 440.035 mẫu năm 2025. CSI cho sự kiện mưa ≥1 hoặc ≥5 mm trong một giờ bằng số báo đúng chia cho tổng số báo đúng, báo nhầm và bỏ sót. Bảng giữ riêng tỷ lệ phát hiện (POD), tỷ lệ báo nhầm trong số lần báo (FAR), RMSE và MAE. Các khoảng 95% chênh lệch CSI dùng 5.000 lần lấy lại khối 7 và 14 ngày liên tiếp, gộp tất cả trạm trong ngày. Khoảng này xét từng phép so riêng và không điều chỉnh cho việc đã xem nhiều cấu hình.

### So sánh nào trả lời được câu hỏi nào?

| Cặp | Giữ chung | Điều thay đổi và phạm vi diễn giải |
|---|---|---|
| M3 với M2 | E0, một mạng chung, cùng mã trạm | Bi-LSTM thay Bi-GRU |
| M4 với M3 | E0, Bi-LSTM, từng dự báo chỉ đọc chuỗi trạm đích | Một mạng mỗi cụm thay một mạng toàn vùng. Số mẫu và số bộ tham số của mỗi mạng cũng thay đổi |
| M5 với M4 | E0, cùng 8 cụm và Bi-LSTM | Thêm attention và quyền đọc tín hiệu trạm khác. Đầu dự đoán có thêm tham số. Không tách được riêng vai trò của cách tính trọng số nếu thiếu một đối chứng như lấy trung bình trạm cùng cụm |
| M6 với M5 | Mạng theo cụm có attention | Thêm hai thành phần gió 850 hPa vào E0 |
| M5-E0 với M5-Vrain | Cùng cụm, trạm, giờ, đích, 12 bước, Tweedie và năm seed | Đo giá trị bổ sung của tám biến khí tượng trực tiếp trong họ M5. Lớp nhận đầu vào chuyển từ 11 sang 3 biến, trọng số được học lại. Hai lần huấn luyện dùng cùng siêu tham số Adam nhưng bản Vrain dùng tùy chọn fused |
| M5-Vrain với M4-Vrain | Cần cùng dữ liệu ba biến và cùng cụm | Cần thêm M4-Vrain nếu muốn kết luận về lợi ích của việc trao đổi thông tin khi chỉ có mưa và tháng. M4-E0 không thay thế được đối chứng này |

### Kết quả gốc có E0

Chỉ số chính ghi trong giao thức trước khi chạy là chênh lệch RMSE Giờ 3 giữa M5 và M4. Năm 2025, M5 giảm 0,0091 mm, khoảng 95% khối 14 ngày của M5 trừ M4 là [−0,0171, −0,0025] mm. Mức thay đổi nhỏ. Phân tích CSI ở ngưỡng 5 mm bổ sung góc nhìn về phát hiện mưa mạnh.

| Hạn năm 2025 | M4-E0 | M5-E0 | CSI của M5 trừ M4 | Khoảng 95% khối 14 ngày | Số seed có điểm cao hơn |
|---|---:|---:|---:|---|---:|
| Giờ 1 | 0,3414 | 0,3592 | +0,0178 | [+0,0095, +0,0253] | 5/5 |
| Giờ 3 | 0,2473 | 0,2551 | +0,0078 | [−0,0023, +0,0180] | 4/5 |
| Giờ 6 | 0,1766 | 0,1740 | −0,0027 | [−0,0085, +0,0055] | 2/5 |

Năm 2024, chênh lệch CSI Giờ 1 đạt +0,0110, khoảng 95% khối 14 ngày [+0,0020, +0,0179]. Cả hai năm cho thấy tín hiệu rõ nhất ở Giờ 1. Riêng năm 2025, M4 còn kém M3 ở Giờ 1 khoảng 0,0084 điểm. Kết quả này khuyến khích trao đổi thông tin qua attention trong cụm với E0, chưa chứng minh riêng phân cụm giúp dự báo tốt hơn. Năm seed lặp huấn luyện trên cùng thời tiết nên không tương đương năm năm kiểm chứng độc lập. Chạy `scripts/compare_m5_features.py` để tạo bảng `regional_csi_contrasts.csv` với từng cặp và cả hai ngưỡng.

## So sánh sau khi học lại đủ 40 lượt

Trên cùng 440.035 mẫu năm 2025, mỗi ô ghi CSI ở ngưỡng 5 mm, tiếp theo là RMSE theo mm. CSI càng cao càng tốt, RMSE càng thấp càng tốt.

| Cấu hình | Giờ 1 | Giờ 3 | Giờ 6 |
|---|---|---|---|
| LightGBM R | 0,3477 / 2,0823 | 0,2091 / 2,3360 | 0,0836 / 2,4692 |
| LightGBM SG | 0,3738 / 2,0106 | 0,2328 / 2,3092 | 0,1594 / 2,4461 |
| M5-E0 | 0,3592 / 2,0852 | 0,2551 / 2,3067 | 0,1740 / 2,4218 |
| M5-Vrain | 0,3539 / 2,0786 | 0,2415 / 2,3230 | 0,1639 / 2,4483 |

Ở Giờ 3, chênh lệch CSI của M5-Vrain trừ M5-E0 là −0,0136, khoảng 95% theo khối 14 ngày [−0,0208, −0,0043]. Ở Giờ 1 và 6, khoảng còn chứa 0. Vì thế, chưa thể coi ba biến trực tiếp tương đương E0. Việc chạy đủ năm seed chỉ cho biết mức nhạy với khởi tạo trong giao thức này.

Phát lại 179 lượt lưu trước 19/12 bằng chính dữ liệu nhận lúc phát, 9.574/10.024 cặp trạm và giờ có đầu vào hợp lệ. Trong 9.563 cặp đủ nhãn, CSI của M5-Vrain tại ngưỡng 5 mm đạt 0,2593 / 0,1343 / 0,0519, còn R đạt 0,2022 / 0,0893 / 0,0234. RMSE của M5-Vrain thấp hơn R ở Giờ 1 nhưng cao hơn ở Giờ 3 và 6. Đây là phép phát lại. M5-Vrain chỉ xuất hiện ở lớp thử nghiệm với thời điểm ghi riêng khi thực sự chạy kịp hạn. LightGBM R vẫn giữ đủ sáu giờ cho thông báo.

## Đối chiếu với nhánh ngày

Mục tiêu ngày là ba tổng mưa 24 giờ liên tiếp tính từ 19h. LightGBM B dùng nhóm 26 biến N3, gồm thông tin dự báo GFS đã có trước giờ phát, lịch sử mưa trạm và đặc trưng của trạm. Nhóm dùng GFS gốc làm đối chứng trên bản đồ để người xem thấy tác động của hiệu chỉnh tại trạm. [Báo cáo ngắn hạn](../gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md) tách riêng kiểm định 2025, hồi cứu 2026 và các giới hạn của phép so. Nếu bổ sung khí tượng cho nhánh giờ, cần huấn luyện lại bằng nguồn có lịch phát và thời điểm nhận kiểm chứng được.

## Tái hiện

Chạy tại thư mục gốc trên máy đã có gói riêng của thí nghiệm vùng năm seed, LightGBM R, dự báo SG và các đầu vào lượt giờ đã lưu.

```powershell
.venv\Scripts\python.exe -B -X utf8 scripts/compare_m5_features.py
.venv\Scripts\python.exe -B -X utf8 -u scripts/train_m5_vrain.py
.venv\Scripts\python.exe -B -X utf8 -u scripts/evaluate_m5_vrain.py
.venv\Scripts\python.exe -B -X utf8 -m unittest tests.test_m5_vrain tests.test_station_nowcast_live tests.test_station_map_forecast tests.test_station_map_update
```

Trọng số, danh sách trạm và dự báo chi tiết nằm dưới `data/operational/m5_vrain_2026_12_19/`. Bản dùng trên web chỉ nhận bộ trọng số có mã kiểm tra khớp kết quả đã chấm và đã được bật trên máy. Lệnh huấn luyện và chấm không tự xuất bản dự báo.
