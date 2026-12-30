from openpyxl import load_workbook
from copy import copy
from datetime import datetime
from dateutil.relativedelta import relativedelta
import os

file_path = r"SBM.xlsm"

wb = load_workbook(file_path, keep_vba=True)

for ws in wb.worksheets:

    # Xóa cột D
    ws.delete_cols(4)

    # Chèn cột O
    ws.insert_cols(15)

    # Copy toàn bộ format từ N sang O
    for row in range(1, ws.max_row + 1):

        src = ws.cell(row=row, column=14)  # N
        dst = ws.cell(row=row, column=15)  # O

        if src.has_style:
            dst.font = copy(src.font)
            dst.fill = copy(src.fill)
            dst.border = copy(src.border)
            dst.alignment = copy(src.alignment)
            dst.number_format = copy(src.number_format)
            dst.protection = copy(src.protection)

    # Copy độ rộng cột
    ws.column_dimensions["O"].width = ws.column_dimensions["N"].width

    # Header O1 = current month + 12 months
    new_month = (datetime.today() + relativedelta(months=12)).strftime("%b-%y")
    ws["O1"] = new_month

    # Clear dữ liệu từ O2 xuống dưới
    for row in range(2, ws.max_row + 1):
        ws.cell(row=row, column=15).value = None

output_file = file_path.replace(".xlsm", "_updated.xlsm")
wb.save(output_file)

print(f"Done: {output_file}")