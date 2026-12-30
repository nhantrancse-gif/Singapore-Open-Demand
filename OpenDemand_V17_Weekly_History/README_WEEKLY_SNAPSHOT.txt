OPENDEMAND V17 – WEEKLY SNAPSHOT & HISTORY DROPDOWN (FRIDAY 17:00 ICT)
====================================================
Bản vá dựa trên V17 Trader Permissions. Áp dụng vào project đang chạy
bản này; không chạy ZIP như một project độc lập. Nếu đang dùng bản cũ hơn
hãy hoàn thành bản Trader Permissions trước.
Nếu đã cài Weekly Snapshot cũ: KHÔNG chạy lại SQL hay sửa Task Scheduler.
Chỉ thay 2 file backend/routers/coverage.py và frontend/ADM_Coverage_Portal_V17.html
theo BƯỚC 2. Khởi động lại backend, Ctrl+F5 trình duyệt.

MỤC ĐÍCH
- Chốt tự động mỗi thứ Sáu 17:00 giờ Việt Nam (UTC+7).
- Snapshot toàn bộ nhóm/region, commodity và tháng giao hàng trong cửa sổ
  13 tháng tại thời điểm chốt. Không chia Covered xuống từng nhà máy,
  không lưu theo Trader, tránh nhân đôi dữ liệu.
- MasterDemand và FactCoverage không đổi; Covered tuần mới giữ số hiện có.
- Snapshot 1 lần mỗi tuần (khóa unique WeekStartDate + khóa transaction).
- Chỉ lưu ID, ngày và DemandMT/CoveredMT; Open Demand và phần trăm tính khi đọc.
- Dropdown Snapshot week hiển thị Current (editable) và những tuần có
  snapshot thật, mới nhất ở trên. Chọn tuần -> mở cửa sổ 13 tháng đã chốt.
- Chỉ đọc 3 dòng Demand, Covered, Open Demand của tuần chọn, không nhập.
- Ô không có dữ liệu snapshot hiện "—"; số Covered thực bằng 0 hiện 0.
- Dùng thứ Hai trong tuần làm khóa, không tự lấy số liệu tuần khác.
- Draft Current giữ nguyên khi chuyển tuần trong cùng phiên, không lưu qua F5.
- Scheduler khởi chạy 17:00. Cho phép retry đến trước 18:00 cùng thứ Sáu;
  thời điểm chụp thực tế được lưu riêng. Không giả tạo snapshot nếu đã lỡ giờ.
- Không tự xóa lịch sử. Đề nghị đo dung lượng mỗi tháng, cân nhắc lưu 52
  tuần gần nhất sau khi thống nhất với BOD về lưu trữ/archive.
- View báo cáo dùng tên Customer Group, Region, Commodity hiện hành từ Dim;
  chỉ số lượng Demand/Covered được đóng băng, không lưu lịch sử tên.

BƯỚC 1 – SQL SERVER (SSMS)
1. Sao lưu project và DB theo quy trình IT. Dừng Uvicorn trước khi thay file.
2. Kết nối ADM_OpenDemand. Mở sql/01_weekly_snapshot.sql, Execute.
   Có CREATE TABLE (nếu chưa có), CREATE OR ALTER PROC, CREATE OR ALTER VIEW.
   Script dùng các cột của dbo.vw_CoverageEntry đang có trên V17.
3. Kết quả cuối là PREVIEW, chỉ đọc. ExpectedRows phải > 0. Xem
   WindowStart/WindowEnd đúng rolling 13 tháng và AvailableMonths=13.
   Nếu thiếu tháng, thực hiện quy trình bổ sung tháng mới hiện có trước.
   MissingDemandRows là số
   dòng chưa có Demand; nếu bất thường, kiểm tra dữ liệu nguồn trước khi chốt.
   CaptureAllowed=0 ngoài 17:00-18:00 thứ Sáu là đúng.
   Nếu script lỗi, dừng lại và xử lý trước khi copy code backend.
4. Mở sql/02_check_weekly_snapshot.sql, Execute. Trước lần chốt đầu tiên
   bảng snapshot chưa có record. Query cũng trả edition/size thực tế.
   Không tạo bản snapshot tuần quá khứ bằng cách sao chép số liệu ngày hôm nay.

BƯỚC 2 – BACKEND + FRONTEND
1. Copy MERGE/REPLACE 2 file sau vào đúng project OpenDemand đang chạy:
   backend/routers/coverage.py
   frontend/ADM_Coverage_Portal_V17.html
   Copy thêm scripts/capture_weekly_snapshot.py vào scripts/.
   Không xóa nguyên thư mục backend, không ghi đè .env, giữ file config,
   security, dependencies, các router/service cũ và các thư viện đã cài.
2. PowerShell tại thư mục gốc project:
   python -m compileall backend scripts/capture_weekly_snapshot.py
   python -u scripts/capture_weekly_snapshot.py --preview
   python -c "import sys; print(sys.executable)"
   --preview không ghi dữ liệu; log trong logs/weekly_snapshot.log.
   Ghi lại chính xác đường dẫn python.exe in từ lệnh cuối.
3. Khởi động:
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   Mở http://127.0.0.1:8000/portal, Ctrl+F5, đăng nhập.
   Coverage Entry có dropdown Snapshot week.
   - Current (editable): nhập Covered bình thường.
   - Week of YYYY-MM-DD · DD/MM/YYYY 17:00 VN: đúng snapshot kỳ đó.
   - Lịch sử có 3 dòng, không có ô nhập Covered, Save/Discard bị khóa.
   - Commodity, Trader, Region và Search hoạt động theo dữ liệu tuần chọn.
   - Lịch sử dùng đúng WindowStart/WindowEnd của snapshot, không phải
     rolling 13 tháng hiện tại. Demand và Covered đã chốt không đổi.
   - GET /api/coverage/weekly-snapshots tải danh sách kỳ chốt gọn nhẹ.
   - GET /api/coverage/weekly-snapshot?week_start=2026-12-28&commodity_code=CORN
     chỉ tải dữ liệu đúng tuần và commodity. Tuần chưa có snapshot -> 404.
   - Khi đổi Current trong cùng phiên, phần draft trước đó vẫn được giữ.
   - F5 giữ tuần đang chọn (không lưu số liệu/draft trong browser).
   - Trader vẫn chỉ xem các Group + Region + Commodity có phân quyền hiện hành,
     không phục hồi quyền Trader cũ từ thời điểm snapshot.
   - Khi chưa có snapshot thật, dropdown chỉ có Current; đây không phải lỗi.

BƯỚC 3 – WINDOWS TASK SCHEDULER (KHÔNG CẦN SQL SERVER AGENT)
1. PowerShell: Get-TimeZone
   Nếu máy UTC+7 (Vietnam), đặt trigger 17:00 thứ Sáu.
   Nếu máy UTC+8 (Singapore), đặt 18:00 thứ Sáu. Kiểm tra giờ hệ thống.
2. Win+R, gõ taskschd.msc. Chọn Create Task (không phải Basic Task).
   General: Name = OpenDemand Weekly Snapshot.
   Chọn run whether user is logged on or not nếu IT cho phép, dùng tài
   khoản Windows được quyền đọc thư mục project và .env. Không cần elevated
   privileges nếu quyền bình thường đủ. Với laptop công ty hãy tuân thủ IT.
3. Triggers > New: On a schedule > Weekly, Recur every 1 week, Friday,
   Start 17:00 (giờ VN) như bước 1; tick Enabled, OK.
4. Actions > New: Start a program.
   Program/script: đường dẫn python.exe từ bước 2.
   Add arguments: "C:\...\OpenDemand\scripts\capture_weekly_snapshot.py"
   Start in: C:\...\OpenDemand
   Thay C:\... bằng đường dẫn thật. Với đường dẫn có dấu cách giữ dấu
   ngoặc kép quanh đường dẫn file script. KHÔNG có --preview trong task thật.
   Không đưa mật khẩu DB vào task; script đọc cấu hình .env như backend.
5. Settings: bật If the task fails, restart every 5 minutes, 3 attempts.
   If the task is already running: Do not start a new instance.
   Có thể bật Run task as soon as possible after a scheduled start is missed;
   nếu đã qua 18:00 thứ Sáu, SQL vẫn từ chối ghi snapshot.
   Conditions: nếu được IT cho phép, bật Wake the computer to run this task;
   kiểm tra các điều kiện pin, nguồn điện và network.
6. Lưu task, kiểm tra Next Run Time là thứ Sáu lúc 17:00 giờ VN.
   Tác vụ yêu cầu máy bật/thức và kết nối RDS; không cần Uvicorn đang chạy.
   Nếu máy thường tắt, dùng máy/server luôn bật được IT phê duyệt.
   Không test bằng cách chạy task ngoài giờ: sẽ SKIPPED_OUTSIDE_WINDOW
   exit code 2 (đúng dự kiến) và có thể kích hoạt retry.
   Hãy test tay với --preview như bước 2.

BƯỚC 4 – KIỂM TRA THẬT SAU THỨ SÁU
- logs/weekly_snapshot.log: CAPTURED, SnapshotID, RowCount, thời điểm UTC.
- Task Scheduler: Last Run Result 0x0 nếu thành công.
- SSMS: chạy sql/02_check_weekly_snapshot.sql. RowCount = ActualRows,
  mỗi WeekStartDate có duy nhất 1 header. CapturedAtVietnam là giờ thực.
- Ngay khi chốt thành công, Refresh trang Entry để dropdown có tuần mới.
  Chọn tuần đã chốt và kiểm tra Covered/Demand/Open Demand khớp SQL.
  Chọn tuần bất kỳ còn lưu; xem được cả tháng giao hàng đã qua thuộc
  cửa sổ 13 tháng của tuần đó. Trở về Current để nhập bình thường.
- Nếu khách hàng chưa có dữ liệu tại kỳ chốt, không lấy số liệu Current thay thế.
- Không reset Covered khi chốt. Nếu chốt bị bỏ lỡ kiểm tra máy, mạng,
  log và hỏi IT. Không chèn muộn để giả số liệu thứ Sáu.

POWER BI / DUNG LƯỢNG
- Khi cần báo cáo lịch sử, kết nối dbo.vw_WeeklyCoverageSnapshot.
  Thêm slicer WeekStartDate và DeliveryMonth. Không cộng nhiều snapshot
  như thể đó là các giao dịch phát sinh.
  Open Demand = SUM(DemandMT) - SUM(CoveredMT) khi đã chọn một kỳ chốt;
  % Open Demand = DIVIDE([Open Demand], SUM(DemandMT)).
- Dùng kết quả ExpectedRows nhân 52 để ước số dòng mỗi năm.
  Không snapshot 445 nhà máy, không snapshot dữ liệu Master hoặc Users.
  Bảng 6 cột, một clustered PK, không thêm index dư thừa.
- Theo dõi sp_spaceused hằng tháng. Dung lượng thực tế, transaction log,
  RDS allocated storage, backup và điều kiện AWS còn tùy DB/tài khoản.
  Không tự động tăng dung lượng hoặc xóa dữ liệu. Nếu gần giới hạn đã chọn,
  thống nhất thời hạn giữ snapshot và archive trước khi purge.
- Không tạo dịch vụ AWS mới; Task Scheduler chạy trên máy hiện tại.

KIỂM THỬ BẢN VÁ
- Kiểm tra syntax Python và JavaScript.
- 20 test backend với DB mock; test frontend mock DOM/API: pass.
- Đã test giới hạn quyền Trader, danh sách tuần, 404 tuần không có,
  tháng quá khứ, zero vs missing, history không có input, khóa Save,
  draft Current giữ độc lập, F5 giữ tuần và logout xóa cache.
- Chưa chạy migration hoặc stored procedure trên AWS RDS thật. Người dùng
  cần thực hiện bước SSMS, kiểm tra preview và first snapshot như trên.
