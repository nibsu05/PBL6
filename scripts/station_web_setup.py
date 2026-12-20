"""Prepare the two private web packages or check a new local installation."""

import argparse
from getpass import getpass
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data/operational"
DAILY = DATA / "gfs_training_window_2026_11_18"
HOURLY = DATA / "station_nowcast_2026_11_24"
M5 = DATA / "m5_vrain_2026_12_19"
VRAIN = DATA / "vrain_update_2026_11_16"
DISPLAY = DATA / "station_map_web/hourly/display.json"
GROUPS = VRAIN / "groups_modern_current_private.json"
REPLAY = [
    DATA / "gfs_short_range_closeout_2026_11_24/station_map_private.json",
    DATA / "gfs_short_range_closeout_2026_11_24/past_week_private.json",
    DATA / "station_map_unified_2026_11_24/station_map_hourly_private.json",
    HOURLY / "station_nowcast_replay_private.json",
    DATA / "station_map_areas/wards-48.geojson",
]


def live_files():
    """Only frozen artifacts and the inputs required by the production loaders."""
    yield from (DAILY / "model_freeze.json", DAILY / "training_lock.json",
                DATA / "gfs_temporal_2026_11_17/dataset_private.parquet",
                DATA / "gfs_station_daily_v2_2026_11_10/cohort_private.csv",
                VRAIN / "station_registry_private.csv", HOURLY / "fit_manifest.json",
                HOURLY / "scaler.json", HOURLY / "train_station_coverage.csv",
                M5 / "enabled.json", M5 / "evaluated.json", M5 / "bundle/manifest.json")
    for name in json.loads((DAILY / "model_freeze.json").read_bytes())["artifacts"]:
        path = ROOT / name
        if path.parent == DAILY / "models" and path.suffix == ".joblib":
            yield path
    for n in range(8):
        yield M5 / f"bundle/CL{n:02d}.pt"
    for n in range(1, 7):
        yield HOURLY / f"LightGBM_R_h{n}.txt"
    for feature in ("R", "E0", "E2"):
        for seed in (17, 29, 43):
            yield HOURLY / f"{feature}_seed{seed}.pt"


def check(live=False):
    from demo.station_map_forecast import station_forecasts
    from scripts.prepare_station_map_areas import verify

    for path in REPLAY:
        if not path.is_file():
            raise FileNotFoundError(path.relative_to(ROOT))
    verify(REPLAY[-1].read_bytes())
    forecasts = station_forecasts(False)
    case = next((s for s in forecasts["snapshots"] if s["id"] == "heavy_observed"), None)
    if not case or not all(w["points"] for w in case["windows"]):
        raise ValueError("Thiếu lượt phát lại 07/10/2026")
    print("OK · Phát lại theo giờ và ngày, ranh giới xã/phường.")
    if not live:
        return

    from scripts.run_station_nowcast_hourly import evaluated_m5, read_fit
    from src.gfs_window_live import source_context
    from src.gfs_window_runtime import check_live_freeze
    from scripts.run_gfs_window import predict_frame  # noqa: F401 - exercise inference imports
    from demo.station_map_nowcast import m5_station_ids

    read_fit(HOURLY)
    check_live_freeze()
    registry, _, _ = source_context()
    ids = m5_station_ids()
    if (evaluated_m5() is None or not ids or ids != set(forecasts["shared_stations"])
            or not ids.issubset(set(registry.canonical_id))):
        raise ValueError("Kiểm tra mô hình M5 và danh sách 56 trạm")
    if not json.loads(DISPLAY.read_bytes()).get("enabled"):
        raise ValueError("Chưa bật hiển thị dự báo giờ")
    print("OK · Mô hình giờ, M5-Vrain, mô hình ngày và 56 trạm chung.")
    print("Kiểm tra cục bộ. Chạy tiếp hai lệnh --probe và --job probe để kiểm tra nguồn.")


def pack(output):
    check(live=True)
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError("Chọn thư mục riêng ngoài dự án")
    output.mkdir(parents=True, exist_ok=True)
    packages = {"PBL6_WEB_DATA.zip": REPLAY, "PBL6_WEB_LIVE.zip": list(live_files())}
    if any((output / name).exists() for name in (*packages, "SHA256SUMS.txt")):
        raise FileExistsError("Chọn thư mục mới để tránh ghi đè")
    from src.gfs_window_live import source_context
    _, _, org = source_context()
    hashes = []
    for name, files in packages.items():
        archive = output / name
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as z:
            for path in files:
                if not path.resolve().is_relative_to(DATA.resolve()) or path.is_symlink():
                    raise ValueError("Đường dẫn không hợp lệ")
                z.write(path, path.relative_to(ROOT).as_posix())
            if name == "PBL6_WEB_LIVE.zip":
                # source_context only needs the organization mapping. Omit API responses.
                group = [{"groupOrgUuid": org, "stats": [{"groupId": 29}]}]
                z.writestr(GROUPS.relative_to(ROOT).as_posix(), json.dumps(group))
                z.writestr(DISPLAY.relative_to(ROOT).as_posix(), '{"enabled":true}')
        with archive.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        hashes.append(f"{digest}  {name}")
        print(hashes[-1])
    (output / "SHA256SUMS.txt").write_text("\n".join(hashes) + "\n", encoding="ascii")


def sign_in(remember):
    from src.gfs_window_live import source_context
    from src.vrain_download import _dpapi, atomic_bytes, login, save_session
    from src.vrain_station_hours import fetch_station_inventory

    if sys.platform != "win32" or not sys.stdin.isatty():
        raise RuntimeError("Chạy login trực tiếp trong cửa sổ PowerShell trên Windows")
    user = input("Tài khoản Vrain: ").strip()
    password = getpass("Mật khẩu Vrain: ")
    _, _, org = source_context()
    try:
        with login(user, password) as session:
            groups = fetch_station_inventory(session)
            if not any(group.get("groupOrgUuid") == org and
                       any(str(s.get("groupId")) == "29" for s in group.get("stats", [])) for group in groups):
                raise PermissionError("Nhóm trạm không khớp")
            source_context(groups)
            save_session(session, VRAIN / "session.dpapi")
    except Exception as error:
        raise RuntimeError(f"Chưa xác nhận được phiên và quyền xem trạm ({type(error).__name__})") from None
    account = DAILY / "live/authorized_account.dpapi"
    if remember:
        record = json.dumps({"username": user, "password": password}).encode()
        atomic_bytes(account, _dpapi(record))
    elif account.exists():
        print("Lưu ý · Máy đã có tài khoản tự đăng nhập cũ. Chạy lại với --remember để thay tài khoản đó.")
    print("OK · Đã lưu phiên Vrain cho người dùng Windows hiện tại.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check").add_argument("--live", action="store_true")
    commands.add_parser("pack").add_argument("output", type=Path)
    commands.add_parser("login").add_argument("--remember", action="store_true")
    args = parser.parse_args()
    if args.command == "pack":
        pack(args.output)
    elif args.command == "check":
        check(args.live)
    else:
        sign_in(args.remember)


if __name__ == "__main__":
    main()
