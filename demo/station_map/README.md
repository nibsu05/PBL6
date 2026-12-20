# Web dự báo mưa tại trạm

[Phát lại](#phat-lai) · [Dự báo mới](#van-hanh) · [Cài lịch](#lich-chay) · [Đóng gói](#dong-goi)

<a id="chạy-bản-phát-lại-trên-máy-khác"></a>
<a id="phat-lai"></a>

## 1. Mở bản phát lại trên máy khác

Dùng Windows 64 bit, Git và Python 3.12. Mở PowerShell. Đặt `PBL6_WEB_DATA.zip` do nhóm cung cấp vào **Downloads**. Nếu muốn dự báo mới, tải thêm `PBL6_WEB_LIVE.zip`. Hai gói đều là dữ liệu riêng. Chỉ dùng tệp từ nhóm và đối chiếu mã SHA-256 do người gửi cung cấp trước khi giải nén hoặc nạp mô hình.

```powershell
$downloads = Join-Path $env:USERPROFILE 'Downloads'
Get-FileHash "$downloads\PBL6_WEB_DATA.zip" -Algorithm SHA256
git clone https://github.com/nibsu05/PBL6.git
Set-Location PBL6
if (-not (Test-Path .\scripts\station_web_setup.py)) { git switch web/local }
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r demo/station_map/requirements.txt
tar.exe -x -k -f "$downloads\PBL6_WEB_DATA.zip"
.\.venv\Scripts\python.exe -X utf8 scripts/prepare_station_map_areas.py --source data/operational/station_map_areas/wards-48.geojson
.\.venv\Scripts\python.exe -X utf8 scripts/station_web_setup.py check
.\.venv\Scripts\python.exe -X utf8 demo/station_map.py --port 8766
```

Lệnh trên ưu tiên nhánh mặc định và chuyển sang `web/local` nếu bản cập nhật chưa được gộp. Nếu đã có mã nguồn, dùng bản có `scripts/station_web_setup.py`. Chạy lệnh trong thư mục gốc chứa `demo`, `scripts` và `requirements.txt`. Nếu máy không có lệnh `py`, dùng đường dẫn tới Python 3.12 để tạo `.venv`. Giải nén mỗi gói một lần vào bản sao mới. Tùy chọn `-k` giữ tệp cũ nếu có trùng tên.

Sau khi máy chủ báo địa chỉ cục bộ, **kiểm tra kết quả** bằng cách mở [trận mưa ngày 07/10/2026](http://127.0.0.1:8766/?issue=heavy_observed&lead=h1). Chuyển từ Giờ 1 sang Ngày 1. Cả hai phải có số liệu và nhãn phát lại. Nếu chỉ có gói này, [trang hiện tại](http://127.0.0.1:8766/) có thể trống vì chưa có lượt mới. Cần mạng để tải bản đồ nền.

Gói phát lại chứa 5 tệp. Hai tệp lưu dự báo ngày, hai tệp lưu dự báo giờ và một tệp chứa ranh giới xã/phường. Lịch sử dùng danh sách chung của phiên bản cũ. Phạm vi 56 trạm của M5-Vrain được bật khi cài thêm gói vận hành.

Dừng máy chủ bằng **Ctrl+C** trước khi làm phần 2. Những lần mở sau chỉ cần chạy lệnh khởi động máy chủ.

<a id="van-hanh"></a>

## 2. Thu dữ liệu và chạy dự báo mới

**Cài mô hình sau khi hoàn thành phần 1.** Dùng cùng môi trường `.venv` cho web và cả hai tác vụ Windows. Mô hình chạy được bằng CPU. Các phiên bản dưới đây đã được thử trên Python 3.12. Nếu tệp ZIP nằm trong thư mục con của Downloads, thay đường dẫn tương ứng.

```powershell
$downloads = Join-Path $env:USERPROFILE 'Downloads'
Get-FileHash "$downloads\PBL6_WEB_LIVE.zip" -Algorithm SHA256
tar.exe -x -k -f "$downloads\PBL6_WEB_LIVE.zip"
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r demo/station_map/requirements-push.txt eccodes==2.50.0 torch==2.5.1 scikit-learn==1.6.1 lightgbm==4.5.0 numpy==2.2.6 pandas==3.0.6 pyarrow==18.1.0
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X utf8 scripts/station_web_setup.py check --live
```

Lệnh cuối kiểm tra bộ mô hình, mã nguồn đã khóa, danh mục trạm và 56 trạm chung. Nếu sai mã kiểm tra, dùng đúng phiên bản Git đi kèm gói. Giữ nguyên các kiểm tra tính toàn vẹn. Hai tệp Parquet nghiên cứu trên Drive không thay thế các tệp mô hình, danh sách trạm và dữ liệu đã khóa trong gói này.

**Đăng nhập Vrain trên máy mới.** Dùng tài khoản được cấp quyền đọc nhóm trạm Đà Nẵng. Nhập trực tiếp trong PowerShell, mật khẩu sẽ được ẩn.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/station_web_setup.py login
.\.venv\Scripts\python.exe -X utf8 scripts/run_station_nowcast_hourly.py --probe
.\.venv\Scripts\python.exe -X utf8 scripts/run_station_map_daily.py --job probe
```

- Lệnh đăng nhập lưu phiên bằng Windows DPAPI cho người dùng hiện tại. Khi hết phiên, chạy lại lệnh đăng nhập. Trên máy riêng được phép lưu thông tin đăng nhập, có thể dùng `login --remember` để tác vụ thử đăng nhập lại khi Vrain từ chối phiên.
- Kết quả thử theo giờ cần có `status = checked` và số trạm đủ dữ liệu. Kết quả ngày cần có cả `gfs = ok` và `vrain = ok`. Hai lệnh thử không phát dự báo. Kiểm tra nguồn ngày thành công vẫn cần đợi dữ liệu đúng mốc để phát lượt 19:00.

**Cập nhật lần đầu.** Khởi động lại máy chủ bằng lệnh sau, giữ cửa sổ này mở.

```powershell
.\.venv\Scripts\python.exe -X utf8 demo/station_map.py --port 8766
```

Trên chính máy chủ, mở [Đăng nhập](http://127.0.0.1:8766/login) để tạo tài khoản quản trị web riêng. Vào **Quản trị → Cập nhật dữ liệu → Cập nhật ngay**. Kiểm tra từng công đoạn và giờ hiệu lực trên [bản đồ](http://127.0.0.1:8766/). Lần đầu cài giữa giờ, hệ thống có thể chỉ tính được những kỳ chưa bắt đầu. Mốc nào không có đầu vào hợp lệ vẫn để trống.

<a id="lich-chay"></a>

## 3. Tự động hóa trên Windows

Trong cửa sổ PowerShell thứ hai tại thư mục gốc, kiểm tra máy ở UTC+7. Chạy hai bộ cài đã xem xét khi tài khoản Windows hiện tại được phép đăng ký tác vụ.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install_station_nowcast_hourly.ps1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\install_station_map_daily.ps1
Get-ScheduledTask -TaskName 'PBL6-HourlyRainfall','PBL6-DailyRainfall' |
    Get-ScheduledTaskInfo | Format-Table TaskName,LastRunTime,NextRunTime,LastTaskResult
```

| Giờ Việt Nam | Tác vụ | Cần kiểm tra |
|---|---|---|
| Phút 05 mỗi giờ | `PBL6-HourlyRainfall` | Lấy Vrain, chạy mô hình, lưu trước phút 15 và đối chiếu các lượt đã qua 6 giờ |
| 18:40 | `PBL6-DailyRainfall` | Kiểm tra Vrain đến 18:00 và GFS 00 UTC, bắt đầu lần thử cuối trước 18:56, lưu dự báo trước mốc 19:00 |
| 20:05 | `PBL6-DailyRainfall` | Đối chiếu các lượt đã qua 72 giờ và thêm 1 giờ chờ thực đo |

Máy phải bật, không ngủ, có mạng và đăng nhập đúng tài khoản Windows. Hai tác vụ chỉ chạy mô hình và lưu kết quả. Để truy cập web và nhận thông báo cần giữ máy chủ Python chạy. Sau khi khởi động lại máy, mở lại máy chủ. Đóng trình duyệt không dừng lịch chạy.

**Xác nhận sau mốc đầu tiên** trong mục **Nguồn và lịch chạy**. Trạng thái `Ready` chỉ cho biết lịch đã đăng ký. Kiểm tra giờ phát, số trạm và `status` trong các nhật ký sau.

```powershell
$state = 'data/operational/station_map_web'
Get-Content "$state/hourly/latest.json" -Raw | ConvertFrom-Json | Select-Object issue_utc,status,stations,m5_vrain,reason
Get-Content "$state/daily/forecast.json" -Raw | ConvertFrom-Json | Select-Object issue_utc,status,reason
```

Lượt thật có trạng thái `recorded`. Khi báo thiếu nguồn, kiểm tra phiên Vrain và hai lệnh thử trước. Nếu lỡ khung phát, dùng **Cập nhật ngay** để tìm lượt còn hiệu lực hoặc tính bù. Kết quả tính bù lưu riêng với lượt đúng lịch. Trước khi đổi thư mục dự án, kiểm tra đường dẫn ở mục **Actions** của hai tác vụ trong Task Scheduler.

<a id="dong-goi"></a>

## 4. Chuẩn bị gói cho máy mới

Chạy lệnh sau **trên máy đã có mô hình và dữ liệu vận hành**. Chọn thư mục đích mới nằm ngoài kho Git.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/station_web_setup.py pack "$env:USERPROFILE\Downloads\PBL6_Web"
git rev-parse HEAD
```

Gửi riêng các ZIP theo nhu cầu, kèm `SHA256SUMS.txt` và mã commit tương ứng với mã nguồn đã kiểm tra. Gói vận hành có danh mục trạm, địa hình, các mô hình đã khóa và dữ liệu cần kiểm tra phiên bản của mô hình ngày. Gói này không sao chép lịch sử vận hành, phiên Vrain, mật khẩu, tài khoản web, thiết bị nhận thông báo, khóa VAPID hay cấu hình Cloudflare.

Để dùng trong máy, giữ địa chỉ `127.0.0.1`. Nếu nhóm muốn mở qua Internet, cấu hình HTTPS và Tunnel riêng. Chỉ chuyển tiếp tên miền đã cấu hình bằng `--ward-only-host` để khách nhận dữ liệu tổng hợp theo xã/phường. Tránh công bố API trạm nội bộ hoặc trỏ máy thử vào tên miền đang phục vụ nhóm.

## 5. Sử dụng bản đồ

Mở **Lịch dự báo** rồi vuốt ngang trên một dải thời gian để xem mưa đã đo, dự báo theo giờ và dự báo theo ngày. Mốc cực ngắn hiện khoảng giờ thực tế cùng hạn 1, 3 hoặc 6 giờ. Mốc ngày có nhãn Hôm nay, Ngày mai hoặc Ngày kia và giờ kết thúc kỳ 24 giờ.

Khi máy chủ bật M5-Vrain và cả hai nhánh có cùng danh sách này, phạm vi mặc định của bản đồ là **56 trạm chung**. Quản trị viên có thể đổi phạm vi trong **Công cụ → Phạm vi trạm**. **Nơi có mưa** mở danh sách bên trái, có tìm tên, lọc ngưỡng theo kỳ và xem số trạm. Bấm lại xã/phường đang chọn để trở về toàn vùng và danh sách khu vực. Trên màn hình nhỏ, bảng khu vực mở từ dưới.

Trên bản nội bộ, kéo lùi trong dải hôm nay để xem các giờ đã qua từ 00h. Các giờ đã qua ưu tiên thực đo Vrain. Bản đồ hiển thị Giờ 1, 3 và 6. Mỗi mốc có độ dài một giờ. Ví dụ, phát lúc 10h thì Giờ 3 là 12h–13h. Ba kỳ ngày ghi ngày kết thúc kỳ mưa 19h–19h. Kỳ chưa có số được tô tối và khóa. Mở **Công cụ → Lần phát dự báo** để chọn một lượt lưu hoặc phát lại cụ thể.

Dùng mũi tên trái hoặc vuốt ngược để xem tổng mưa Vrain của bảy ngày vừa qua, theo kỳ 19h–19h. Mỗi tổng tại trạm cần đủ 24 giá trị giờ hợp lệ. Các ngày có bản dự báo lưu cũng có thể xem theo đúng kỳ. Mũi tên phải trở về các kỳ sắp tới. Cả tổng mưa ngày và số đo giờ đã qua trong hôm nay đều mở xem trực tiếp.

Chú giải **Mức mưa** ở góc dưới phải ghi tên mức mưa và dải mm tương ứng với từng kỳ. Ví dụ, dưới 0,1 mm trong một giờ hiển thị **Không mưa**. Màu khu vực dùng lượng cao nhất trong các trạm hợp lệ nằm trong ranh giới. Lọc **Có mưa** theo mức 0,1 mm trong giờ hoặc 1 mm trong 24 giờ tại ít nhất một trạm. Vùng xám chưa có số cho lớp đang xem. Lớp xác suất ngày lấy giá trị cao nhất tại trạm, lớp sai lệch lấy độ lệch tuyệt đối lớn nhất và giữ dấu.

Bản đồ mặc định ở chế độ **Chỉ Đà Nẵng**, ẩn bản đồ nền ngoài đường bao. Chọn **Bản đồ đầy đủ** để mở bản đồ nền như cũ. Khi chọn xã/phường, ô chi tiết ghi số trạm có dữ liệu đứng sau giá trị cao nhất. Mốc phát, chế độ trực tiếp hay phát lại và kỳ hiệu lực hiện cạnh thanh thời gian.

Chọn **M5-Vrain** trong danh sách mô hình ở thanh thời gian. Khi kỳ đang xem có M5-Vrain, web ưu tiên lớp thử nghiệm này và cho phép đổi sang LightGBM R. Nếu kỳ đó thiếu M5, danh sách có thể mở lượt đã lưu gần nhất và ghi rõ giờ phát. M5 đọc 13 số đo liên tiếp để tạo 12 bước lịch sử ở 56 trạm thuộc tám cụm. Cụm thiếu đầu vào để trống. LightGBM R cần đủ 24 giờ riêng ở mỗi trạm. Hai mô hình kiểm tra dữ liệu đầu vào độc lập.

Khi cập nhật muộn, hệ thống chỉ tính bù M5 cho các kỳ chưa bắt đầu từ cùng bản dữ liệu Vrain với LightGBM R. Ở hạn 3 và 6 giờ, bản đồ ưu tiên cặp dự báo cùng mốc hiện tại khi lượt đúng lịch gần nhất đã cũ. Mỗi mô hình lưu riêng giờ tính. Việc kiểm chứng lượt phát đúng lịch vẫn dùng kho dự báo gốc. Thông báo tự động theo giờ giữ sáu hạn của LightGBM R và ưu tiên lượt đúng lịch.

Nhánh ngày dùng LightGBM B và có thêm GFS gốc trong **Công cụ → Lớp hiển thị**. Khách công khai chỉ xem tổng hợp theo xã/phường. Giao diện trạm có thêm xác suất ≥50 mm trong 24 giờ. Sau đăng nhập có Vrain thực đo, sai lệch và CSV của đúng kỳ, phạm vi đang xem. Trang Theo dõi cho đối chiếu theo lượt ngày và xem trạng thái nguồn.

Bấm vào tên trạm để xem **Dự báo và thực đo** theo từng kỳ, số mm lệch và các đối chứng bật thêm. Bấm vào nhãn một kỳ trong biểu đồ để đổi kỳ trên bản đồ.

### Ranh giới tham chiếu

Lấy tệp hình học trên máy mới bằng `.venv\Scripts\python.exe -X utf8 scripts/prepare_station_map_areas.py`. Trình tạo đường bao dùng Shapely trong `demo/station_map/requirements.txt`. Hai tệp lưu cục bộ là `wards-48.geojson` cho lớp xã/phường và `danang-outline.geojson` để giới hạn bản đồ nền. Nếu thiếu đường bao, web vẫn mở lớp xã/phường. Nếu thiếu cả ranh giới xã/phường, web mở theo trạm.

Nguồn ranh giới tham chiếu là tinhthanhpho.com, bản 2026.10.8 theo đơn vị cấp xã hiện hành. Với phạm vi 56 trạm chung, có 40 trong 94 xã/phường chứa trạm và 29 nơi chỉ có một trạm. Không gán trạm sang khu vực gần nhất. Đặc khu Hoàng Sa có trong bộ ranh giới và nằm ngoài khung nhìn mặc định vì không có trạm trong bộ dự báo. [Tệp nguồn](https://www.tinhthanhpho.com/data/wards-48.geojson) · [Giấy phép CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

### Giao diện điện thoại

Khi màn hình hẹp hơn 680 px, trang `/` thêm thanh điều hướng dưới gồm Bản đồ, Nơi có mưa, Lịch dự báo, Thông báo và Giới thiệu. Màn hình khởi động che bản đồ đến khi dự báo tải xong, và có thông báo khi mất kết nối với máy chủ. Mã nằm trong `demo/station_map/mobile/`. `demo/station_map.py` chèn `head.html` và `body.html` vào trang khi phục vụ, nên giao diện máy tính giữ nguyên.

Trang cũng là ứng dụng web cài được (PWA). Trên Android, mở tên miền bằng Chrome, chọn ⋮ → **Cài đặt ứng dụng** hoặc bấm **Cài** trong hộp gợi ý. Biểu tượng *Mưa Đà Nẵng* xuất hiện trên màn hình chính và mở toàn màn hình. Việc cài chỉ chạy qua HTTPS hoặc `localhost`. Service worker `/sw.js` chỉ lưu trang báo mất kết nối cùng biểu tượng của trang, không lưu dự báo, nên số liệu luôn lấy từ máy chủ. Máy chủ cần đang chạy thì ứng dụng mới có dữ liệu. Chạy `tests/test_station_map_mobile.py` để kiểm tra các đường dẫn và manifest.

### Thông báo mưa về điện thoại

Mục **Thông báo** trên điện thoại cho người dùng bật thông báo đẩy và chọn:

- **Nơi bạn sống:** một xã, phường trong danh sách.
- **Theo vị trí hiện tại:** điện thoại đổi GPS thành xã, phường ngay trên máy, dùng bản ranh giới rút gọn `/push/wards`. Máy chủ chỉ nhận mã xã, phường. Web không đọc được vị trí khi ứng dụng đóng, nên vị trí này là nơi mở ứng dụng gần nhất. Máy chủ chỉ dùng nó trong 24 giờ với dự báo ngày và 6 giờ với dự báo giờ.
- **Báo khi nào:** mưa ngày mai (kỳ từ 19h hôm nay đến 19h hôm sau, LightGBM B), mưa trong 6 giờ tới (LightGBM R), hoặc cả hai.
- **Mức báo:** *Mưa to* (≥25 mm/ngày, ≥5 mm/giờ) hoặc *Cả mưa vừa* (≥10 mm/ngày, ≥1 mm/giờ). Các mốc này lấy theo chú giải bản đồ.

Cứ 5 phút, máy chủ lấy mức cao nhất trong các trạm thuộc ranh giới của từng xã, phường. Nếu đạt mức đã chọn thì máy chủ gửi thông báo. Tiêu đề là **Thông báo có mưa** hoặc **Thông báo mưa lớn**. Dòng dưới ghi tên xã, phường và thời gian dự kiến. Mỗi kỳ ngày chỉ báo một lần. Dự báo giờ cho cùng một xã, phường báo cách nhau ít nhất 3 giờ. Không gửi tự động từ 22h đến 6h.

Trong **Quản trị dự báo → Cảnh báo mưa**, chọn **Có mưa** hoặc **Mưa lớn**, ngày và giờ dự báo theo giờ Việt Nam, cùng một hoặc nhiều xã, phường. Hệ thống kiểm tra số thiết bị đã đăng ký có khu vực đã chọn làm nơi ở hoặc vị trí báo trong sáu giờ gần nhất. Người quản trị xem số thiết bị và xác nhận trước khi gửi. Thông báo được gửi ngay, còn thời điểm trong nội dung là lúc dự kiến có mưa. Một thiết bị phù hợp với nhiều khu vực nhận một thông báo.

**Bật trên máy chủ:**

1. Cài thư viện: `.venv\Scripts\python.exe -m pip install -r demo/station_map/requirements-push.txt`.
2. Khởi động lại `demo/station_map.py` với các tham số đang dùng. Lần chạy đầu sẽ tạo khóa `push_vapid.json` trong thư mục trạng thái (mặc định `data/operational/station_map_web/`).
3. Giữ kín và sao lưu `push_vapid.json`, không đưa lên Git. Mất hoặc đổi khóa thì mọi điện thoại phải bật lại thông báo.
4. Tùy chọn: `--push-contact mailto:...` để đặt địa chỉ liên hệ gửi kèm cho dịch vụ đẩy. Mặc định là `https://` cộng tên miền công khai.

Không cần đổi cấu hình Cloudflare. Máy chủ gọi ra các dịch vụ đẩy của trình duyệt, gồm Google FCM, Mozilla, Apple và Microsoft. Đây là những máy chủ duy nhất được phép làm đích gửi. Danh sách người nhận nằm trong `push_subscriptions.sqlite` cùng thư mục, chỉ gồm địa chỉ đẩy do trình duyệt cấp, khóa mã hóa và mã xã, phường. Địa chỉ bị dịch vụ báo hết hạn sẽ tự bị xóa. Nếu chưa cài `pywebpush`, web vẫn chạy và mục Thông báo báo máy chủ chưa bật.

Android dùng Chrome là được. iPhone (iOS 16.4 trở lên) phải thêm trang vào Màn hình chính rồi mở từ biểu tượng mới bật được thông báo. Kiểm tra bằng `tests/test_station_map_push.py`.

## 6. Trang quản trị

- **Cập nhật ngay** đưa các kỳ dự báo còn hiệu lực lên bản đồ trước khi kiểm tra lượt mới và tải lịch sử mưa Vrain. Thanh tiến độ hiển thị từng công đoạn và lỗi riêng. Trước 19h, nhánh ngày gồm kỳ kết thúc hôm nay nếu có dự báo đã lưu. Từ 19h, bản đồ giữ các kỳ trùng với lượt cũ và báo thiếu kỳ nằm ngoài tầm lượt đó. Nút cập nhật thử lượt giờ hiện tại trong khung phát. Nếu chưa có lượt phù hợp, LightGBM R và M5-Vrain có thể tính bù các kỳ chưa bắt đầu từ mưa đã lưu ở giờ hiện tại hoặc giờ liền trước. Nhãn bản đồ hiển thị mốc lượt trước hoặc mốc tính bù.
- **Tải tệp công khai** xuất dữ liệu theo xã/phường để dùng cho bản đã xuất bản. Tệp `pbl6-forecast.json` nằm trong `public_update/` của thư mục trạng thái. Tác vụ cục bộ chuẩn bị tệp, còn ChatGPT Sites nhận tệp qua lần xuất bản riêng.
- **Tổng quan** ghi lượt đã lưu gần nhất, độ phủ, khoảng gián đoạn, các kỳ ngày tính bù và mốc theo lịch tiếp theo. Thẻ nguồn ghi giờ mưa Vrain đã xác nhận, mốc mưa và chu kỳ GFS cần cho lượt ngày. Trang đọc trạng thái cục bộ mỗi 30 giây khi mở.
- **Lịch phát** có 24 mốc giờ và 7 mốc ngày. Chọn một mốc để xem giờ theo lịch, hạn lưu, giờ bắt đầu thật, nguyên nhân đã ghi và trạm thiếu. Mốc đo của trạm thiếu lấy từ bản thu Vrain đã lưu của lượt và qua quy tắc QC. Tỷ lệ đúng hạn tính trên các mốc có lịch và đã đến hạn.
- **Thông báo admin** có trạng thái đã đọc và giờ khôi phục riêng. Nút **Xóa** và **Xóa thông báo đã đọc** dọn hộp thư cục bộ. Lịch phát và trạng thái tổng quan vẫn đọc từ nhật ký vận hành. Máy chủ web quét hạn mỗi phút khi đang chạy. Hai mốc giờ liên tiếp không có bản hợp lệ được gộp vào một thông báo. Lượt ngày vắng được ghi sau 19:10.
- **Nguồn và lịch chạy** ghi dữ liệu kiểm tra của từng kênh Vrain và GFS. Nút **Kiểm tra nguồn** chủ động kiểm tra chỉ mục GFS và số đo Vrain của ngày hiện tại trong một lượt có giới hạn.
- **Kiểm chứng các lượt phát thật** so LightGBM B với GFS/MOS, và N0 với N1 trên những trạm có đủ ba ngày thực đo. Bảng hiển thị số trạm–lượt đã ghép cặp và tách khỏi lịch sử phát lại.
- **Lần phát** hiển thị bản dự báo được ghi trước giờ phát nếu có, cùng giờ ghi nhận và tình trạng đối chiếu. Mỗi bản hiện đúng ngày đã phát. Khi thiếu lượt trực tiếp, bản đồ mở **Phát lại lịch sử**. Giờ phát theo thiết kế là 19h Việt Nam.
- **Đối chiếu** chấm LightGBM, GFS và MOS trên các trạm có đủ dự báo và thực đo cùng cửa sổ. Hiển thị MAE, RMSE, Bias và số trúng, bỏ sót, báo nhầm mưa ≥50 mm. Có thể mở đúng kỳ trên bản đồ hoặc tải CSV.
- **Nghiên cứu** trình bày RMSE hồi cứu 2026, kết quả nhóm biến trên kiểm định 2025 và MAE nhóm thực đo ≥50 mm của thử nghiệm điều chỉnh có điều kiện.

### Đầu ra cho giao diện

`GET /api/forecast` ghép theo thời điểm phát, trả về sáu hạn giờ và ba hạn ngày và giữ riêng trường thời lượng, chế độ và khoảng hiệu lực của mỗi kỳ. Khách xem dự báo. CSV ở `/api/export-forecast.csv` và thực đo cần phiên đăng nhập. Bản đồ kiểm tra cập nhật mỗi 90 giây khi mở trang. Đường dẫn cũ `/cuc-ngan` mở trực tiếp Giờ 1 ở bản đồ chung. Dashboard tiếp tục dùng đầu ra ngày tại `/api/short-range`.

Xem [báo cáo và so sánh hai nhánh trên 57 trạm](../../reports/station_forecast_unified_2026_11_24/BAO_CAO_CHI_TIET.md).

### Lưu và đối chiếu dự báo

Lượt 18h40 kiểm tra GFS khởi tạo 07h và Vrain tới mốc quan trắc 18h. Nếu đủ nguồn, trình ghi tạo 26 đặc trưng tại các trạm hợp lệ, chạy mô hình đã khóa và lưu đầu vào, dự báo, mã kiểm tra tệp và giờ thực nhận. Web chỉ nhận lượt ghi trước 19h, đúng ba cửa sổ 24 giờ, kể từ thời điểm phát. Khi thiếu nguồn hoặc hết hạn thu, nhật ký ghi nguyên nhân và vẫn xem được bản trước với ngày phát của nó.

Lượt 20h05 kiểm tra các lần phát đã đủ 72 giờ cộng 1 giờ chờ số đo. Nếu chưa có đủ nhãn, có thể kiểm tra lại vào ngày sau. Các lần tải dở được lưu riêng để truy vết. Nhật ký truy vấn, lần phát và đối chiếu nằm trong `data/operational/station_map_web/daily/` và thư mục `live/` của bản nghiên cứu. Không có bước huấn luyện lại tự động.

Lượt giờ và số đo kiểm chứng lưu tại `data/operational/station_map_web/hourly/`. Lượt ngày lưu tại `data/operational/gfs_training_window_2026_11_18/live/`. Các thư mục `issuances` và `supplemental` lần lượt chứa lượt phát đúng lịch và kết quả tính bù. Tài khoản web, nhật ký, khóa và đăng ký nhận thông báo nằm trên máy chủ, ngoài Git.

## Tham khảo giao diện

- Chọn kỳ tích lũy và đọc đơn vị trên bản đồ. [Bản đồ mưa của WPC](https://www.wpc.ncep.noaa.gov/qpf/qpf2body.html).
- Đổi lớp và thời gian trong cùng bản đồ. [Bản đồ Apple Weather](https://support.apple.com/guide/iphone/view-weather-maps-iph0960651f5/ios).
- Biểu đồ dự báo theo vị trí và khung thời gian. [Biểu đồ dự báo NWS](https://www.weather.gov/wrn/hourly-weather-graph).

[Kết quả và giới hạn của nghiên cứu](../../reports/gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md) · [Leaflet](https://leafletjs.com/examples-v1/quick-start/) · [OpenStreetMap](https://www.openstreetmap.org/copyright).
