# Lưu trữ giai đoạn dự báo theo vùng (09–10/2026)

Thư mục này giữ mã, mô hình và hình của giai đoạn đầu, khi nhóm dự báo **mưa trung bình toàn vùng Đà Nẵng** từ dữ liệu lưới (ERA5, Open-Meteo, GSMaP) bằng Bi-LSTM và Informer. Từ 09/11/2026 nhóm chuyển sang dự báo **tại từng trạm Vrain**, nên các tệp ở đây không còn dùng cho kết quả cuối kỳ.

| Mục | Nội dung |
|---|---|
| `models/`, `plots/`, `experiments/` | Checkpoint, biểu đồ huấn luyện và kết quả Informer của mô hình theo vùng |
| `data/` | Script tải ERA5, Open-Meteo, ENSO và dữ liệu mẫu ECMWF của giai đoạn này |
| `run_full_pipeline.py` | Pipeline huấn luyện theo vùng |
| `KE_HOACH_DU_AN.md`, `project_plan_v2.md` | Kế hoạch dự án các giai đoạn trước |
| `requirements_windows.txt`, `requirements_samples.txt` | Môi trường của giai đoạn này |

Các script cũ trong `scripts/` có thể còn trỏ tới đường dẫn gốc (ví dụ `models/`). Muốn chạy lại thì chuyển tệp tương ứng về vị trí cũ.
