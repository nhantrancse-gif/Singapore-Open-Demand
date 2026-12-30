OPENDEMAND V17 - PERFORMANCE PATCH
==================================
Gói này chỉ chứa file cập nhật và bài kiểm thử giả lập; KHÔNG chứa .env,
mật khẩu, dữ liệu khách hàng, file Excel, Power BI hoặc bản sao DB.

CÀI ĐẶT
1. Dừng Uvicorn bằng Ctrl+C.
2. Sao lưu project hiện tại, nhất là backend và frontend.
3. Giải nén ZIP. Copy các thư mục backend và frontend vào thư mục
   OpenDemand hiện tại; chọn MERGE/Replace các file trùng tên.
   Không xóa nguyên thư mục backend. Giữ file .env và các file không có
   trong gói patch.
4. Mở PowerShell tại thư mục OpenDemand:
   python -m compileall backend
   python -m uvicorn backend.main:app --reload
5. Mở http://127.0.0.1:8000/portal rồi Ctrl+F5.
   Swagger: http://127.0.0.1:8000/docs

Không cần đổi schema, import Excel, tạo lại server hay nâng cấp RDS.
Không cần cài thêm thư viện để chạy patch nếu backend V16 đã hoạt động.

KIỂM TRA
- Login Admin và Trader; tài khoản Trader vẫn chỉ thấy customer được phân quyền.
- Corn tải trước, chuyển commodity kiểm tra dữ liệu của mặt hàng đó.
- Thử nhập 13 tháng của 1 khách, Save, kiểm tra GET hoặc SSMS.
- Thử sửa lại ô vừa lưu (RowVersion mới được lấy từ kết quả PUT).
- Thử nhập 130 ô: frontend gọi PUT /api/coverage/batch 2 lần.
- Mở Master Demand Data, sửa hai trường của 1 customer, Save.
  Frontend gọi một PUT /api/master-data/customers/{id}.
- Sửa Demand từ tháng hiệu lực, kiểm tra Policy, MasterDemand và Covered.
- Thêm khách thử trong Swagger POST /api/master-data/customers.
- Mở báo cáo: toàn bộ 4 mặt hàng được tải khi cần và các số liệu
  lấy theo dữ liệu đã lưu, không dùng draft.
- Để xóa số Covered, nhập 0 và Save. Source V16 không có API DELETE khách
  hàng hoặc nút Add/Delete Customer, patch không tự thêm nghiệp vụ xóa.

LƯU Ý
- Mỗi batch tối đa 100 ô; transaction atomic trong từng batch. Khi batch sau
  lỗi, batch trước có thể đã lưu; draft chưa lưu được giữ lại. Nếu lỗi
  409, dùng Refresh (sẽ xác nhận bỏ draft) rồi nhập lại. Không ghi đè
  dữ liệu trader khác âm thầm.
- Sau timeout, cần kiểm tra SSMS/API trước khi nhập lại vì server có thể
  đã commit nhưng trình duyệt chưa nhận được response.
- Mỗi mặt hàng hiển thị từng 50 customer; filter, KPI vẫn tính trên toàn
  bộ khách phù hợp. Cache chỉ trong phiên login, tối đa 60 giây khi mở
  lại mặt hàng; Refresh để tải mới.
- BOD report lấy dữ liệu đầy đủ khi mở tab. Master tải riêng khi sử dụng.
- Không thay JWT, Argon2, quyền truy cập, Effective From hoặc audit log.
- Giữ nguyên thiết lập DB/TLS hiện tại. Nên thay mật khẩu nếu từng chia sẻ
  thông qua chat, không commit .env.

ĐO HIỆU NĂNG
Terminal sẽ in:
  POST /api/auth/login 200 ... ms
  GET /api/coverage 200 ... ms
  PUT /api/coverage/batch 200 ... ms
  DB connection: ... ms (nếu mở kết nối >= 500 ms)
Browser F12 > Network xem Timing hoặc Server-Timing.
Nếu vẫn chậm: chụp các dòng thời gian này và gửi lại; không gửi password/token.
Độ trễ AWS US-East-1 có thể vẫn ảnh hưởng. Không cam kết số giây thực tế
khi chưa đo trực tiếp trên RDS.

KIỂM THỬ ĐÃ THỰC HIỆN
- Python compileall, node --check JS: PASS
- 7 test backend mock: batch 100 ô; rollback 409; chặn duplicate; API
  validation/authorization; audit; tạo customer 4 policy/52 demand;
  cập nhật demand bảo vệ policy tương lai.
- JS mock DOM/API: login, lazy load, 50 customer/trang, 130 ô -> 2
  requests, lưu lại với RowVersion mới, sửa nhiều trường cùng customer,
  chuyển tab, báo cáo và logout. PASS.
Các bài test giả lập KHÔNG thay thế kiểm thử tích hợp với SQL Server thật.
Môi trường không có ODBC SQL Server/Chromium hoạt động, nên chưa chạy được
T-SQL trên RDS hoặc kiểm thử UI bằng browser thực.
Nếu cần rollback: khôi phục toàn bộ file backend từ backup, chạy lại
Uvicorn và mở V16. Không có migration DB phải rollback.

Các test tùy chọn (chạy tại thư mục OpenDemand, không kết nối AWS):
  python performance_checks/test_backend_mock.py
  node performance_checks/test_frontend_mock.js
Python test cần httpx, Node test cần Node.js; chỉ dùng cho kiểm thử.
