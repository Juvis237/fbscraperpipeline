import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
import asyncio

ALERT_TO = os.getenv("SUBLEASA_ALERT_TO")  # default notification target
SMTP_USER = os.getenv("GMAIL_SMTP_USER")   # your gmail
SMTP_PASS = os.getenv("GMAIL_SMTP_PASS")   # app password
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))

FROM_NAME = os.getenv("SUBLEASA_FROM_NAME", "Subleasa Alerts")

MAX_EMAIL_CONCURRENCY = int(os.getenv("SUBLEASA_EMAIL_MAX_CONCURRENCY", "10"))

TEST_EMAILS = [
    "of56950@uga.edu",
    "justinjimawo1@gmail.com",
    "jbm96361@uga.edu"
]

def _safe(s, default=""):
    return s if isinstance(s, str) and s.strip() else default


def build_email(post: dict) -> tuple[str, str, str]:
    """
    Returns: (subject, text_body, html_body)
    """
    user = post.get("user") or {}
    user_id = _safe(user.get("id"), "unknown")
    user_name = _safe(user.get("name"), "Someone")
    url = _safe(post.get("url"), "#")
    group_title = _safe(post.get("groupTitle"), "")
    city = _safe((post.get("_meta") or {}).get("city"), "")

    text = _safe(post.get("text"), "")
    when = _safe(post.get("time"), "")

    subject = f"[Subleasa] New housing request from {user_name}"

    # Plain-text fallback
    text_body = (
        f"New sublessee request detected.\n\n"
        f"Name: {user_name}\n"
        f"Facebook User ID: {user_id}\n"
        f"City tag: {city}\n"
        f"Group: {group_title}\n"
        f"Time: {when}\n"
        f"Post URL: {url}\n\n"
        f"Post text:\n{text}\n"
    )

    # Basic HTML email with a button
    html_body = f"""
    <html>
      <body style="margin:0; padding:0; background:#f6f7fb; font-family: Arial, Helvetica, sans-serif; color:#111827;">
        <div style="max-width:640px; margin:0 auto; padding:24px;">
          <div style="background:#ffffff; border-radius:14px; padding:24px; box-shadow: 0 8px 24px rgba(17,24,39,0.08);">
            <div style="display:flex; align-items:center; gap:12px; margin-bottom:10px;">
              <div style="width:44px; height:44px; border-radius:12px; background:#FFEDD5; display:flex; align-items:center; justify-content:center;">
                <span style="font-size:20px;">🏠</span>
              </div>
              <div>
                <div style="font-size:14px; color:#6B7280;">Subleasa Alert</div>
                <div style="font-size:18px; font-weight:700;">New sublessee request</div>
              </div>
            </div>

            <div style="margin-top:14px; padding:14px; border:1px solid #E5E7EB; border-radius:12px; background:#FAFAFA;">
              <div style="font-size:16px; font-weight:700; margin-bottom:6px;">{user_name}</div>
              <div style="font-size:13px; color:#6B7280; line-height:1.6;">

                {f"<div><b>City tag:</b> {city}</div>" if city else ""}
                {f"<div><b>Group:</b> {group_title}</div>" if group_title else ""}
                {f"<div><b>Time:</b> {when}</div>" if when else ""}
              </div>
            </div>

            <div style="margin-top:14px;">
              <div style="font-size:13px; color:#6B7280; margin-bottom:8px;">Post excerpt</div>
              <div style="white-space:pre-wrap; font-size:14px; line-height:1.6; padding:14px; border-radius:12px; border:1px solid #E5E7EB;">
                {text.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")}
              </div>
            </div>

            <div style="margin-top:18px; display:flex; gap:10px; flex-wrap:wrap;">
              <a href="{url}" target="_blank"
                 style="background:#2563EB; color:#ffffff; text-decoration:none; padding:12px 16px; border-radius:10px; font-weight:700; font-size:14px;">
                View Facebook Post →
              </a>

            </div>
          </div>

          <div style="text-align:center; margin-top:12px; color:#9CA3AF; font-size:12px;">
            © {FROM_NAME} • You can manage subscriptions later (coming soon)
          </div>
        </div>
      </body>
    </html>
    """

    return subject, text_body, html_body


def notify_sublessee(post: dict, to_email: str | None = None) -> None:
    """
    Send a notification email.
    - to_email: override recipient; defaults to env SUBLEASA_ALERT_TO
    """
    recipient = (to_email or ALERT_TO)
    if not recipient:
        raise RuntimeError("Recipient missing: pass to_email or set SUBLEASA_ALERT_TO")

    if not (SMTP_USER and SMTP_PASS):
        raise RuntimeError("Email env vars missing: GMAIL_SMTP_USER, GMAIL_SMTP_PASS")

    subject, text_body, html_body = build_email(post)

    msg = MIMEMultipart("alternative")
    msg["From"] = formataddr((FROM_NAME, SMTP_USER))
    msg["To"] = recipient
    msg["Subject"] = subject

    # Plain-text + HTML (best practice)
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.sendmail(SMTP_USER, [recipient], msg.as_string())

async def send_sublessee_alert_parallel(post: dict) -> None:
    """
    Send the same alert to all TEST_EMAILS in parallel (bounded concurrency).
    notify_sublessee(post, to_email) is blocking (smtplib), so we offload to threads.
    """
    sem = asyncio.Semaphore(max(1, MAX_EMAIL_CONCURRENCY))

    async def _send(email: str):
        async with sem:
            print(f"[EMAIL] → Sending to {email}", flush=True)
            await asyncio.to_thread(notify_sublessee, post, email)
            print(f"[EMAIL] ✓ Sent to {email}", flush=True)

    await asyncio.gather(*[asyncio.create_task(_send(e)) for e in TEST_EMAILS])