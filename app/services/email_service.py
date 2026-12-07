import os
import smtplib
from email.message import EmailMessage
from app.core.config import settings


def send_otp_email(to_email: str, code: str, purpose: str = "register") -> None:
    """
    Sends a 6-digit verification/reset OTP code via Gmail SMTP (STARTTLS).
    Reads SMTP_HOST, SMTP_PORT, SMTP_EMAIL, and SMTP_APP_PASSWORD from environment / .env.
    """
    from dotenv import load_dotenv
    load_dotenv(os.path.join(settings.BASE_DIR, ".env"), override=True)

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "587") or 587)
    smtp_email = os.getenv("SMTP_EMAIL", "").strip()
    smtp_pass = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "").strip()

    if not smtp_email:
        raise ValueError("SMTP_EMAIL is not configured in backend/.env yet. Please set your Gmail sender address.")
    if not smtp_pass:
        raise ValueError("SMTP_APP_PASSWORD is not configured in backend/.env.")

    is_reset = purpose in ("reset_password", "forgot_password")
    subject = (
        "MIWAY Video Studio — Password Reset Verification Code"
        if is_reset
        else "MIWAY Video Studio — Account Verification Code"
    )
    action_label = "reset your password" if is_reset else "complete your account registration"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"MIWAY Video Studio <{smtp_email}>"
    msg["To"] = to_email

    msg.set_content(
        f"Hello,\n\n"
        f"Your 6-digit verification code to {action_label} is:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes. If you did not request this, you can safely ignore this email.\n\n"
        f"— MIWAY Video Studio"
    )

    msg.add_alternative(
        f"""
        <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px;">
          <h2 style="margin: 0 0 12px; color: #0f172a;">MIWAY Video Studio</h2>
          <p style="color: #475569; font-size: 14px; line-height: 1.5;">
            Use the 6-digit verification code below to {action_label}:
          </p>
          <div style="margin: 20px 0; padding: 16px; background: #f1f5f9; border-radius: 10px; text-align: center; font-size: 28px; font-weight: bold; letter-spacing: 6px; color: #1d4ed8;">
            {code}
          </div>
          <p style="color: #64748b; font-size: 12px;">
            This code expires in 10 minutes. If you did not request this, please ignore this email.
          </p>
        </div>
        """,
        subtype="html",
    )

    with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
        server.starttls()
        server.login(smtp_email, smtp_pass)
        server.send_message(msg)
