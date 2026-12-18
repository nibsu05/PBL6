# Cùng sửa và vận hành web PBL6

## Chạy cùng giao diện để sửa

Nhánh `web/local` dùng máy chủ Python với trang Theo dõi và nút cập nhật. Người sửa giao diện chỉnh các tệp trong `demo/station_map/` và kiểm tra bằng máy chủ này trên máy riêng. Mỗi người có thể tạo nhánh riêng từ `web/local` và gửi pull request về `web/local`.

```powershell
git fetch origin
git switch -c feature/cap-nhat-giao-dien origin/web/local
py -3.12 -m venv .venv-web
.\.venv-web\Scripts\python.exe -m pip install -r demo/station_map/requirements.txt
.\.venv-web\Scripts\python.exe -X utf8 demo/station_map.py --port 8766
```

Giải nén gói phát lại được nhóm chia sẻ vào gốc repo theo [hướng dẫn](README.md#chạy-bản-phát-lại-trên-máy-khác). Mở [bản đồ](http://127.0.0.1:8766/?issue=heavy_observed&lead=h1&scope=all) và [trang Theo dõi](http://127.0.0.1:8766/dashboard). Tạo tài khoản web thử trên máy của mình khi mở lần đầu. Để chạy thử tác vụ Vrain, GFS và mô hình thật, dùng máy vận hành có bộ dữ liệu và môi trường riêng của nhóm.

Người vận hành chọn commit đã duyệt, cập nhật mã trong bản sao chạy trên máy chủ và khởi động lại máy chủ Python. Dữ liệu phát, phiên Vrain và tài khoản web hiện có nằm riêng trong `data/operational/`. Các thành viên tải lại trang sau khi người vận hành cập nhật.

## Mở web từ ngoài mạng qua Cloudflare Access

1. Quản lý DNS của tên miền trong một zone Cloudflare đang hoạt động. Nếu chuyển nameserver, kiểm tra đã nhập đúng các bản ghi đang dùng trước khi đổi ở TENTEN.
2. Tạo ứng dụng **Self-hosted** trong Cloudflare Access cho cả hostname, với chính sách **Allow** theo email thành viên. Ghi lại tên nhóm Access và mã **Application Audience (AUD)**. Tạo tài khoản quản trị web qua `127.0.0.1` trên máy chạy dự báo.
3. Tạo Cloudflare Tunnel và trỏ hostname tới dịch vụ `http://127.0.0.1:8766`. Đặt **HTTP Host Header** bằng đúng hostname công khai, thí dụ `www.dut2315-dubaoluongmua.click`. Bật xác thực JWT ở connector với cùng tên nhóm Access và AUD nếu cấu hình tunnel có tùy chọn đó.
4. Trên Windows, cài thêm thư viện kiểm tra chữ ký rồi chạy máy chủ bằng môi trường vận hành hiện có.

```powershell
.\.venv\Scripts\python.exe -m pip install -r demo/station_map/requirements-access.txt
.\.venv\Scripts\python.exe -X utf8 demo/station_map.py --port 8766 `
  --public-hostname www.dut2315-dubaoluongmua.click `
  --access-team TEN_NHOM_CLOUDFLARE `
  --access-audience MA_AUD_CUA_UNG_DUNG
```

5. Kiểm tra từ mạng ngoài. Thành viên cần đi qua Cloudflare Access để xem bản đồ. Quản trị viên đăng nhập thêm tài khoản riêng của PBL6 để chạy tác vụ. Kiểm tra cả truy cập không có quyền trước khi chuyển tên miền chính sang tunnel.

Máy chủ Python vẫn nghe trên loopback. Giữ máy và tunnel hoạt động để truy cập từ ngoài mạng. [Xác thực token tại máy chủ gốc](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/) · [Cấu hình Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/).

## Bản đồ công khai và quản trị bằng tài khoản PBL6

Dùng `--ward-only-host` để triển khai qua Cloudflare Tunnel với bản đồ công khai theo xã/phường. Người muốn xem dữ liệu từng trạm hoặc vào trang Theo dõi cần đăng nhập bằng tài khoản quản trị PBL6. Tạo tài khoản lần đầu qua loopback trên máy dự báo.

```powershell
.\.venv\Scripts\python.exe -X utf8 demo/station_map.py --port 8766 --ward-only-host www.dut2315-dubaoluongmua.click
```

Tạo tuyến tunnel từ hostname đã chọn đến `http://127.0.0.1:8766`. Cố định **HTTP Host Header** thành đúng hostname của tuyến. Trước khi đổi DNS chính, kiểm tra từ mạng ngoài để xác nhận khách mở được bản đồ theo xã/phường, còn các API dự báo từng trạm và điều khiển cập nhật yêu cầu đăng nhập. Ứng dụng phục vụ khách bằng tệp `public_update/pbl6-forecast.json` được tạo trong trang Theo dõi.
