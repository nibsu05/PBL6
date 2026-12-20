# Web dự báo mưa tại trạm

Mở **Lịch dự báo** rồi vuốt ngang trên một dải thời gian để xem mưa đã đo, dự báo theo giờ và dự báo theo ngày. Mốc cực ngắn hiện khoảng giờ thực tế cùng hạn 1, 3 hoặc 6 giờ. Mốc ngày có nhãn Hôm nay, Ngày mai hoặc Ngày kia và giờ kết thúc kỳ 24 giờ.

Khi máy chủ bật M5-Vrain và cả hai nhánh có cùng danh sách này, phạm vi mặc định của bản đồ là **56 trạm chung**. Quản trị viên có thể đổi phạm vi trong **Công cụ → Phạm vi trạm**. **Nơi có mưa** mở danh sách bên trái, có tìm tên, lọc ngưỡng theo kỳ và xem số trạm. Bấm lại xã/phường đang chọn để trở về toàn vùng và danh sách khu vực. Trên màn hình nhỏ, bảng khu vực mở từ dưới.

Kéo lùi trong dải hôm nay để xem các giờ đã qua từ 00h. Các giờ đã qua ưu tiên thực đo Vrain. Bản đồ hiển thị Giờ 1, 3 và 6. Mỗi mốc có độ dài một giờ. Ví dụ, phát lúc 10h thì Giờ 3 là 12h–13h. Ba kỳ ngày ghi ngày kết thúc kỳ mưa 19h–19h. Kỳ chưa có số được tô tối và khóa. Mở **Công cụ → Lần phát dự báo** để chọn một lượt lưu hoặc phát lại cụ thể.

Mũi tên trái cạnh thanh mở tổng mưa Vrain của bảy ngày vừa qua, theo kỳ 19h–19h. Mỗi tổng tại trạm cần đủ 24 giá trị giờ hợp lệ. Các ngày có bản dự báo lưu cũng có thể xem theo đúng kỳ. Mũi tên phải trở về các kỳ sắp tới. Cả tổng mưa ngày và số đo giờ đã qua trong hôm nay đều mở xem trực tiếp.

Ngày 25/11/2026, hai kỳ kết thúc 26/11 và 27/11 được tính bù từ đầu vào Vrain đến 18h ngày 24/11 và chu kỳ GFS 07h cùng ngày. Các bản này ở `live/supplemental/`, với thời điểm tính thật ghi trong `computation.json`. Bảng khu vực ghi **Dự báo tính bù**. Web ưu tiên lượt phát đúng lịch khi nó có số cho cùng kỳ. Bảng kiểm chứng lượt phát thật chỉ dùng `live/issuances/`.

Chú giải **Mức mưa** ở góc dưới phải ghi tên mức mưa và dải mm tương ứng với từng kỳ. Ví dụ, dưới 0,1 mm trong một giờ hiển thị **Không mưa**. Màu khu vực dùng lượng cao nhất trong các trạm hợp lệ nằm trong ranh giới. Lọc **Có mưa** theo mức 0,1 mm trong giờ hoặc 1 mm trong 24 giờ tại ít nhất một trạm. Vùng xám chưa có số cho lớp đang xem. Lớp xác suất ngày lấy giá trị cao nhất tại trạm, lớp sai lệch lấy độ lệch tuyệt đối lớn nhất và giữ dấu.

Bản đồ mặc định ở chế độ **Chỉ Đà Nẵng**, ẩn bản đồ nền ngoài đường bao. Chọn **Bản đồ đầy đủ** để mở bản đồ nền như cũ. Khi chọn xã/phường, ô chi tiết ghi số trạm có dữ liệu đứng sau giá trị cao nhất. Mốc phát, chế độ trực tiếp hay phát lại và kỳ hiệu lực hiện cạnh thanh thời gian.

Chọn **M5-Vrain** trong danh sách mô hình ở thanh thời gian. Khi kỳ đang xem có M5-Vrain, web ưu tiên lớp thử nghiệm này và cho phép đổi sang LightGBM R. Nếu kỳ đó thiếu M5, danh sách có thể mở lượt đã lưu gần nhất và ghi rõ giờ phát. M5 đọc 13 số đo liên tiếp để tạo 12 bước lịch sử ở 56 trạm thuộc tám cụm. Cụm thiếu đầu vào để trống. LightGBM R cần đủ 24 giờ riêng ở mỗi trạm. Hai mô hình kiểm tra dữ liệu đầu vào độc lập.

Khi cập nhật muộn, hệ thống chỉ tính bù M5 cho các kỳ chưa bắt đầu từ cùng bản dữ liệu Vrain với LightGBM R. Ở hạn 3 và 6 giờ, bản đồ ưu tiên cặp dự báo cùng mốc hiện tại khi lượt đúng lịch gần nhất đã cũ. Mỗi mô hình lưu riêng giờ tính. Việc kiểm chứng lượt phát đúng lịch vẫn dùng kho dự báo gốc. Thông báo tự động theo giờ giữ sáu hạn của LightGBM R và ưu tiên lượt đúng lịch.

Nhánh ngày dùng LightGBM B và có thêm GFS gốc trong **Công cụ → Lớp hiển thị**. Khách công khai chỉ xem tổng hợp theo xã/phường. Giao diện trạm có thêm xác suất ≥50 mm trong 24 giờ. Sau đăng nhập có Vrain thực đo, sai lệch và CSV của đúng kỳ, phạm vi đang xem. Trang Theo dõi cho đối chiếu theo lượt ngày và xem trạng thái nguồn.

Bấm vào tên trạm để xem **Dự báo và thực đo** theo từng kỳ, số mm lệch và các đối chứng bật thêm. Bấm vào nhãn một kỳ trong biểu đồ để đổi kỳ trên bản đồ.

## Chạy bản phát lại trên máy khác

Dùng **Python 3.12** và gói riêng `PBL6_WEB_DATA.zip` gồm 5 tệp do nhóm chia sẻ. Lưu ZIP trong Downloads. Gói này có tọa độ trạm, chỉ dùng trên máy riêng. Giữ máy chủ ở `127.0.0.1` vì API bản đồ có trả tọa độ cho trình duyệt. Cần mạng để tải Leaflet và bản đồ nền.

Trong PowerShell, mở thư mục gốc của bản sao Git và cập nhật đúng nhánh. Nếu chưa có dự án, chạy `git clone --branch research/tft-regional https://github.com/nibsu05/PBL6.git` rồi `cd PBL6`.

```powershell
git switch research/tft-regional
git pull --ff-only origin research/tft-regional
py -3.12 -m venv .venv-web
.\.venv-web\Scripts\python.exe -m pip install -r demo/station_map/requirements.txt
tar.exe -x -k -f "$env:USERPROFILE\Downloads\PBL6_WEB_DATA.zip"
.\.venv-web\Scripts\python.exe -X utf8 scripts/prepare_station_map_areas.py --source data/operational/station_map_areas/wards-48.geojson
.\.venv-web\Scripts\python.exe -X utf8 demo/station_map.py --port 8766
```

Giải nén một lần vào gốc dự án để các tệp nằm trong `data/operational/`. Tùy chọn `-k` giữ nguyên tệp đã có. Lệnh tạo đường bao dùng ranh giới xã/phường trong ZIP. Những lần mở tiếp theo chỉ cần chạy lệnh cuối.

Mở [lượt mưa lớn 07/10/2026](http://127.0.0.1:8766/?issue=heavy_observed&lead=h1&scope=all) để xem Giờ 1–6 và Ngày 1–3. Trong **Công cụ**, chọn lượt đã lưu để đổi ngày. Trên máy chỉ có ZIP, trang chủ có thể hiện 0/94 khu vực vì trang chủ chọn kỳ hiện tại. Gói phát lại không chứa các lượt phát mới, mưa Vrain bảy ngày gần nhất, mô hình hay phiên đăng nhập. Các bước bên dưới về thu nguồn và chạy theo lịch dành cho máy có bộ dữ liệu vận hành riêng.

## Mở web

Chạy lệnh ở thư mục gốc dự án.

```powershell
.venv\Scripts\python.exe -X utf8 demo/station_map.py
```

Mở **http://127.0.0.1:8766/** và chọn **Đăng nhập**. Lần đầu, chọn tên và mật khẩu riêng cho web. Các lần sau dùng đúng tài khoản này. Nếu thiếu tệp phát lại, chạy `.venv\Scripts\python.exe -X utf8 scripts/close_short_range.py` để tạo lại từ bản nghiên cứu đã khóa. Bản đồ nền cần kết nối mạng.

Tạo lịch sử ngày bằng `.venv\Scripts\python.exe -X utf8 scripts/prepare_station_map_history.py`. Sau đó chạy `.venv\Scripts\python.exe -X utf8 scripts/prepare_station_nowcast_replay.py --align-daily` để xuất bản giờ từ trọng số đã khóa, cùng giờ phát với các lượt ngày lưu sẵn. Hai nhánh hiện có **9 lượt chung**, gồm **05–12/11/2026** và lượt minh họa mưa lớn **07/10/2026**. Tệp mưa giờ bổ sung ở `data/operational/vrain_recent_danang_2026_11_24/` có số hợp lệ đến **19h ngày 24/11/2026**.

Ứng dụng hiện nghe trên máy này qua `127.0.0.1`. Tài khoản được lưu dưới dạng băm có salt. Phiên đăng nhập hết hạn sau 8 giờ hoặc khi khởi động lại máy chủ. Hồ sơ tài khoản tại `data/operational/station_map_web/` nằm ngoài Git.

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

## Trang theo dõi

- **Cập nhật ngay** đưa các kỳ dự báo còn hiệu lực lên bản đồ trước khi kiểm tra lượt mới và tải lịch sử mưa Vrain. Thanh tiến độ hiển thị từng công đoạn và lỗi riêng. Trước 19h, nhánh ngày gồm kỳ kết thúc hôm nay nếu có dự báo đã lưu. Từ 19h, bản đồ giữ các kỳ trùng với lượt cũ và báo thiếu kỳ nằm ngoài tầm lượt đó. Nút cập nhật thử lượt giờ hiện tại trong khung phát. Nếu chưa có lượt phù hợp, LightGBM R có thể tính bù cho các kỳ chưa bắt đầu từ 24 giờ quan trắc Vrain đã lưu, kết thúc ở giờ hiện tại hoặc giờ liền trước. Nhãn bản đồ hiển thị mốc lượt trước hoặc mốc tính bù.
- **Tải tệp công khai** xuất dữ liệu theo xã/phường để dùng cho bản đã xuất bản. Tệp `pbl6-forecast.json` nằm trong `public_update/` của thư mục trạng thái. Tác vụ cục bộ chuẩn bị tệp, còn ChatGPT Sites nhận tệp qua lần xuất bản riêng.
- **Tổng quan** ghi lượt đã lưu gần nhất, độ phủ, khoảng gián đoạn, các kỳ ngày tính bù và mốc theo lịch tiếp theo. Thẻ nguồn ghi giờ mưa Vrain đã xác nhận, mốc mưa và chu kỳ GFS cần cho lượt ngày. Trang đọc trạng thái cục bộ mỗi 30 giây khi mở.
- **Lịch phát** có 24 mốc giờ và 7 mốc ngày. Chọn một mốc để xem giờ theo lịch, hạn lưu, giờ bắt đầu thật, nguyên nhân đã ghi và trạm thiếu. Mốc đo của trạm thiếu lấy từ bản thu Vrain đã lưu của lượt và qua quy tắc QC. Tỷ lệ đúng hạn tính trên các mốc có lịch và đã đến hạn.
- **Thông báo admin** có trạng thái đã đọc và giờ khôi phục riêng. Nút **Xóa** và **Xóa thông báo đã đọc** dọn hộp thư cục bộ. Lịch phát và trạng thái tổng quan vẫn đọc từ nhật ký vận hành. Máy chủ web quét hạn mỗi phút khi đang chạy. Hai mốc giờ liên tiếp không có bản hợp lệ được gộp vào một thông báo. Lượt ngày vắng được ghi sau 19:10.
- **Nguồn và lịch chạy** ghi dữ liệu kiểm tra của từng kênh Vrain và GFS. Nút **Kiểm tra nguồn** chủ động kiểm tra chỉ mục GFS và số đo Vrain của ngày hiện tại trong một lượt có giới hạn.
- **Kiểm chứng các lượt phát thật** so LightGBM B với GFS/MOS, và N0 với N1 trên những trạm có đủ ba ngày thực đo. Bảng hiển thị số trạm–lượt đã ghép cặp và tách khỏi lịch sử phát lại.
- **Lần phát** hiển thị bản dự báo được ghi trước giờ phát nếu có, cùng giờ ghi nhận và tình trạng đối chiếu. Mỗi bản hiện đúng ngày đã phát. Khi thiếu lượt trực tiếp, bản đồ mở **Phát lại lịch sử**. Giờ phát theo thiết kế là 19h Việt Nam.
- **Đối chiếu** chấm LightGBM, GFS và MOS trên các trạm có đủ dự báo và thực đo cùng cửa sổ. Hiển thị MAE, RMSE, Bias và số trúng, bỏ sót, báo nhầm mưa ≥50 mm. Có thể mở đúng kỳ trên bản đồ hoặc tải CSV.
- **Nghiên cứu** trình bày RMSE hồi cứu 2026, kết quả nhóm biến trên kiểm định 2025 và MAE nhóm thực đo ≥50 mm của thử nghiệm điều chỉnh có điều kiện.

## Đầu ra cho giao diện

`GET /api/forecast` ghép theo thời điểm phát, đưa đủ chín vị trí trên thanh và giữ riêng trường thời lượng, chế độ và khoảng hiệu lực của mỗi kỳ. Khách xem dự báo. CSV ở `/api/export-forecast.csv` và thực đo cần phiên đăng nhập. Bản đồ kiểm tra cập nhật mỗi 90 giây khi mở trang. Đường dẫn cũ `/cuc-ngan` mở trực tiếp Giờ 1 ở bản đồ chung. Dashboard tiếp tục dùng đầu ra ngày tại `/api/short-range`.

Xem [báo cáo và so sánh hai nhánh trên 57 trạm](../../reports/station_forecast_unified_2026_11_24/BAO_CAO_CHI_TIET.md).

## Dự báo mỗi ngày

Tác vụ **PBL6-DailyRainfall** trong Windows Task Scheduler chạy lúc 18h40 và 20h05 giờ Việt Nam khi máy hoạt động và tài khoản Windows còn đăng nhập. Tác vụ chạy độc lập với trình duyệt. Để thiết lập trên máy dự án khác có môi trường Python và dữ liệu nội bộ, chạy `scripts/install_station_map_daily.ps1`. Kiểm tra nguồn ngay bằng `.venv\Scripts\python.exe -X utf8 scripts/run_station_map_daily.py --job probe`.

Lượt 18h40 kiểm tra GFS khởi tạo 07h và Vrain tới mốc quan trắc 18h. Nếu đủ nguồn, trình ghi tạo 26 đặc trưng tại các trạm hợp lệ, chạy mô hình đã khóa và lưu đầu vào, dự báo, mã kiểm tra tệp và giờ thực nhận. Web chỉ nhận lượt ghi trước 19h, đúng ba cửa sổ 24 giờ, kể từ thời điểm phát. Khi thiếu nguồn hoặc hết hạn thu, nhật ký ghi nguyên nhân và vẫn xem được bản trước với ngày phát của nó.

Lượt 20h05 kiểm tra các lần phát đã đủ 72 giờ cộng 1 giờ chờ số đo. Nếu chưa có đủ nhãn, có thể kiểm tra lại vào ngày sau. Các lần tải dở được lưu riêng để truy vết. Nhật ký truy vấn, lần phát và đối chiếu nằm trong `data/operational/station_map_web/daily/` và thư mục `live/` của bản nghiên cứu. Không có bước huấn luyện lại tự động.

Ngày 24/11/2026, đã tải và giải mã đủ 19 trường GFS tại 57 trạm. Đường chi tiết Vrain cũ trả 404, trong khi giao diện hiện tại dùng báo cáo phân trang trên đường mới. Tác vụ đã đọc thành công cả hai kênh mới lúc 22h41. Kênh hiện hành có số ở 84 trạm tại mốc 19h. Web có thể xem các lượt phát lại với ngày phát gốc. Kiểm tra lần phát trực tiếp cần số đo đến đúng giờ trong kỳ theo lịch. [Bằng chứng phục hồi Vrain](../../reports/danang_system_2026_11_24/THIET_KE_HE_THONG.md#khi-nguồn-thiếu-hệ-thống-xử-lý-thế-nào) · [Sản phẩm GFS của NOAA](https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast).

## Thí điểm dự báo 1–6 giờ

**PBL6-HourlyRainfall** đã được đăng ký trong Windows Task Scheduler lúc 23h08 ngày 24/11/2026. Tác vụ bắt đầu ở **phút 05 mỗi giờ** và lưu lượt trước phút 15 của cùng giờ. Tác vụ dùng cùng cơ chế đăng nhập Windows của nhánh ngày. Để cài trên máy khác đã có dữ liệu và mô hình, chạy `scripts/install_station_nowcast_hourly.ps1`. Có thể thử riêng bước đọc dữ liệu và suy luận bằng `.venv\Scripts\python.exe -X utf8 scripts/run_station_nowcast_hourly.py --probe`.

Mỗi lượt lấy từ Vrain đúng 24 giờ đã chốt, ưu tiên mốc hiện tại và giữ nguyên mã trạm. LightGBM R, Bi-LSTM R và mốc giữ mưa trả sáu kỳ ở các trạm đủ lịch sử. Nhật ký ghi cả mốc dữ liệu, giờ nhận, giờ lưu và số trạm. Khi một lượt gặp lỗi, admin xem tình trạng trong thẻ **Dự báo 1–6 giờ**. Tác vụ cũng chấm các lượt đủ sáu giờ thực đo, giữ các ô thiếu riêng và báo MAE, RMSE, POD, FAR và CSI theo hạn.

Lần khởi chạy đầu tiên qua Task Scheduler đã ghi **mốc 23h ngày 24/11** lúc **23h09:34**, với **77/79 trạm** và **1.848 hàng đầu vào**. Các tệp phản hồi, đầu vào, dự báo và nhật ký thuộc `data/operational/station_map_web/hourly/`. Dự báo giờ đầu của lượt này có hiệu lực 23h–00h. Giờ thứ sáu kết thúc lúc 05h ngày 25/11.

Trang **Theo dõi** cho biết giờ lưu, độ phủ và trạng thái đối chiếu. Web tại máy dự án đã bật hiển thị các lượt giờ hợp lệ từ mốc **00h ngày 25/11/2026**, ghi lúc **00h05:10** với **77/79 trạm**. Tệp `hourly/display.json` điều khiển hiển thị. Chế độ **Mới nhất** lấy riêng bản mới của nhóm giờ và nhóm ngày. Khi xem một lượt cụ thể, cả hai nhóm giữ đúng mốc của lượt đó.

## Tham khảo giao diện

- Chọn kỳ tích lũy và đọc đơn vị trên bản đồ. [Bản đồ mưa của WPC](https://www.wpc.ncep.noaa.gov/qpf/qpf2body.html).
- Đổi lớp và thời gian trong cùng bản đồ. [Bản đồ Apple Weather](https://support.apple.com/guide/iphone/view-weather-maps-iph0960651f5/ios).
- Biểu đồ dự báo theo vị trí và khung thời gian. [Biểu đồ dự báo NWS](https://www.weather.gov/wrn/hourly-weather-graph).

[Kết quả và giới hạn của nghiên cứu](../../reports/gfs_short_range_closeout_2026_11_24/KET_LUAN_NGAN_HAN.md) · [Leaflet](https://leafletjs.com/examples-v1/quick-start/) · [OpenStreetMap](https://www.openstreetmap.org/copyright).
