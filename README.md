# Dự báo lượng mưa cực ngắn và ngắn hạn tại khu vực Đà Nẵng

PBL6: Dự án chuyên ngành KHDL & TTNT - Trường Đại học Bách khoa – Đại học Đà Nẵng.

Nhóm dự báo **lượng mưa tại từng trạm đo mưa Vrain** ở Đà Nẵng, theo hai khoảng thời gian, và đưa kết quả lên một website tự động hóa quy trình cho người dùng sử dụng.

Website demo dùng ngay: **[Link](https://www.dut2315-dubaoluongmua.click/)** 

Dataset (Google Drive): **[Link](https://drive.google.com/drive/folders/1pWcy6DE9eXK2ieXySHlvoLALMXC47O68?usp=sharing)**

---

## Kết quả của dự án

| | Cực ngắn | Ngắn hạn |
|---|---|---|
| **Câu hỏi** | 1, 3 và 6 giờ tới trạm này mưa bao nhiêu mm? | Ngày mai, ngày kia và ngày thứ ba trạm này mưa bao nhiêu mm? |
| **Phát dự báo** | Mỗi giờ | Mỗi ngày lúc 19:00 |
| **Đầu vào** | Mưa vừa đo tại trạm và các trạm lân cận | Dự báo thời tiết GFS (NOAA), mưa đã đo, vị trí và địa hình |
| **Mô hình** | Bi-LSTM theo cụm trạm + attention (M5); LightGBM R chạy trên web | LightGBM hiệu chỉnh GFS (phương án B) |
| **So với** | Giữ nguyên mưa vừa đo, Bi-GRU, Bi-LSTM chung | GFS gốc, MOS (hồi quy thống kê), GRU |

**Website** hiển thị bản đồ mưa theo xã/phường, lịch dự báo theo giờ và theo ngày, chi tiết tại từng trạm. Ngoài ra có thể cài được lên điện thoại như một ứng dụng và gửi thông báo khi sắp có mưa hoặc mưa lớn tại địa điểm cụ thể mong muốn. Trang quản trị cho thành viên theo dõi nguồn dữ liệu, đối chiếu dự báo với thực đo và gửi cảnh báo theo xã/phường.

## Kết quả chính

- **Ngắn hạn, kiểm định năm 2025** (mô hình và mã chấm được khóa trước khi mở dữ liệu): thêm khí tượng GFS giảm sai số Ngày 2 và Ngày 3 khoảng 0,83 mm. Ở Ngày 3, LightGBM có RMSE 30,6 mm, so với 33,8 mm của GFS và 32,3 mm của MOS.
- **Ngắn hạn, hồi cứu năm 2026:** phương án B giảm RMSE **23,3% / 11,5% / 18,8%** so với GFS cho Ngày 1 / 2 / 3.
- **Ngắn hạn, sáu lượt phát thật** (30/11–09/12/2026): B có sai số thấp hơn GFS ở Ngày 1 và Ngày 3, cao hơn ở Ngày 2. Số lượt còn ít.
- **Cực ngắn:** chỉ chia cụm trạm thì không giúp. Cho các trạm trong cụm trao đổi thông tin bằng attention (M5) thì giảm sai số ở Giờ 1 và Giờ 3, nhất quán qua 5 lần huấn luyện và 2 năm đánh giá. Hàm mất mát Tweedie bắt mưa ≥5 mm/giờ tốt hơn MSE.
- **Giới hạn:** mưa lớn vẫn khó. Ở Ngày 3, 58% cảnh báo mưa ≥50 mm là báo nhầm. Ở Giờ 6, CSI mưa ≥5 mm chỉ 0,08–0,17.

Chi tiết từng phần: [ngắn hạn](short_range/README.md) · [cực ngắn](nowcast/README.md).

## Dataset

Dataset nằm trong thư mục Drive **[PBL6 – Dataset nhóm 3](https://drive.google.com/drive/folders/1pWcy6DE9eXK2ieXySHlvoLALMXC47O68?usp=sharing)**, gồm cùng một danh sách 56 trạm cho cả hai nhánh.

| Tệp | Dung lượng | Mỗi dòng là | Nội dung chính |
|---|---|---|---|
| `Hourly_56_Stations.parquet` | ~215 MB | Một trạm × một giờ | Mưa giờ Vrain đã kiểm tra chất lượng, khí tượng ERA5 (nhiệt độ, độ ẩm, áp suất, gió), nhãn mưa Giờ 1 / 3 / 6 |
| `Daily_56_Stations.parquet` | ~12 MB | Một trạm × một mốc phát 19:00 × một hạn | Mưa GFS dự báo, khí tượng GFS, mưa 7 ngày trước, địa hình, nhãn mưa 24 giờ |
| `Từ điển dữ liệu theo giờ` / `theo ngày` | | | Tên cột, đơn vị và giải thích |

**Hai quy ước cần nhớ khi đọc dữ liệu:**

1. **Mốc giờ là cuối khoảng đo.** Số đo lúc 10:00 là lượng mưa từ 09:00 đến 10:00 giờ Việt Nam.
2. **Ngày mưa tính từ 19:00 đến 19:00**, không phải 0h–24h. Ngày 1 là 19:00 hôm nay đến 19:00 ngày mai.

Ô trống là **thiếu số đo**, không phải "không mưa". Cột `split` cho biết mẫu thuộc tập huấn luyện, hiệu chỉnh hay đánh giá.

```python
import pandas as pd

hourly = pd.read_parquet("Hourly_56_Stations.parquet")
daily = pd.read_parquet("Daily_56_Stations.parquet")

# Cực ngắn: mưa vừa đo và nhãn 1, 3, 6 giờ tới
print(hourly[["station_id", "period_end_vn", "rain_mm", "y_h1_mm", "y_h3_mm", "y_h6_mm"]].head())

# Ngắn hạn: mưa GFS dự báo so với mưa thực đo, theo từng hạn
print(daily.groupby("horizon")[["gfs_rain_mm", "y_mm"]].mean())
```

## Hướng dẫn sử dụng

### 1. Xem demo, không cần cài gì

Mở **https://www.dut2315-dubaoluongmua.click/**.

- Bấm **Lịch dự báo** ở góc dưới để chọn Giờ 1, 3, 6 hoặc Ngày mai, Ngày kia.
- Bấm vào một xã/phường để xem lượng mưa dự kiến. **Nơi có mưa** liệt kê các khu vực có mưa.
- Nút **Bi-LSTM M5** chuyển sang mô hình cực ngắn thử nghiệm.
- Trên điện thoại, chọn "Thêm vào màn hình chính" để cài như ứng dụng và bật thông báo mưa.

### 2. Đọc kết quả nghiên cứu

| Muốn xem | Mở |
|---|---|
| Tổng hợp nhánh ngắn hạn, có bảng và hình | [short_range/README.md](short_range/README.md) và [notebook tổng hợp](short_range/notebooks/01_Tong_hop_ngan_han.ipynb) |
| Tổng hợp nhánh cực ngắn | [nowcast/README.md](nowcast/README.md) |
| So sánh M5 có ERA5 và M5-Vrain chỉ dùng mưa trạm | [reports/m5_vrain_2026_12_19](reports/m5_vrain_2026_12_19/README.md) |
| Thiết kế hệ thống và sơ đồ | [reports/danang_system_2026_11_24](reports/danang_system_2026_11_24/THIET_KE_HE_THONG.md) |
| Danh mục toàn bộ báo cáo thí nghiệm | [reports/README.md](reports/README.md) |

### 3. Chạy lại bảng kết quả ngắn hạn

Chỉ cần Python 3, không cần cài thư viện, GPU hay dữ liệu riêng. Lệnh đọc các bảng chỉ số tổng hợp đã lưu trong `reports/` và tạo lại các bảng trong `short_range/results/`.

```bash
git clone https://github.com/nibsu05/PBL6.git
cd PBL6
python short_range/summarize.py
```

Muốn huấn luyện lại mô hình thì cài thư viện bằng `pip install -r requirements.txt` và tải dataset ở trên.

### 4. Chạy website trên máy

Website cần gói dữ liệu phát lại `PBL6_WEB_DATA.zip` mà nhóm chia sẻ riêng, vì gói này có tọa độ trạm. Làm theo [hướng dẫn chạy bản phát lại](demo/station_map/README.md#chạy-bản-phát-lại-trên-máy-khác), rồi mở `http://127.0.0.1:8766/`.

## Cấu trúc thư mục

```text
PBL6/
├── short_range/     Tổng hợp nhánh ngắn hạn: README, notebook, bảng kết quả
├── nowcast/         Tổng hợp nhánh cực ngắn
├── notebooks/       Notebook Bi-LSTM
├── demo/            Website: máy chủ Python (station_map.py) và giao diện (station_map/)
├── src/             Mã dùng chung: đọc dữ liệu, mô hình, chấm điểm
├── scripts/         Lệnh thu thập dữ liệu, huấn luyện, đánh giá, chạy theo lịch
├── tests/           Kiểm thử đơn vị
├── reports/         Giao thức, kết quả và báo cáo của từng thí nghiệm (xem reports/README.md)
├── docs/            Quy ước dữ liệu và thời gian
└── requirements.txt
```

Dữ liệu gốc, mô hình đã huấn luyện, dự báo từng lượt và tọa độ trạm không đưa lên GitHub.

## Nguồn dữ liệu

- **Vrain**: lượng mưa đo tại trạm, dùng làm đầu vào và làm nhãn đối chiếu.
- **GFS** (NOAA): dự báo thời tiết số, chu kỳ 00 UTC, dùng cho nhánh ngắn hạn.
- **ERA5** (Copernicus): khí tượng tái phân tích theo giờ, dùng trong thí nghiệm hồi cứu của nhánh cực ngắn.
- **Ranh giới xã/phường**: tinhthanhpho.com, giấy phép CC BY 4.0.

## Nhóm thực hiện

| Thành viên | Phụ trách |
|---|---|
| Nguyễn Phước Thịnh | Nhánh ngắn hạn (LightGBM hiệu chỉnh GFS), giao diện điện thoại và thông báo |
| Trần Nguyễn Duy Tân | Nhánh cực ngắn (Bi-LSTM theo cụm + attention) |
| Lê Bá Bảo Thái | Website, hệ thống vận hành tự động |

Thành viên sửa website: tạo nhánh riêng từ `web/local` và gửi pull request về `web/local` để kiểm tra trước khi đưa lên máy chạy demo. Xem [cách vận hành qua tên miền](demo/station_map/REMOTE.md).
