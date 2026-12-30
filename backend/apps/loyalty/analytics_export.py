"""ReportLab PDF and OOXML Excel (.xlsx) exporters for Admin Coupon Analytics."""

from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape
import zipfile

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle


def _format_display_date(iso_value: str | None) -> str:
    if not iso_value:
        return "-"
    try:
        parsed = datetime.fromisoformat(iso_value)
        return timezone.localtime(parsed).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(iso_value)[:16]


def build_coupon_analytics_pdf(report: dict) -> bytes:
    """Generate a clean ReportLab landscape A4 PDF report for coupon analytics."""
    buffer = BytesIO()
    page_size = landscape(A4)
    c = canvas.Canvas(buffer, pagesize=page_size)
    width, height = page_size

    summary = report["summary"]
    period_label = (report.get("period") or "all").upper()

    def draw_header() -> float:
        y_pos = height - 38
        c.setFont("Helvetica-Bold", 15)
        c.drawString(36, y_pos, "SmartDine - Admin Coupon Analytics & Reports")
        c.setFont("Helvetica", 9)
        c.drawRightString(
            width - 36,
            y_pos,
            f"Period: {period_label} | Generated: {timezone.localtime().strftime('%Y-%m-%d %H:%M')}",
        )
        y_pos -= 18
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.line(36, y_pos, width - 36, y_pos)
        return y_pos - 16

    y = draw_header()

    # Summary KPI table
    kpi_rows = [
        [
            "Total Coupons",
            "Active Coupons",
            "Used Coupons",
            "Unused Coupons",
            "Paid Redemptions",
            "Total Discount (INR)",
        ],
        [
            str(summary["total_coupons"]),
            str(summary["active_coupons"]),
            str(summary["used_coupons"]),
            str(summary["unused_coupons"]),
            str(summary["completed_usage_count"]),
            f"INR {summary['total_discount_amount']}",
        ],
    ]
    kpi_table = Table(kpi_rows, colWidths=[125, 125, 125, 125, 130, 140])
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f8fafc")),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    _w, kpi_h = kpi_table.wrapOn(c, width - 72, y)
    kpi_table.drawOn(c, 36, y - kpi_h)
    y -= kpi_h + 22

    c.setFont("Helvetica-Bold", 11)
    c.drawString(36, y, "Completed Paid Coupon Usage History")
    y -= 14

    rows = report.get("usage_history") or []
    if not rows:
        c.setFont("Helvetica", 9.5)
        c.drawString(36, y - 8, "No successfully paid coupon usage records found for this period.")
        c.showPage()
        c.save()
        return buffer.getvalue()

    table_header = [
        "Coupon Code",
        "Customer Name",
        "Mobile (Masked)",
        "Order Number",
        "Discount (INR)",
        "Payment Status",
        "Usage Date",
    ]
    col_widths = [145, 130, 105, 115, 95, 85, 95]

    chunk_size = 16
    for idx in range(0, len(rows), chunk_size):
        if idx > 0:
            c.showPage()
            y = draw_header()
            c.setFont("Helvetica-Bold", 11)
            c.drawString(36, y, "Completed Paid Coupon Usage History (Continued)")
            y -= 14

        chunk = rows[idx : idx + chunk_size]
        table_data = [table_header] + [
            [
                str(r["coupon_code"])[:26],
                str(r["customer_name"])[:24],
                str(r["customer_mobile"]),
                str(r["order_number"]),
                f"INR {r['discount_amount']}",
                str(r["payment_status"]),
                _format_display_date(r["usage_date"]),
            ]
            for r in chunk
        ]
        hist_table = Table(table_data, colWidths=col_widths)
        hist_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("ALIGN", (4, 1), (4, -1), "RIGHT"),
                    ("ALIGN", (5, 0), (6, -1), "CENTER"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        _tw, th = hist_table.wrapOn(c, width - 72, y)
        hist_table.drawOn(c, 36, y - th)

    c.showPage()
    c.save()
    return buffer.getvalue()


def _col_letter(col_idx: int) -> str:
    result = ""
    n = col_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def _build_worksheet_xml(rows: list[list]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]
    for r_idx, row in enumerate(rows, start=1):
        lines.append(f'<row r="{r_idx}">')
        style_attr = ' s="1"' if r_idx == 1 else ""
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                lines.append(f'<c r="{ref}"{style_attr}><v>{val}</v></c>')
            else:
                text = escape("" if val is None else str(val))
                lines.append(
                    f'<c r="{ref}" t="inlineStr"{style_attr}><is><t>{text}</t></is></c>'
                )
        lines.append("</row>")
    lines.append("</sheetData></worksheet>")
    return "".join(lines)


def build_coupon_analytics_excel(report: dict) -> bytes:
    """Generate a dependency-free valid .xlsx Excel workbook for Coupon Analytics & Usage History."""
    summary = report["summary"]
    period_label = (report.get("period") or "all").upper()

    summary_rows = [
        ["SmartDine Coupon Analytics Metric", "Value"],
        ["Period Filter", period_label],
        ["Generated At", timezone.localtime().strftime("%Y-%m-%d %H:%M")],
        ["Total Coupons", int(summary["total_coupons"])],
        ["Active Coupons", int(summary["active_coupons"])],
        ["Used Coupons (Paid)", int(summary["used_coupons"])],
        ["Unused Coupons", int(summary["unused_coupons"])],
        ["Completed Paid Usages", int(summary["completed_usage_count"])],
        ["Total Discount Provided (INR)", float(summary["total_discount_amount"])],
    ]

    history_rows = [
        [
            "Coupon Code",
            "Discount Name",
            "Customer Name",
            "Customer Mobile (Masked)",
            "Order Number",
            "Table",
            "Discount Amount (INR)",
            "Payment Status",
            "Usage Date",
        ]
    ]
    for row in report.get("usage_history") or []:
        history_rows.append(
            [
                row["coupon_code"],
                row["discount_name"],
                row["customer_name"],
                row["customer_mobile"],
                row["order_number"],
                row["table_number"],
                float(row["discount_amount"]),
                row["payment_status"],
                _format_display_date(row["usage_date"]),
            ]
        )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        '<sheet name="Coupon Summary" sheetId="1" r:id="rId1"/>'
        '<sheet name="Usage History" sheetId="2" r:id="rId2"/>'
        "</sheets>"
        "</workbook>"
    )

    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="2">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        "</fills>"
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        "</cellXfs>"
        "</styleSheet>"
    )

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", _build_worksheet_xml(summary_rows))
        zf.writestr("xl/worksheets/sheet2.xml", _build_worksheet_xml(history_rows))
    return buffer.getvalue()
