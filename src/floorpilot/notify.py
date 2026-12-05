"""Email a report. With no SMTP server configured (or dry_run) the message is
written to disk as .eml, so you can open it in any mail client."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def build(to: list[str], subject: str, body: str, attachments: list[str]) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = os.environ.get("SMTP_FROM", "floorpilot@localhost")
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    for path in attachments:
        p = Path(path)
        maintype, subtype = ("application", "pdf") if p.suffix == ".pdf" else ("text", "markdown")
        msg.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype, filename=p.name)
    return msg


def send(to: list[str], subject: str, body: str, attachments: list[str], out_dir: str | Path,
         dry_run: bool | None = None) -> str:
    """Send through SMTP_HOST (STARTTLS, SMTP_USER / SMTP_PASSWORD) or write an .eml. Returns where it went."""
    msg = build(to, subject, body, attachments)
    host = os.environ.get("SMTP_HOST")
    if dry_run or (dry_run is None and not host):
        path = Path(out_dir) / (Path(attachments[0]).stem + ".eml" if attachments else "message.eml")
        path.write_bytes(bytes(msg))
        return str(path)
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587"))) as smtp:
        smtp.starttls()
        if os.environ.get("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        smtp.send_message(msg)
    return f"smtp://{host} -> {', '.join(to)}"
