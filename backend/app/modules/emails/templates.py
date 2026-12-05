CONFIRMATION_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
</head>
<body style="margin:0;padding:0;background:#ffffff;font-family:Arial,Helvetica,sans-serif;color:#111111;">
  <div style="max-width:560px;margin:0 auto;padding:36px 20px;">

    <p style="font-size:22px;font-weight:bold;letter-spacing:0.5px;margin:0 0 28px;">Breakout School</p>

    <p style="font-size:16px;line-height:1.7;margin:0 0 18px;">Congratulations, {attendee_name}! &#x1F389; Your seat is confirmed for <strong>{event_short_name}</strong> {event_location} — we're excited to have you in the room.</p>

    <p style="font-size:15px;line-height:1.7;margin:0 0 18px;">{venue_note}</p>

    <table cellpadding="0" cellspacing="0" style="width:100%;margin:24px 0;border-top:1px solid #e5e5e5;border-bottom:1px solid #e5e5e5;">
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Event</td><td style="padding:10px 0;font-size:14px;text-align:right;">{event_full_name}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Date</td><td style="padding:10px 0;font-size:14px;text-align:right;">{event_date}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Venue</td><td style="padding:10px 0;font-size:14px;text-align:right;">{event_venue}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Seat</td><td style="padding:10px 0;font-size:14px;text-align:right;">#{seat_number}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Amount paid</td><td style="padding:10px 0;font-size:14px;text-align:right;">&#x20B9;{amount}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Payment ID</td><td style="padding:10px 0;font-size:14px;text-align:right;">{payment_id}</td></tr>
      <tr><td style="padding:10px 0;font-size:14px;color:#666666;">Order ID</td><td style="padding:10px 0;font-size:14px;text-align:right;">{order_id}</td></tr>
    </table>

    <p style="font-size:14px;line-height:1.7;color:#666666;margin:0 0 6px;">See you there!</p>
    <p style="font-size:14px;line-height:1.7;margin:0 0 24px;"><strong>Team Breakout School</strong></p>

    <p style="font-size:12px;color:#999999;margin:0;">Questions? Just reply to this email.</p>

  </div>
</body>
</html>"""
