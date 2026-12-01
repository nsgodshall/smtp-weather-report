"""Wraps the report as an email: plain text, plus HTML with the same text in a monospace block and the chart."""

import html
import smtplib
import time
from email.message import EmailMessage

PRE = "font-family:'Courier New',Courier,monospace;font-size:13px;line-height:1.35;white-space:pre-wrap;margin:0;color:#000"
ALERT = "border:2px solid #c00000;padding:8px;margin:0 0 12px 0;max-width:370px"


def to_html(parts, src):
    """parts: list of (kind, text). 'text' and 'alert' are shown as is; 'chart' text names an image;
    'plain' is for the plain-text copy only. src(name) gives the image address."""
    body = []
    for kind, text in parts:
        if kind == "plain":
            continue
        if kind == "chart":
            alt = f"{text.replace('_', ' ')} forecast graph"
            body.append(f'<img src="{src(text)}" width="560" alt="{alt}" style="max-width:100%;height:auto;display:block;margin:0 0 14px 0">')
            continue
        pre = f'<pre style="{PRE}">{html.escape(text)}</pre>'
        body.append(f'<div style="{ALERT}">{pre}</div>' if kind == "alert" else f'{pre}<br>')
    return '<html><body style="background:#fff;margin:0;padding:8px"><div style="max-width:560px">' + "".join(body) + "</div></body></html>"


def to_text(parts):
    return "\n\n".join(text for kind, text in parts if kind != "chart") + "\n"


def build(subject, parts, images, sender, recipient):
    """images: {name: PNG bytes}."""
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, recipient
    msg.set_content(to_text(parts))
    msg.add_alternative(to_html(parts, lambda name: f"cid:{name}"), subtype="html")
    for name, png in images.items():
        msg.get_payload()[1].add_related(png, "image", "png", cid=f"<{name}>")
    return msg


def send(msg, sender, password, waits=(30, 120)):
    """Send, retrying connection trouble. A bad login is not retried."""
    for wait in (*waits, None):
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
                smtp.login(sender, password)
                smtp.send_message(msg)
            return
        except smtplib.SMTPAuthenticationError:
            raise
        except (OSError, smtplib.SMTPException):
            if wait is None:
                raise
            time.sleep(wait)
