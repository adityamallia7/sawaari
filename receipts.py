"""
receipts.py - builds the payment receipt, saves it, and emails it.

1. build_receipt()  -> an HTML bill (looks good in a browser AND in email apps)
2. build_pdf()      -> the same bill as a PDF (attached to the email), drawn with ReportLab
3. save_receipt()   -> writes receipts/receipt_<id>.html and .pdf, returns the HTML path
4. send_receipt()   -> emails it through Gmail (only if email_settings.py is filled in)

Email uses Gmail's SMTP server with an "App Password" (a 16-letter password Google gives
you for one app). Your normal Gmail password won't work and should never go in code.
"""

import html
import os
import smtplib
import ssl
from email.message import EmailMessage

try:
    from email_settings import APP_PASSWORD, SENDER_EMAIL
except ImportError:
    SENDER_EMAIL = APP_PASSWORD = ""

try:  # PDF support is optional: without ReportLab, receipts are HTML-only
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader, simpleSplit
    from reportlab.pdfgen import canvas as pdf_canvas
except ImportError:
    pdf_canvas = None

RECEIPT_DIR = "receipts"


def email_enabled():
    return bool(SENDER_EMAIL and APP_PASSWORD)


def build_receipt(r):
    """r: dict with pid, paid_at, customer, customer_id, provider, provider_label, vehicle, kind,
    pickup, dest, km, rate, base, offer, disc, discount_amt, gst_amt, total, method."""
    e = {k: html.escape(str(v)) for k, v in r.items()}  # never put raw text into HTML
    ride = "Cab" if r["kind"] == "car" else "Bike / Scooter"
    rows = [
        ("Base fare", f"{e['km']} km × ₹{e['rate']}/km", f"₹{r['base']:.2f}"),
        (f"{e['offer']} discount", f"{int(r['disc'] * 100)}%", f"−₹{r['discount_amt']:.2f}"),
        ("GST", "5%", f"+₹{r['gst_amt']:.2f}"),
    ]
    colours = ["#F5F5F5", "#22C55E", "#F472B6"]  # base, discount (green), GST (pink)
    row_html = "".join(
        f'<tr><td style="padding:8px 0;color:#F5F5F5">{a}</td><td style="padding:8px 0;color:#9CA3AF">{b}</td>'
        f'<td style="padding:8px 0;text-align:right;color:{colours[i]}">{c}</td></tr>' for i, (a, b, c) in enumerate(rows))
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Sawaari receipt {e['pid']}</title></head>
<body style="margin:0;padding:24px;background:#0B0B0F;font-family:Segoe UI,Arial,sans-serif">
<table role="presentation" width="100%" style="max-width:560px;margin:auto;background:#121212;border-radius:18px;overflow:hidden">
<tr><td style="background-color:#E52E71;background-image:linear-gradient(135deg,#FF8A00,#E52E71,#7F00FF);padding:26px 28px;color:#fff">
  <div style="font-size:30px;font-weight:800;letter-spacing:1px">SAWAARI</div>
  <div style="font-size:14px;opacity:.9">Payment receipt</div>
</td></tr>
<tr><td style="padding:18px 20px 6px">
  <div style="background:#1E1E24;border-radius:14px;padding:18px 20px">
    <span style="background:#22C55E;color:#052E16;font-weight:800;padding:4px 12px;border-radius:999px;font-size:12px">PAID ✓</span>
    <div style="font-size:36px;font-weight:800;color:#FFC107;margin:10px 0 2px">₹{r['total']:.2f}</div>
    <div style="color:#9CA3AF;font-size:13px">Paid by {e['method']} · {e['paid_at']}</div>
  </div>
</td></tr>
<tr><td style="padding:6px 20px">
  <div style="background:#1E1E24;border-radius:14px;padding:16px 20px">
    <div style="font-weight:700;color:#F5F5F5;margin-bottom:8px">{ride} trip
      <span style="float:right;color:#60A5FA">{e['km']} km</span></div>
    <div style="color:#F5F5F5"><span style="color:#22C55E">●</span> {e['pickup']}</div>
    <div style="color:#F5F5F5;margin-top:6px"><span style="color:#EF4444">●</span> {e['dest']}</div>
  </div>
</td></tr>
<tr><td style="padding:6px 20px">
  <div style="background:#1E1E24;border-radius:14px;padding:12px 20px">
  <table width="100%" style="font-size:14px;border-collapse:collapse">{row_html}
    <tr><td colspan="3" style="border-top:2px solid #FFC107;padding-top:10px"></td></tr>
    <tr><td style="font-weight:800;color:#F5F5F5">Total</td><td></td>
        <td style="text-align:right;font-weight:800;color:#FFC107">₹{r['total']:.2f}</td></tr>
  </table></div>
</td></tr>
<tr><td style="padding:6px 20px 18px">
  <div style="background:#1E1E24;border-radius:14px;padding:12px 20px">
  <table width="100%" style="font-size:13px;color:#9CA3AF">
    <tr><td style="padding:3px 0">Receipt / Booking ID</td><td style="text-align:right;color:#FFC107"><b>{e['pid']}</b></td></tr>
    <tr><td style="padding:3px 0">Customer</td><td style="text-align:right;color:#F5F5F5">{e['customer']} (ID {e['customer_id']})</td></tr>
    <tr><td style="padding:3px 0">{e['provider_label']}</td><td style="text-align:right;color:#F5F5F5">{e['provider']}</td></tr>
    <tr><td style="padding:3px 0">Vehicle</td><td style="text-align:right;color:#F5F5F5">{e['vehicle']}</td></tr>
  </table></div>
</td></tr>
<tr><td style="height:5px;background-color:#7F00FF;background-image:linear-gradient(90deg,#FF8A00,#E52E71,#7F00FF,#3A86FF,#22C55E,#FFC107)"></td></tr>
<tr><td style="background:#0B0B0F;color:#FFC107;padding:14px 28px;font-size:12px;text-align:center">
  Thank you for riding with Sawaari · <span style="color:#9CA3AF">This is a computer-generated receipt.</span>
</td></tr>
</table></body></html>"""


def receipt_text(r):
    """Plain-text version for email apps that don't show HTML."""
    return (f"SAWAARI - Payment receipt\n\nReceipt / Booking ID: {r['pid']}\nPaid: Rs {r['total']:.2f} by {r['method']}"
            f" on {r['paid_at']}\nTrip: {r['pickup']} -> {r['dest']} ({r['km']} km)\n"
            f"Base Rs {r['base']:.2f} | {r['offer']} discount -Rs {r['discount_amt']:.2f} | GST +Rs {r['gst_amt']:.2f}\n"
            f"Customer: {r['customer']} | {r['provider_label']}: {r['provider']} | Vehicle: {r['vehicle']}\n")


def build_pdf(r, path):
    """Dark, colourful bill on an A5 page. Uses 'Rs.' because the built-in PDF fonts have no ₹ sign."""
    if pdf_canvas is None:
        return None
    W, H = A5
    c = pdf_canvas.Canvas(path, pagesize=A5)
    c.setTitle(f"Sawaari receipt {r['pid']}")
    m = 12 * mm                      # page margin
    BG, CARD, TEXT, MUTED = "#121212", "#1E1E24", "#F5F5F5", "#9CA3AF"
    YELLOW, GREEN, PINK, BLUE = "#FFC107", "#22C55E", "#F472B6", "#60A5FA"

    def fill(colour):
        c.setFillColor(HexColor(colour))

    def card(top, height):
        """Rounded dark card; returns its top edge for laying out the text inside."""
        fill(CARD)
        c.roundRect(m, top - height, W - 2 * m, height, 4 * mm, stroke=0, fill=1)
        return top

    fill(BG)
    c.rect(0, 0, W, H, stroke=0, fill=1)                       # dark page

    # gradient header (orange -> pink -> purple), clipped to the header area
    c.saveState()
    clip = c.beginPath()
    clip.rect(0, H - 36 * mm, W, 36 * mm)
    c.clipPath(clip, stroke=0, fill=0)
    c.linearGradient(0, H, W, H - 36 * mm, (HexColor("#FF8A00"), HexColor("#E52E71"), HexColor("#7F00FF")),
                     extend=True)
    c.restoreState()
    fill("#FFFFFF")
    c.setFont("Helvetica-Bold", 26)
    c.drawString(m + 2 * mm, H - 17 * mm, "SAWAARI")
    c.setFont("Helvetica", 11)
    c.drawString(m + 2 * mm, H - 24.5 * mm, "Payment receipt")
    try:
        import assets
        car = assets.vehicle("car", YELLOW if r["kind"] == "car" else "#4FC3F7", 400) if r["kind"] == "car" \
            else assets.vehicle("scooter", "#4FC3F7", 400)
        img_h = 21 * mm if r["kind"] == "car" else 26 * mm
        c.drawImage(ImageReader(car), W - m - 44 * mm, H - 33 * mm, width=44 * mm, height=img_h, mask="auto")
    except Exception:  # noqa: BLE001 - decoration only
        pass

    # amount card
    top = card(H - 42 * mm, 30 * mm)
    fill(GREEN)
    c.roundRect(m + 6 * mm, top - 10 * mm, 22 * mm, 6.5 * mm, 3.2 * mm, stroke=0, fill=1)
    fill("#052E16")
    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(m + 17 * mm, top - 8 * mm, "PAID")
    fill(YELLOW)
    c.setFont("Helvetica-Bold", 26)
    c.drawString(m + 6 * mm, top - 20.5 * mm, f"Rs. {r['total']:.2f}")
    fill(MUTED)
    c.setFont("Helvetica", 9)
    c.drawString(m + 6 * mm, top - 26.5 * mm, f"Paid by {r['method']}  |  {r['paid_at']}")

    # trip card (place names wrap onto extra lines if long)
    text_w = W - 2 * m - 18 * mm
    pick = simpleSplit(str(r["pickup"]), "Helvetica", 10, text_w)
    drop = simpleSplit(str(r["dest"]), "Helvetica", 10, text_w)
    height = 24 * mm + (len(pick) + len(drop) - 2) * 4.5 * mm
    top = card(H - 76 * mm, height)
    fill(TEXT)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(m + 6 * mm, top - 8 * mm, ("Cab" if r["kind"] == "car" else "Bike / Scooter") + " trip")
    fill(BLUE)
    c.drawRightString(W - m - 6 * mm, top - 8 * mm, f"{r['km']} km")
    y = top - 14.5 * mm
    c.setFont("Helvetica", 10)
    for dot, lines in ((GREEN, pick), ("#EF4444", drop)):
        fill(dot)
        c.circle(m + 8 * mm, y + 1.2 * mm, 1.5 * mm, stroke=0, fill=1)
        fill(TEXT)
        for i, line in enumerate(lines):
            c.drawString(m + 12 * mm, y - i * 4.5 * mm, line)
        y -= (len(lines)) * 4.5 * mm + 2 * mm

    # fare card
    top = card(H - 76 * mm - height - 5 * mm, 38 * mm)
    rows = [("Base fare", f"{r['km']} km x Rs. {r['rate']}", f"Rs. {r['base']:.2f}", TEXT),
            (f"{r['offer']} discount", f"{int(r['disc'] * 100)}% off", f"- Rs. {r['discount_amt']:.2f}", GREEN),
            ("GST", "5%", f"+ Rs. {r['gst_amt']:.2f}", PINK)]
    y = top - 8 * mm
    c.setFont("Helvetica", 10)
    for name, detail, amount, colour in rows:
        fill(TEXT)
        c.drawString(m + 6 * mm, y, name)
        fill(MUTED)
        c.drawString(m + 46 * mm, y, detail)
        fill(colour)
        c.drawRightString(W - m - 6 * mm, y, amount)
        y -= 6.5 * mm
    c.setStrokeColor(HexColor(YELLOW))
    c.setLineWidth(1.2)
    c.line(m + 6 * mm, y + 2.5 * mm, W - m - 6 * mm, y + 2.5 * mm)
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 13)
    fill(TEXT)
    c.drawString(m + 6 * mm, y, "Total")
    fill(YELLOW)
    c.drawRightString(W - m - 6 * mm, y, f"Rs. {r['total']:.2f}")

    # details card
    top = card(H - 76 * mm - height - 48 * mm, 30 * mm)
    details = [("Receipt / Booking ID", r["pid"], YELLOW), ("Customer", f"{r['customer']} (ID {r['customer_id']})", TEXT),
               (r["provider_label"], r["provider"], TEXT), ("Vehicle", r["vehicle"], TEXT)]
    y = top - 7.5 * mm
    c.setFont("Helvetica", 9.5)
    for name, value, colour in details:
        fill(MUTED)
        c.drawString(m + 6 * mm, y, name)
        fill(colour)
        c.drawRightString(W - m - 6 * mm, y, str(value)[:58])
        y -= 6 * mm

    # footer: thin rainbow stripe + thank-you line
    stripe = ["#FF8A00", "#E52E71", "#7F00FF", "#3A86FF", "#22C55E", "#FFC107"]
    for i, colour in enumerate(stripe):
        fill(colour)
        c.rect(i * W / len(stripe), 12 * mm, W / len(stripe) + 0.5, 1.2 * mm, stroke=0, fill=1)
    fill(YELLOW)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(W / 2, 6 * mm, "Thank you for riding with Sawaari")
    fill(MUTED)
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(W / 2, 2.5 * mm, "This is a computer-generated receipt.")
    c.showPage()
    c.save()
    return path


def _paths(pid):
    base = os.path.abspath(os.path.join(RECEIPT_DIR, f"receipt_{pid}"))
    return base + ".html", base + ".pdf"


def save_receipt(r):
    """Save the HTML receipt (and the PDF if ReportLab is installed). Returns the HTML path."""
    os.makedirs(RECEIPT_DIR, exist_ok=True)
    html_path, pdf_path = _paths(r["pid"])
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(build_receipt(r))
    try:
        build_pdf(r, pdf_path)
    except Exception as e:  # noqa: BLE001 - a PDF problem must never block the payment
        print("PDF receipt failed:", e)
    return html_path


def send_receipt(r, recipients):
    """Email the receipt to each address separately (so nobody sees the other's email).
    Returns the list of addresses it was sent to. Raises on failure (wrong app password, no internet)."""
    recipients = [a for a in dict.fromkeys(recipients) if a and "@" in a]
    if not (email_enabled() and recipients):
        return []
    html_body, text_body = build_receipt(r), receipt_text(r)
    pdf_path = _paths(r["pid"])[1]
    pdf_bytes = open(pdf_path, "rb").read() if os.path.exists(pdf_path) else None
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=20) as server:
        server.login(SENDER_EMAIL, APP_PASSWORD)
        for address in recipients:
            msg = EmailMessage()
            msg["Subject"] = f"Sawaari receipt {r['pid']} - Rs {r['total']:.2f} paid"
            msg["From"] = f"Sawaari <{SENDER_EMAIL}>"
            msg["To"] = address
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            if pdf_bytes:  # the bill as a PDF attachment
                msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf",
                                   filename=f"Sawaari_receipt_{r['pid']}.pdf")
            server.send_message(msg)
    return recipients


# ---------------------------------------------------------------- ride notifications
def _send_simple(address, subject, html_body, text_body):
    """Send one email (no attachment). Returns [address] if sent, [] if email is off or no address."""
    if not (email_enabled() and address and "@" in address):
        return []
    context = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=20) as server:
        server.login(SENDER_EMAIL, APP_PASSWORD)
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, f"Sawaari <{SENDER_EMAIL}>", address
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
        server.send_message(msg)
    return [address]


def _note_html(title, colour, lines, footer):
    """Dark notification email: coloured header + a card of (label, value) lines."""
    rows = "".join(f'<tr><td style="padding:6px 0;color:#9CA3AF">{html.escape(str(a))}</td>'
                   f'<td style="padding:6px 0;text-align:right;color:#F5F5F5">{html.escape(str(b))}</td></tr>'
                   for a, b in lines)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#0B0B0F;font-family:Segoe UI,Arial,sans-serif">
<table role="presentation" width="100%" style="max-width:560px;margin:auto;background:#121212;border-radius:18px;overflow:hidden">
<tr><td style="background:{colour};padding:22px 28px;color:#fff">
  <div style="font-size:26px;font-weight:800">SAWAARI</div>
  <div style="font-size:16px;margin-top:4px">{html.escape(title)}</div></td></tr>
<tr><td style="padding:18px 20px"><div style="background:#1E1E24;border-radius:14px;padding:12px 20px">
  <table width="100%" style="font-size:14px">{rows}</table></div>
  <p style="color:#FFC107;font-size:14px;margin:16px 4px 0">{html.escape(footer)}</p></td></tr>
<tr><td style="height:5px;background-color:#7F00FF;background-image:linear-gradient(90deg,#FF8A00,#E52E71,#7F00FF,#3A86FF,#22C55E,#FFC107)"></td></tr>
</table></body></html>"""


def send_ride_request(info, driver_email):
    """New booking -> tell the driver/owner where to go. info: pid, kind, pickup, dest, km, fare,
    customer, customer_phone, vehicle, booked_at."""
    what = "cab" if info["kind"] == "car" else "two-wheeler"
    lines = [("Booking ID", info["pid"]), ("Pickup", info["pickup"]), ("Destination", info["dest"]),
             ("Distance", f"{info['km']} km"), ("Fare (incl. GST)", f"Rs {info['fare']:.2f}"),
             ("Customer", info["customer"]), ("Customer phone", info["customer_phone"]),
             ("Vehicle", info["vehicle"]), ("Booked at", info["booked_at"])]
    footer = "Open the Sawaari app > Dashboard > Ride requests to Accept or Decline this ride."
    text = f"New Sawaari {what} request {info['pid']}\n" + "\n".join(f"{a}: {b}" for a, b in lines) + "\n\n" + footer
    return _send_simple(driver_email, f"New ride request {info['pid']}: {info['pickup']} -> {info['dest']}",
                        _note_html(f"New {what} ride request", "#E52E71", lines, footer), text)


def send_ride_status(info, customer_email, accepted):
    """Driver accepted/declined -> tell the customer."""
    if accepted:
        title, colour = "Your ride is confirmed!", "#16A34A"
        footer = f"{info['driver']} is on the way. You can pay from My rides after the trip."
    else:
        title, colour = "Your ride was declined", "#DC2626"
        footer = ("Sorry! Open the Sawaari app > My rides and press 'Book another' - your pickup and "
                  "destination are filled in for you, so you can pick a different vehicle in one click.")
    lines = [("Booking ID", info["pid"]), ("Pickup", info["pickup"]), ("Destination", info["dest"]),
             ("Driver / owner", info["driver"]), ("Contact", info["driver_phone"]), ("Vehicle", info["vehicle"])]
    text = f"{title}\n" + "\n".join(f"{a}: {b}" for a, b in lines) + "\n\n" + footer
    return _send_simple(customer_email, f"Sawaari {info['pid']}: {title}", _note_html(title, colour, lines, footer), text)
