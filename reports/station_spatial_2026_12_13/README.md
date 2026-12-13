# Phân tích không gian giữa các trạm — 13/12/2026

Phần này đáp ứng hai góp ý của thầy ngày 25/11:

1. Trực quan hóa hiệp phương sai/tương quan giữa các trạm và khoảng cách giữa các điểm trạm.
2. Kiểm tra quy tắc: các trạm trong cùng một cụm không lệch nhau quá 20% về khí hậu mưa.

Tái tạo kết quả:

```bash
.venv/bin/python -X utf8 scripts/station_spatial_analysis.py
```

Script đọc bộ giờ cập nhật `PBL6_TRAM_GIO_ERA5_CAP_NHAT_2026_11_28.parquet` (tệp private, không có trong Git).

## Dữ liệu dùng

- **Chỉ dùng phần train 2021–2022**, không đọc 2023–2026, để kết quả không phụ thuộc vào các năm dùng để đánh giá.
- **Mưa ngày** là tổng 24 giờ từ 19h hôm trước đến 19h, giống nhãn của nhánh ngắn hạn. Chỉ giữ ngày có đủ 24 giờ quan trắc.
- **Tập trạm** gồm các trạm có ít nhất 365 ngày đủ và ít nhất 30 ngày mưa ≥1 mm. Kết quả là 57 trạm, đúng tập của nhánh ngày, tạo 1.596 cặp trạm.
- **Khoảng cách** là khoảng cách đường tròn lớn giữa hai tọa độ. Khoảng cách từ mỗi trạm đến trạm gần nhất có trung vị 5,3 km.
- **Không công bố mã trạm hay tọa độ.** Thứ tự trạm trong ma trận chỉ là thứ tự sắp theo mức giống nhau. Bảng trạm → cụm nằm ở `data/operational/station_spatial_2026_12_13/`, ngoài Git.

## Kết quả 1 — tương quan giảm theo khoảng cách

| Khoảng cách | Số cặp | Tương quan mưa ngày (trung vị) | Tương quan mưa giờ (trung vị) |
|---|---:|---:|---:|
| 0–5 km | 21 | 0,966 | 0,851 |
| 5–10 km | 75 | 0,927 | 0,747 |
| 10–15 km | 108 | 0,890 | 0,638 |
| 15–20 km | 124 | 0,862 | 0,553 |
| 20–30 km | 234 | 0,830 | 0,458 |
| 30–40 km | 232 | 0,786 | 0,358 |
| 40–60 km | 406 | 0,736 | 0,302 |
| 60–100 km | 391 | 0,661 | 0,244 |

Cách đọc:

- **Mưa ngày** của các trạm giống nhau trên cả vùng: hai trạm cách nhau 60–100 km vẫn có tương quan khoảng 0,66. Hàm mũ r(d) = r0·exp(−d/L) cho L ≈ 206 km.
- **Mưa giờ** mất tương quan nhanh hơn nhiều: còn khoảng 0,55 ở 15–20 km và 0,30 ở 40–60 km. Hàm mũ cho L ≈ 67 km. Đường trung vị giảm dốc hơn hàm mũ trong 20 km đầu, nên L chỉ là con số tóm tắt.
- **Ý nghĩa cho mô hình:** thông tin trạm lân cận có ích nhất cho dự báo 1–6 giờ, và chủ yếu đến từ trạm trong bán kính khoảng 20 km. Với tổng 24 giờ, các trạm gần như cùng biến thiên, nên phần khác nhau giữa các trạm chủ yếu nằm ở **lượng** mưa (khí hậu địa phương) chứ không ở ngày có mưa hay không.

Hình:

- `01_ma_tran_tuong_quan_hiep_phuong_sai.png`: ma trận tương quan và hiệp phương sai mưa ngày. Hiệp phương sai lớn ở vài trạm vì các trạm đó mưa nhiều hơn, tức phương sai lớn hơn; nên đọc tương quan khi so mức giống nhau.
- `02_tuong_quan_theo_khoang_cach.png`: mỗi điểm là một cặp trạm, đường xanh là trung vị theo khoảng, đường đỏ là hàm mũ.

## Kết quả 2 — kiểm tra quy tắc 20% trong cụm

**Định nghĩa đã dùng.** Một trạm vi phạm nếu một trong hai đại lượng lệch quá 20% so với trung bình cụm của nó:

- lượng mưa năm (mm/năm);
- tỷ lệ ngày mưa ≥1 mm.

Hai đại lượng tính trên 2021–2022. Lượng mưa năm của 57 trạm trải từ 2.152 đến 6.895 mm/năm; tỷ lệ ngày mưa từ 0,242 đến 0,548.

Thử hai cách phân cụm:

- **Chỉ theo vị trí:** KMeans trên tọa độ (km).
- **Vị trí + mưa:** phân cụm Ward trên tọa độ, log lượng mưa năm và tỷ lệ ngày mưa, mỗi biến đã chuẩn hóa.

| Cách phân cụm | Số cụm | Trạm vượt 20% | Lệch lớn nhất |
|---|---:|---:|---:|
| Chỉ theo vị trí | 8 | 13/57 | 50,6% |
| Chỉ theo vị trí | 9 | 14/57 | 50,6% |
| Vị trí + mưa | 8 | 1/57 | 25,3% |
| Vị trí + mưa | 9 | 1/57 | 25,3% |
| Vị trí + mưa | 13 | 0/57 | 17,6% |

Cách đọc:

- **Gom cụm chỉ theo vị trí không đạt quy tắc 20%.** Với 8 cụm, 13 trạm lệch quá 20%, nặng nhất 50,6%. Nguyên nhân là trạm gần nhau vẫn có thể chênh lượng mưa năm rất nhiều, ví dụ trạm núi và trạm đồng bằng.
- **Đưa khí hậu mưa vào phân cụm giảm còn 1 trạm** ở cả 8 và 9 cụm.
- **Số cụm nhỏ nhất đạt quy tắc là 13**, trong đó 2 cụm chỉ có một trạm.
- `03_kiem_tra_cum_20_phan_tram.png` vẽ trạm lệch nhiều nhất của từng cụm cho ba cấu hình chính. Bảng chi tiết từng cụm nằm trong `cluster_check_*.csv`.

## Giới hạn

- **Chưa phải cụm của nhóm.** Đây không phải kiểm tra lại đúng cụm CL00–CL08 trên slide của nhánh Bi-LSTM, vì chưa có bảng phân cụm và cách phân cụm gốc. Hai cách trên là hai phương án tham chiếu. Khi có bảng trạm → cụm của nhóm, có thể đưa vào hàm `cluster_check` để kiểm tra cùng tiêu chí.
- **Tiêu chí "khí tượng lệch không quá 20%" được hiểu theo khí hậu mưa.** Có thể thêm nhiệt độ, độ ẩm, gió từ ERA5 nếu thầy muốn hiểu rộng hơn.
- **Hai năm 2021–2022 là ngắn.** Lượng mưa năm của một trạm có thể khác ở các năm sau.
- **Tương quan Pearson trên mưa bị chi phối bởi ngày mưa lớn.** Kết quả mô tả mức đồng biến thiên, chưa chứng minh cơ chế vật lý.
