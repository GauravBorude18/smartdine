"""ReportLab PDF generators for A4 Tax Invoices and 80mm Thermal Receipts."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from .models import Invoice


def build_a4_invoice_pdf(invoice: Invoice) -> bytes:
    """Render an A4 GST invoice PDF preserving immutable invoice snapshots."""
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 42

    # Header
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, y, invoice.restaurant_name_snapshot)
    y -= 16
    c.setFont("Helvetica", 9)
    if invoice.restaurant_address_snapshot:
        c.drawString(40, y, invoice.restaurant_address_snapshot[:95])
        y -= 13
    if invoice.restaurant_phone_snapshot or invoice.restaurant_gstin_snapshot:
        meta = []
        if invoice.restaurant_phone_snapshot:
            meta.append(f"Phone: {invoice.restaurant_phone_snapshot}")
        if invoice.restaurant_gstin_snapshot:
            meta.append(f"GSTIN: {invoice.restaurant_gstin_snapshot}")
        c.drawString(40, y, " | ".join(meta))
        y -= 18

    c.setStrokeColor(colors.HexColor("#cbd5e1"))
    c.line(40, y, width - 40, y)
    y -= 20

    # Invoice & Customer Details
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, y, f"TAX INVOICE: {invoice.invoice_number}")
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(width - 40, y, f"STATUS: {invoice.payment_status}")
    y -= 16

    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Table: {invoice.table_number_snapshot}")
    c.drawRightString(width - 40, y, f"Date: {invoice.created_at.strftime('%Y-%m-%d %H:%M')}")
    y -= 13

    cust_line = f"Customer: {invoice.customer_name_snapshot or 'Guest'}"
    if invoice.customer_mobile_snapshot:
        cust_line += f" ({invoice.customer_mobile_snapshot})"
    c.drawString(40, y, cust_line)
    y -= 13

    orders_line = ", ".join(invoice.order_numbers_snapshot or [])
    c.drawString(40, y, f"Orders: {orders_line}")
    y -= 20

    # Items Table
    rows = [["Item", "Qty", "Price", "Taxable", "GST", "Total"]]
    for item in invoice.items_snapshot or []:
        gst_amt = float(item.get("cgst_amount", 0)) + float(item.get("sgst_amount", 0))
        total_with_tax = float(item.get("taxable_amount", 0)) + gst_amt
        rows.append(
            [
                str(item.get("name", ""))[:32],
                str(item.get("quantity", 1)),
                f"INR {item.get('unit_price', '0.00')}",
                f"INR {item.get('taxable_amount', '0.00')}",
                f"{item.get('gst_rate', '0.00')}%",
                f"INR {total_with_tax:.2f}",
            ]
        )

    table = Table(rows, colWidths=[195, 35, 70, 75, 55, 85])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ]
        )
    )
    _tw, th = table.wrapOn(c, width - 80, y)
    table.drawOn(c, 40, y - th)
    y = y - th - 22

    # Summary Totals
    summary_x_label = width - 220
    summary_x_val = width - 40
    lines = [
        ("Subtotal:", f"INR {invoice.subtotal}"),
        ("Discount:", f"-INR {invoice.discount_amount}"),
    ]
    if getattr(invoice, "points_discount_amount", 0) and float(invoice.points_discount_amount) > 0:
        lines.append((f"Reward Points ({invoice.points_redeemed} pts):", f"-INR {invoice.points_discount_amount}"))
    lines.extend(
        [
            ("Taxable Amount:", f"INR {invoice.taxable_amount}"),
            (f"CGST ({invoice.cgst_rate}%):", f"INR {invoice.cgst_amount}"),
            (f"SGST ({invoice.sgst_rate}%):", f"INR {invoice.sgst_amount}"),
        ]
    )
    c.setFont("Helvetica", 9.5)
    for lbl, val in lines:
        c.drawString(summary_x_label, y, lbl)
        c.drawRightString(summary_x_val, y, val)
        y -= 14

    c.setFont("Helvetica-Bold", 11)
    c.drawString(summary_x_label, y, "Grand Total:")
    c.drawRightString(summary_x_val, y, f"INR {invoice.grand_total}")
    y -= 16

    c.setFont("Helvetica", 9.5)
    c.drawString(summary_x_label, y, "Paid Amount:")
    c.drawRightString(summary_x_val, y, f"INR {invoice.paid_amount}")
    y -= 14

    c.setFont("Helvetica-Bold", 10)
    c.drawString(summary_x_label, y, "Outstanding Balance:")
    c.drawRightString(summary_x_val, y, f"INR {invoice.outstanding_amount}")
    y -= 28

    c.setFont("Helvetica-Oblique", 8.5)
    c.drawCentredString(width / 2, max(36, y), "Thank you for dining with SmartDine!")

    c.showPage()
    c.save()
    return buffer.getvalue()


def build_thermal_receipt_pdf(invoice: Invoice) -> bytes:
    """Render an 80mm thermal POS receipt PDF."""
    items = invoice.items_snapshot or []
    receipt_width = 80 * mm
    receipt_height = max(145 * mm, (105 + len(items) * 8) * mm)

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(receipt_width, receipt_height))
    y = receipt_height - 10 * mm

    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(receipt_width / 2, y, invoice.restaurant_name_snapshot[:28])
    y -= 4.5 * mm

    c.setFont("Helvetica", 7.5)
    if invoice.restaurant_gstin_snapshot:
        c.drawCentredString(receipt_width / 2, y, f"GSTIN: {invoice.restaurant_gstin_snapshot}")
        y -= 4 * mm

    c.drawCentredString(
        receipt_width / 2,
        y,
        f"{invoice.invoice_number} | Tbl {invoice.table_number_snapshot}",
    )
    y -= 4 * mm
    c.drawCentredString(
        receipt_width / 2,
        y,
        f"{invoice.customer_name_snapshot or 'Guest'} | {invoice.payment_status}",
    )
    y -= 4.5 * mm
    c.line(4 * mm, y, receipt_width - 4 * mm, y)
    y -= 4.5 * mm

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(4 * mm, y, "Item")
    c.drawRightString(receipt_width - 4 * mm, y, "Amt")
    y -= 4 * mm

    c.setFont("Helvetica", 7.5)
    for item in items:
        label = f"{item.get('quantity', 1)}x {str(item.get('name', ''))[:20]}"
        c.drawString(4 * mm, y, label)
        c.drawRightString(receipt_width - 4 * mm, y, f"{item.get('line_total', '0.00')}")
        y -= 4 * mm

    c.line(4 * mm, y, receipt_width - 4 * mm, y)
    y -= 4.5 * mm

    totals = [
        ("Subtotal", f"{invoice.subtotal}"),
        ("Discount", f"-{invoice.discount_amount}"),
    ]
    if getattr(invoice, "points_discount_amount", 0) and float(invoice.points_discount_amount) > 0:
        totals.append((f"Points ({invoice.points_redeemed})", f"-{invoice.points_discount_amount}"))
    totals.extend(
        [
            ("Taxable", f"{invoice.taxable_amount}"),
            ("CGST", f"{invoice.cgst_amount}"),
            ("SGST", f"{invoice.sgst_amount}"),
        ]
    )
    for lbl, val in totals:
        c.drawString(4 * mm, y, lbl)
        c.drawRightString(receipt_width - 4 * mm, y, val)
        y -= 3.8 * mm

    c.setFont("Helvetica-Bold", 9)
    c.drawString(4 * mm, y, "TOTAL")
    c.drawRightString(receipt_width - 4 * mm, y, f"INR {invoice.grand_total}")
    y -= 4.5 * mm

    c.setFont("Helvetica", 7.5)
    c.drawString(4 * mm, y, "Paid")
    c.drawRightString(receipt_width - 4 * mm, y, f"INR {invoice.paid_amount}")
    y -= 3.8 * mm
    c.drawString(4 * mm, y, "Due")
    c.drawRightString(receipt_width - 4 * mm, y, f"INR {invoice.outstanding_amount}")
    y -= 6 * mm

    c.drawCentredString(receipt_width / 2, y, "Thank you for visiting SmartDine!")
    c.showPage()
    c.save()
    return buffer.getvalue()
