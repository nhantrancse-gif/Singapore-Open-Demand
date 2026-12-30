import win32com.client as win32
from pathlib import Path
from dateutil.relativedelta import relativedelta

PASSWORD = "123"

file_path = str(Path("SBM.xlsm").resolve())

excel = None
wb = None

try:

    excel = win32.DispatchEx("Excel.Application")
    excel.Visible = False
    excel.DisplayAlerts = False
    excel.ScreenUpdating = False

    print("Opening:", file_path)

    wb = excel.Workbooks.Open(file_path)

    for ws in wb.Worksheets:

        print(f"\nProcessing: {ws.Name}")

        # Unprotect
        try:
            ws.Unprotect(PASSWORD)
        except Exception as e:
            print("Unprotect error:", e)

        # Xóa cột D
        ws.Columns("D").Delete()

        # Tìm cột Total
        total_col = None

        for col in range(1, ws.UsedRange.Columns.Count + 1):

            val = ws.Cells(1, col).Value

            if str(val).strip().upper() == "TOTAL":
                total_col = col
                break

        if total_col is None:
            raise Exception(
                f"Cannot find Total column in sheet {ws.Name}"
            )

        # Cột tháng cuối hiện tại
        last_month_col = total_col - 1

        last_month = ws.Cells(1, last_month_col).Value

        print("Last month:", last_month)

        new_month = last_month + relativedelta(months=1)

        # Chèn cột mới trước Total
        ws.Columns(total_col).Insert()

        # Copy nguyên cột tháng cuối sang cột mới
        ws.Columns(last_month_col).Copy(
            ws.Columns(total_col)
        )

        # Header tháng mới
        ws.Cells(1, total_col).Value = new_month
        ws.Cells(1, total_col).NumberFormat = "mmm-yy"

        # Sửa công thức Open
        last_row = ws.Cells(
            ws.Rows.Count,
            1
        ).End(-4162).Row  # xlUp

        col_letter = ws.Cells(
            1,
            total_col
        ).Address(False, False).replace("1", "")

        for row in range(2, last_row + 1):

            category = ws.Cells(row, 3).Value

            if category is None:
                continue

            category = str(category).strip().upper()

            if category == "OPEN":

                demand_row = row - 2
                covered_row = row - 1

                ws.Cells(
                    row,
                    total_col
                ).Formula = (
                    f"={col_letter}{demand_row}"
                    f"-{col_letter}{covered_row}"
                )

        # Protect lại
        try:
            ws.Protect(
                Password=PASSWORD,
                AllowFiltering=True,
                AllowSorting=True
            )
        except:
            pass

    excel.CalculateFull()
    wb.Save()

    print("\nDONE")

except Exception as e:
    print("\nERROR:")
    print(e)

finally:

    if wb is not None:
        wb.Close(SaveChanges=True)

    if excel is not None:
        excel.Quit()