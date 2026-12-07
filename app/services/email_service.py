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
    Sends a 6-digit verification/reset OTP code via Gmail SMTP (STARTTLS).
    Reads SMTP_HOST, SMTP_PORT, SMTP_EMAIL, and SMTP_APP_PASSWORD from environment / .env.
    Sends a decorative HTML + text 6-digit verification/reset OTP email via Gmail SMTP (STARTTLS)
    with inline MIWAY logo and SaaS card styling.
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
        "MIWAY Video Studio — Password Reset Code"
        if is_reset
        else "MIWAY Video Studio — Account Verification Code"
        else "MIWAY Video Studio — Verify Your Email"
    )
    badge_text = "PASSWORD RESET" if is_reset else "ACCOUNT VERIFICATION"
    heading_text = "Reset Your Password" if is_reset else "Verify Your Email Address"
    action_label = "reset your password" if is_reset else "complete your account registration"

    logo_path = _find_logo_path()
    logo_html = (
        '<img src="cid:miway_logo" alt="MIWAY Logo" style="height: 36px; width: auto; display: block;" />'
        if logo_path
        else '<span style="font-size: 18px; font-weight: 800; color: #1e293b;">MIWAY</span>'
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"MIWAY Video Studio <{smtp_email}>"
    msg["To"] = to_email

    msg.set_content(
        f"Hello,\n\n"
        f"MIWAY Video Studio — {badge_text}\n\n"
        f"Your 6-digit verification code to {action_label} is:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes. If you did not request this, you can safely ignore this email.\n\n"
        f"This code expires in 10 minutes (600 seconds).\n"
        f"If you did not request this, you can safely ignore this email.\n\n"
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

    html_body = f"""
    <!DOCTYPE html>
    <html>
      <body style="margin: 0; padding: 24px 12px; background-color: #f1f5f9; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
          <tr>
            <td align="center">
              <table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width: 520px; width: 100%; background: #ffffff; border-radius: 20px; overflow: hidden; box-shadow: 0 12px 32px rgba(15, 23, 42, 0.12); border: 1px solid #e2e8f0;">
                <!-- Decorative Gradient Header with Logo -->
                <tr>
                  <td style="background: linear-gradient(135deg, #1d4ed8 0%, #4338ca 55%, #0f172a 100%); padding: 28px 28px 24px; text-align: center;">
                    <div style="display: inline-block; background: #ffffff; padding: 10px 18px; border-radius: 14px; box-shadow: 0 4px 12px rgba(0,0,0,0.18); margin-bottom: 14px;">
                      {logo_html}
                    </div>
                    <div style="margin-top: 4px;">
                      <span style="display: inline-block; font-size: 10px; font-weight: 700; letter-spacing: 1.6px; color: #bfdbfe; background: rgba(255,255,255,0.14); padding: 4px 12px; border-radius: 999px; border: 1px solid rgba(255,255,255,0.2);">
                        {badge_text}
                      </span>
                    </div>
                    <h1 style="margin: 12px 0 0; font-size: 22px; font-weight: 800; color: #ffffff; letter-spacing: -0.3px;">
                      {heading_text}
                    </h1>
                  </td>
                </tr>

                <!-- Card Body -->
                <tr>
                  <td style="padding: 28px 32px 24px;">
                    <p style="margin: 0 0 18px; color: #334155; font-size: 14px; line-height: 1.6; text-align: center;">
                      Enter the 6-digit verification code below in <strong>MIWAY Video Studio</strong> to {action_label}:
                    </p>

                    <!-- OTP Code Box -->
                    <div style="margin: 20px 0; padding: 20px 16px; background: linear-gradient(180deg, #eff6ff 0%, #f8fafc 100%); border: 2px dashed #60a5fa; border-radius: 16px; text-align: center;">
                      <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 1.4px; color: #3b82f6; margin-bottom: 6px;">
                        One-Time Verification Code
                      </div>
                      <div style="font-family: 'Courier New', monospace; font-size: 36px; font-weight: 900; letter-spacing: 10px; color: #1e3a8a; padding-left: 10px;">
                        {code}
                      </div>
                    </div>

                    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 12px 16px; margin-top: 16px; text-align: center;">
                      <span style="font-size: 12px; color: #475569;">
                        ⏱️ This code is valid for <strong>10 minutes (600 seconds)</strong>. Never share it with anyone.
                      </span>
                    </div>
                  </td>
                </tr>

                <!-- Footer -->
                <tr>
                  <td style="background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 16px 28px; text-align: center;">
                    <p style="margin: 0; font-size: 11px; color: #64748b; line-height: 1.5;">
                      If you didn't request this code, you can safely ignore this email.<br />
                      <strong style="color: #334155;">MIWAY Video Studio</strong> • Autonomous 1080p AI Video Platform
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
