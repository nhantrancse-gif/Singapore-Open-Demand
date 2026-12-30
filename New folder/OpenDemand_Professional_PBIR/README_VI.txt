OPEN DEMAND INTELLIGENCE | POWER BI REPORT UPGRADE
==================================================
Nguồn: SQL_Singapore_OpenDemandReport.pbix
Gói này KHÔNG phải file PBIX độc lập. Đây là phần report definition
(PBIR), dùng với semantic model gốc của bạn.

CÁCH ÁP DỤNG — KHÔNG CẦN TẠO LẠI DATA MODEL
-------------------------------------------
1. Mở file PBIX gốc trong Power BI Desktop (bản hỗ trợ PBIP/PBIR).
2. File > Save As > Power BI Project (*.pbip), lưu vào một thư mục mới.
   Nếu không có tùy chọn, kiểm tra Options and settings > Options >
   Preview features, bật hỗ trợ Power BI Project / Enhanced report
   format (PBIR) nếu phiên bản Desktop yêu cầu, rồi khởi động lại.
   Sau Save As, thư mục <tên>.Report phải có definition/pages/pages.json.
3. Đóng Power BI Desktop. Giải nén toàn bộ file ZIP.
4. Chạy Install.cmd và nhập đường dẫn tuyệt đối tới file .pbip vừa tạo
   (hoặc thư mục .Report). Đọc thông báo và gõ APPLY để áp dụng.

   Nếu Windows không cho chạy script, dùng phương án thủ công:
   a) Sao lưu thư mục <tên>.Report/definition/pages sang vị trí khác.
   b) Chỉ thay thư mục pages đó bằng thư mục
      definition/pages có trong gói này.
   c) Giữ nguyên definition/report.json, definition.pbir,
      thư mục SemanticModel và tất cả file khác trong PBIP.

5. Mở lại file .pbip. Kiểm tra 5 trang mới và bộ lọc, Refresh nếu cần.
   Sau khi xác nhận đúng, File > Save As > Power BI Desktop (*.pbix)
   để lưu báo cáo nâng cấp dưới tên mới.

NỘI DUNG
--------
01 Executive Overview: 4 KPI, đối chiếu Demand / Covered / Open,
   đường coverage rate theo tháng, xếp hạng theo mặt hàng, quốc gia,
   khách hàng. Bỏ KPI % Open trùng lặp trên trang tổng quan.
02 Coverage Exposure: 2 matrix tháng (Coverage Rate và Open MT) có
   gradient theo giá trị thực tế, kèm xu hướng Open MT. Màu đậm thể hiện
   giá trị cao hơn trong phạm vi dữ liệu lọc, KHÔNG phải cảnh báo rủi ro.
   Chọn Delivery month để đánh giá các tháng cần hàng gần.
03 Commodity Intelligence: xu hướng Open Demand theo từng mặt hàng,
   coverage rate, exposure theo region, bảng country/region/commodity.
04 Customer Intelligence: scatter Open MT / % Open, kích thước bubble
   theo demand; xếp hạng và bảng chi tiết theo group, region, country.
   Xếp hạng thể hiện toàn bộ group trong phạm vi lọc, không giả định Top N.
05 Detailed Demand Matrix: giữ measure Matrix Value, hệ thống phân
   cấp Country > Region > Commodity > Metric, cùng bảng customer detail.
   Cột Year Month bao gồm năm để không trùng tháng khi qua năm mới.

CÁC FILE
--------
definition/pages/         Các trang PBIR, đã gắn với field/measure gốc.
Install.cmd / Install.ps1  Trợ giúp áp dụng vào bản PBIP mới.
OpenDemand_Theme.json      Theme tùy chọn, có thể import bằng View >
                           Themes > Browse for themes.
Optional_Measures.dax      3 measure tùy chọn cho near-term M0-M2 và
                           Top 5 customer open share; không bắt buộc.
reference_original/        Report metadata gốc để tham chiếu; KHÔNG copy.
manifest.json              Danh sách trang, field, hash và kiểm tra.

QUY TẮC DỮ LIỆU
----------------
- Giữ nguyên bộ lọc report-level DimMonth[Planning Window] = true.
- Tất cả visual truy vấn trực tiếp các measure đã có trong file gốc.
- Không có dữ liệu mẫu, không thay công thức DAX, không đổi kết nối
  SQL, bảng, quan hệ, credential, RLS hoặc file PBIX gốc.
- Bộ lọc có trên từng trang, không đồng bộ tự động giữa các trang.
- Chưa có coverage target và lịch sử snapshot, nên KHÔNG giả định
  ngưỡng rủi ro, KPI shortfall, weekly coverage movement hoặc hiệu
  suất trader. Các tính năng này cần business rules và dữ liệu lịch sử.

KIỂM TRA KHÔI PHỤC
------------------
- Đã kiểm tra JSON, đối chiếu tất cả field tham chiếu với file gốc,
  số lượng trang, kích thước canvas, giới hạn và chồng lấn visual.
- CHƯA kiểm thử render/refresh trong Power BI Desktop. Cần xác minh
  visual native, màu/label, thứ tự Year Month, tỷ lệ phần trăm, slicer
  và đối chiếu tổng Demand / Covered / Open với file gốc trước publish.
- Nếu Desktop báo lỗi, đóng Desktop, thay lại thư mục pages bằng
  backup mà installer tạo. File PBIX gốc không bị thay đổi.
- Nếu muốn bổ sung các measure tùy chọn, tạo từng measure trong
  MasterDemand sau khi mở dự án, kiểm tra kết quả và thêm card nếu cần.
- Nếu định dạng Year Month không được sort theo thời gian trong model
  hiện tại, chỉnh Sort by column bằng cột tháng/năm thích hợp của model.

Tài liệu chính thức về PBIR:
https://learn.microsoft.com/power-bi/developer/projects/projects-report
