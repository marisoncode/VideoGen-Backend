import os
import socket
import smtplib
from email.message import EmailMessage
import requests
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


def _resolve_ipv4(host: str, port: int) -> str:
    """Resolves host strictly to IPv4 so Render/cloud containers don't fail on IPv6 Errno 101."""
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        if infos:
            return infos[0][4][0]
    except Exception:
        pass
    return host


def _build_html_card(code: str, badge_text: str, heading_text: str, action_label: str, use_cid_logo: bool = True) -> str:
    font_stack = "'Poppins', 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
    logo_html = (
        '<img src="cid:miway_logo" alt="MIWAY Logo" style="height: 34px; width: auto; display: block;" />'
        if use_cid_logo
        else '<span style="font-family: \'Poppins\', Arial, sans-serif; font-size: 18px; font-weight: 800; color: #0f172a; letter-spacing: 0.5px;">MIWAY <span style="color: #2563eb;">Studio</span></span>'
    )
    spaced_digits = "".join(
        f'<span style="display: inline-block; width: 42px; height: 52px; line-height: 52px; margin: 0 4px; background: #ffffff; border: 1.5px solid #c7d2fe; border-radius: 12px; font-family: {font_stack}; font-size: 26px; font-weight: 700; color: #1e3a8a; box-shadow: 0 2px 6px rgba(30, 58, 138, 0.08); text-align: center;">{ch}</span>'
        for ch in str(code).strip()
    )

    return f"""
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
                <tr>
                  <td style="padding: 30px 30px 26px; font-family: {font_stack};">
                    <p style="margin: 0 0 22px; color: #475569; font-size: 14px; font-weight: 400; line-height: 1.65; text-align: center;">
                      Use this one-time verification code in <strong style="color: #0f172a; font-weight: 600;">MIWAY Video Studio</strong> to {action_label}:
                    </p>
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


def send_otp_email(to_email: str, code: str, purpose: str = "register") -> None:
    """
    Sends a modern Poppins-styled 6-digit OTP email.
    Priority:
      1. Brevo HTTPS API (BREVO_API_KEY) — port 443, never blocked on Render Free Tier
      2. Resend HTTPS API (RESEND_API_KEY) — port 443, never blocked on Render Free Tier
      3. Gmail SMTP over IPv4-only (port 587 STARTTLS, fallback to port 465 SSL)
    """
    from dotenv import load_dotenv
    load_dotenv(os.path.join(settings.BASE_DIR, ".env"), override=True)

    is_reset = purpose in ("reset_password", "forgot_password")
    subject = (
        "MIWAY Video Studio — Password Reset Code"
        if is_reset
        else "MIWAY Video Studio — Verify Your Email"
    )
    badge_text = "PASSWORD RESET" if is_reset else "EMAIL VERIFICATION"
    heading_text = "Reset Your Password" if is_reset else "Verify Your Email"
    action_label = "reset your password" if is_reset else "complete your registration"

    smtp_email = os.getenv("SMTP_EMAIL", "").strip()
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    resend_key = os.getenv("RESEND_API_KEY", "").strip()

    # 1. Brevo HTTPS Email API (port 443)
    if brevo_key:
        sender_email = os.getenv("BREVO_SENDER_EMAIL", "").strip() or smtp_email or "noreply@miwaystudio.com"
        html_api = _build_html_card(code, badge_text, heading_text, action_label, use_cid_logo=False)
        res = requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": brevo_key, "Content-Type": "application/json"},
            json={
                "sender": {"name": "MIWAY Video Studio", "email": sender_email},
                "to": [{"email": to_email}],
                "subject": subject,
                "htmlContent": html_api,
            },
            timeout=20,
        )
        if res.status_code in (200, 201, 202):
            return
        raise ValueError(f"Brevo email API failed (HTTP {res.status_code}): {res.text[:160]}")

    # 2. Resend HTTPS Email API (port 443)
    if resend_key:
        from_addr = os.getenv("RESEND_FROM_EMAIL", "").strip() or "MIWAY Video Studio <onboarding@resend.dev>"
        html_api = _build_html_card(code, badge_text, heading_text, action_label, use_cid_logo=False)
        res = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json={
                "from": from_addr,
                "to": [to_email],
                "subject": subject,
                "html": html_api,
            },
            timeout=20,
        )
        if res.status_code in (200, 201):
            return
        raise ValueError(f"Resend email API failed (HTTP {res.status_code}): {res.text[:160]}")

    # 3. IPv4-only SMTP (587 STARTTLS -> 465 SSL)
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "587") or 587)
    smtp_pass = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "").strip()

    if not smtp_email:
        raise ValueError("SMTP_EMAIL is not configured in environment variables.")
    if not smtp_pass:
        raise ValueError("SMTP_APP_PASSWORD is not configured in environment variables.")

    logo_path = _find_logo_path()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"MIWAY Video Studio <{smtp_email}>"
    msg["To"] = to_email
    msg.set_content(
        f"MIWAY Video Studio — {badge_text}\n\n"
        f"Your 6-digit verification code to {action_label} is:\n\n"
        f"    {code}\n\n"
        f"This code expires in 3 minutes (180 seconds).\n"
    )
    html_body = _build_html_card(code, badge_text, heading_text, action_label, use_cid_logo=bool(logo_path))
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

    # Force IPv4 resolution so containers without IPv6 don't fail with [Errno 101]
    ipv4_host = _resolve_ipv4(smtp_host, smtp_port)
    last_err = None
    try:
        with smtplib.SMTP(ipv4_host, smtp_port, timeout=15) as server:
            server.ehlo(smtp_host)
            server.starttls()
            server.ehlo(smtp_host)
            server.login(smtp_email, smtp_pass)
            server.send_message(msg)
            return
    except Exception as e:
        last_err = e

    # Fallback to SMTP over SSL port 465 (IPv4)
    try:
        ipv4_465 = _resolve_ipv4(smtp_host, 465)
        with smtplib.SMTP_SSL(ipv4_465, 465, timeout=15) as server:
            server.login(smtp_email, smtp_pass)
            server.send_message(msg)
            return
    except Exception as e2:
        raise ValueError(
            f"Email delivery blocked on this host ({last_err} / SSL: {e2}). "
            "On Render Free Tier, set BREVO_API_KEY or RESEND_API_KEY in Environment Variables (uses HTTPS port 443)."
        )
