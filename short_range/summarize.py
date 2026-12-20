"""Build report tables from versioned aggregate metrics. No station files required."""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent / "reports"
FINAL = REPORTS / "gfs_station_final_2026_11_17"
WINDOW = REPORTS / "gfs_training_window_2026_11_18"
CLOSE = REPORTS / "gfs_short_range_closeout_2026_11_24"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def number(value):
    return f"{float(value):.3f}".replace(".", ",")


def report(folder, role, expected, title, note):
    point = [r for r in read(folder / "point_metrics.csv") if r["evaluation_set"] == role]
    assert point and all(int(r["n"]) == expected and int(r["stations"]) == 57 for r in point)
    event = [r for r in read(folder / "event_metrics.csv") if r["evaluation_set"] == role
             and r["threshold_mm"] == "50" and r["decision_rule"] == "calibration_selected"]
    result = [f"# {title}", note,
              "## Lượng mưa theo từng cửa sổ 24 giờ",
              "Đơn vị mm. Chấm tại từng trạm rồi lấy trung bình đều giữa 57 trạm. RMSE chấm dự báo kỳ vọng, MAE chấm dự báo trung vị. Cả hai càng nhỏ càng tốt."]
    models = sorted({r["model"] for r in point})
    index = {(r["model"],r["functional"],r["horizon"]): r for r in point}
    assert len(index) == len(point) == len(models)*6
    table = ["| Phương án | RMSE 1 | RMSE 2 | RMSE 3 | MAE 1 | MAE 2 | MAE 3 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for m in models:
        cells = [number(index[m,f,h][key]) for f,key in (("mean","macro_rmse"),("median","macro_mae"))
                 for h in ("1","2","3")]
        table.append("| " + " | ".join([m]+cells) + " |")
    result.extend(["\n".join(table),"## Phát hiện mưa từ 50 mm trong 24 giờ",
                   "Ngưỡng xác suất được chọn trên tập hiệu chỉnh của từng giao thức. Các chỉ số dưới đây gộp cặp trạm và ngày phát. CSI và POD càng cao càng tốt, FAR càng thấp càng tốt. Dấu — biểu thị chỉ số không xác định."])
    table = ["| Phương án | Ngày | CSI | POD | FAR | Báo đúng | Bỏ sót | Báo nhầm |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    assert event
    for row in sorted(event,key=lambda r:(r["model"],r["horizon"])):
        stats = [number(row[k]) if row[k] and row[k].lower()!="nan" else "—" for k in ("micro_csi","micro_pod","micro_far")]
        table.append("| " + " | ".join([row["model"],row["horizon"],*stats,row["hits"],row["misses"],row["false_alarms"]]) + " |")
    result.append("\n".join(table))
    result.append(f"Nguồn [điểm lượng mưa](../../reports/{folder.name}/point_metrics.csv) và [điểm sự kiện](../../reports/{folder.name}/event_metrics.csv).")
    return "\n\n".join(result)+"\n"


def build():
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    specs = [
        ("01_kiem_dinh_2025",FINAL,"test2025_legacy",18723,"Kiểm định 2025 sau khóa mô hình",
         "18.723 mẫu mỗi hạn, nguồn Vrain legacy. Dùng để kiểm tra đặc trưng và kiến trúc sau khi khóa cấu hình. [Hình RMSE](../../reports/gfs_station_final_2026_11_17/rmse_test2025.png)."),
        ("02_hoi_cuu_2026",WINDOW,"retrospective2026_modern",14488,"Hồi cứu 2026 với nguồn Vrain modern",
         "14.488 mẫu mỗi hạn, 280 ngày phát. A và B dùng Tweedie, C và D dùng L2. A và C học hai năm, B và D học bốn năm. [Hình so sánh](../../reports/gfs_training_window_2026_11_18/rmse_factorial.png).")]
    for name, folder, role, n, title, note in specs:
        (out / (name+".md")).write_text(report(folder,role,n,title,note),encoding="utf8")
    passed = read(CLOSE / "doi_chieu_kiem_dinh_2025.csv")
    assert len(passed)==5 and all(r["primary_improvement_supported"]=="True" for r in passed)
    rows = ["# Năm đối chiếu đạt tiêu chí kiểm định 2025", "",
            "Chênh lệch bằng điểm mô hình trừ điểm đối chứng. Giá trị âm nghiêng về mô hình. Khoảng đồng thời 95% dùng 5.000 lần lấy mẫu lại theo khối 14 ngày. Các giá trị p đã hiệu chỉnh Holm.", "",
            "| Mô hình | Đối chứng | Ngày | Chỉ số | Chênh lệch (mm) | Khoảng đồng thời | p Holm |",
            "|---|---|---:|---|---:|---|---:|"]
    for r in passed:
        metric = "RMSE kỳ vọng" if r["metric"]=="mean_rmse" else "MAE trung vị"
        lo, hi = (number(r[f"simultaneous_ci_{k}"]) for k in ("low","high"))
        rows.append(f'| {r["model"]} | {r["reference"]} | {r["horizon"]} | {metric} | {number(r["difference"])} | [{lo}, {hi}] | {r["holm_p"]} |')
    rows.extend(["","[Toàn bộ phép kiểm tra, gồm cả các so sánh chưa đạt tiêu chí](../../reports/gfs_station_final_2026_11_17/paired_bootstrap.csv)."])
    (out / "03_doi_chieu.md").write_text("\n".join(rows)+"\n",encoding="utf8")
    return [s[0] for s in specs]+["03_doi_chieu"]


if __name__ == "__main__":
    print(build())
