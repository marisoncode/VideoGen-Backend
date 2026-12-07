import os
import smtplib
from email.message import EmailMessage
from app.core.config import settings


def _find_logo_path() -> str:
    candidates = [
        os.path.join(settings.PROJECT_ROOT, "frontend", "public", "miway-logo.png"),
        os.path.join(settings.BASE_DIR, "app", "assets", "miway-logo.png"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return ""


def send_otp_email(to_email: str, code: str, purpose: str = "register") -> None:
    """
    Sends a modern Poppins-styled HTML + text 6-digit OTP email via Gmail SMTP (STARTTLS)
    with inline MIWAY logo and 3-minute expiry.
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
        "MIWAY Video Studio — Password Reset Code"
        if is_reset
        else "MIWAY Video Studio — Verify Your Email"
    )
    badge_text = "PASSWORD RESET" if is_reset else "EMAIL VERIFICATION"
    heading_text = "Reset Your Password" if is_reset else "Verify Your Email"
    action_label = "reset your password" if is_reset else "complete your registration"

    logo_path = _find_logo_path()
    logo_html = (
        '<img src="cid:miway_logo" alt="MIWAY Logo" style="height: 34px; width: auto; display: block;" />'
        if logo_path
        else '<span style="font-family: \'Poppins\', Arial, sans-serif; font-size: 18px; font-weight: 800; color: #0f172a;">MIWAY</span>'
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"MIWAY Video Studio <{smtp_email}>"
    msg["To"] = to_email

    msg.set_content(
        f"MIWAY Video Studio — {badge_text}\n\n"
        f"Your 6-digit verification code to {action_label} is:\n\n"
        f"    {code}\n\n"
        f"This code expires in 3 minutes (180 seconds).\n"
        f"If you did not request this, you can safely ignore this email.\n\n"
        f"— MIWAY Video Studio"
    )

    font_stack = "'Poppins', 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
    spaced_digits = "".join(
        f'<span style="display: inline-block; width: 42px; height: 52px; line-height: 52px; margin: 0 4px; background: #ffffff; border: 1.5px solid #c7d2fe; border-radius: 12px; font-family: {font_stack}; font-size: 26px; font-weight: 700; color: #1e3a8a; box-shadow: 0 2px 6px rgba(30, 58, 138, 0.08); text-align: center;">{ch}</span>'
        for ch in str(code).strip()
    )

    html_body = f"""
    <!DOCTYPE html>
    <html>
      <head>
        <meta charset="utf-8" />
        <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
      </head>
      <body style="margin: 0; padding: 28px 14px; background-color: #eef2ff; font-family: {font_stack};">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
          <tr>
            <td align="center">
              <table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width: 520px; width: 100%; background: #ffffff; border-radius: 24px; overflow: hidden; box-shadow: 0 18px 40px rgba(15, 23, 42, 0.12); border: 1px solid #e2e8f0; font-family: {font_stack};">
                <!-- Header Banner -->
                <tr>
                  <td style="background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 52%, #4338ca 100%); padding: 30px 28px 26px; text-align: center;">
                    <div style="display: inline-block; background: #ffffff; padding: 10px 20px; border-radius: 14px; box-shadow: 0 6px 18px rgba(0, 0, 0, 0.22); margin-bottom: 16px;">
                      {logo_html}
                    </div>
                    <div>
                      <span style="display: inline-block; font-family: {font_stack}; font-size: 10px; font-weight: 700; letter-spacing: 1.8px; color: #e0e7ff; background: rgba(255, 255, 255, 0.14); padding: 5px 14px; border-radius: 999px; border: 1px solid rgba(255, 255, 255, 0.24);">
                        {badge_text}
                      </span>
                    </div>
                    <h1 style="margin: 14px 0 0; font-family: {font_stack}; font-size: 23px; font-weight: 700; color: #ffffff; letter-spacing: -0.2px;">
                      {heading_text}
                    </h1>
                  </td>
                </tr>

                <!-- Card Body -->
                <tr>
                  <td style="padding: 30px 30px 26px; font-family: {font_stack};">
                    <p style="margin: 0 0 22px; color: #475569; font-size: 14px; font-weight: 400; line-height: 1.65; text-align: center;">
                      Use this one-time verification code in <strong style="color: #0f172a; font-weight: 600;">MIWAY Video Studio</strong> to {action_label}:
                    </p>

                    <!-- Individual Digit Pill Card -->
                    <div style="margin: 18px 0 22px; padding: 22px 12px; background: linear-gradient(180deg, #f8fafc 0%, #eef2ff 100%); border: 1px solid #dbeafe; border-radius: 18px; text-align: center;">
                      <div style="font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 1.5px; color: #4f46e5; margin-bottom: 12px;">
                        6-Digit Verification Code
                      </div>
                      <div style="white-space: nowrap;">
                        {spaced_digits}
                      </div>
                    </div>

                    <div style="background: #fffbeb; border: 1px solid #fde68a; border-radius: 12px; padding: 12px 16px; text-align: center;">
                      <span style="font-size: 12px; font-weight: 500; color: #92400e;">
                        ⏱️ Expires in <strong>3 minutes (180 seconds)</strong> — keep this code private.
                      </span>
                    </div>
                  </td>
                </tr>

                <!-- Footer -->
                <tr>
                  <td style="background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 18px 28px; text-align: center; font-family: {font_stack};">
                    <p style="margin: 0; font-size: 11px; color: #64748b; line-height: 1.6;">
                      Didn't request this? You can safely ignore this message.<br />
                      <strong style="color: #1e293b; font-weight: 600;">MIWAY Video Studio</strong> • Autonomous 1080p AI Video Platform
                    </p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </body>
    </html>
    """

    msg.add_alternative(html_body, subtype="html")
    if logo_path:
        try:
            with open(logo_path, "rb") as img_f:
                msg.get_payload()[1].add_related(
                    img_f.read(),
                    maintype="image",
                    subtype="png",
                    cid="miway_logo",
                    filename="miway-logo.png",
                )
        except Exception as e:
            print(f"[EmailService] Inline logo attach skipped: {e}")

    with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
        server.starttls()
        server.login(smtp_email, smtp_pass)
        server.send_message(msg)
