import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import requests
from loguru import logger

class NotificationSender:
    @staticmethod
    def send_slack(message: str) -> bool:
        webhook_url = os.getenv("SLACK_WEBHOOK_URL")
        if not webhook_url:
            return False
            
        try:
            payload = {"text": message}
            response = requests.post(webhook_url, json=payload, timeout=10)
            if response.status_code == 200:
                logger.info("Slack notification dispatched successfully.")
                return True
            logger.error(f"Slack webhook error {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Failed sending Slack message: {e}")
        return False

    @staticmethod
    def send_telegram(message: str) -> bool:
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")
        if not bot_token or not chat_id:
            return False
            
        try:
            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            payload = {
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML"
            }
            response = requests.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                logger.info("Telegram message dispatched successfully.")
                return True
            logger.error(f"Telegram API error {response.status_code}: {response.text}")
        except Exception as e:
            logger.error(f"Failed sending Telegram message: {e}")
        return False

    @staticmethod
    def send_email(subject: str, body: str) -> bool:
        from sqlmodel import Session, select
        from utils.database import engine, PlatformSettings
        from utils.security import SessionEncryptor
        
        smtp_server = "smtp.gmail.com"
        smtp_port = 587
        sender = ""
        password = ""
        receiver = ""
        
        try:
            with Session(engine) as session:
                settings = session.exec(select(PlatformSettings)).all()
                settings_dict = {}
                for s in settings:
                    val = s.value
                    if s.is_encrypted:
                        try:
                            val = SessionEncryptor.decrypt_string(s.value)
                        except Exception:
                            pass
                    settings_dict[s.key] = val
                    
                smtp_server = settings_dict.get("email_smtp_server") or os.getenv("EMAIL_SMTP_SERVER", "smtp.gmail.com")
                smtp_port = int(settings_dict.get("email_smtp_port") or os.getenv("EMAIL_SMTP_PORT", "587"))
                sender = settings_dict.get("email_sender") or os.getenv("EMAIL_SENDER", "")
                password = settings_dict.get("email_password") or os.getenv("EMAIL_PASSWORD", "")
                receiver = settings_dict.get("email_receiver") or settings_dict.get("email_admin_recipient") or os.getenv("EMAIL_RECEIVER", "")
        except Exception as e:
            logger.error(f"Error reading email settings from DB: {e}")
        
        if not sender or not password or not receiver:
            return False
            
        try:
            msg = MIMEMultipart()
            msg["From"] = sender
            msg["To"] = receiver
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "html"))
            
            with smtplib.SMTP(smtp_server, smtp_port) as server:
                server.starttls()
                server.login(sender, password)
                server.sendmail(sender, receiver, msg.as_string())
                
            logger.info("SMTP Email alert dispatched successfully.")
            return True
        except Exception as e:
            logger.error(f"Failed sending SMTP email notification: {e}")
        return False

    @classmethod
    def dispatch_summary(cls, stats: dict):
        """Build and dispatch runs stats summary message to all configured alerts channels."""
        msg_text = (
            f"<b>AI Job Apply Automation Summary Run</b>\n"
            f"-----------------------------------------\n"
            f"• Jobs Scraped: {stats.get('scraped', 0)}\n"
            f"• Jobs Matched (&gt;80%): {stats.get('matched', 0)}\n"
            f"• Successfully Applied: {stats.get('applied', 0)}\n"
            f"• Applications Failed: {stats.get('failed', 0)}\n"
            f"• Applications Pending: {stats.get('pending', 0)}\n"
            f"-----------------------------------------\n"
            f"Timestamp: {os.environ.get('CURRENT_TIME', 'Just now')}\n"
        )
        
        # Slack requires standard plaintext or markdown blocks
        cls.send_slack(msg_text.replace("<b>", "*").replace("</b>", "*").replace("<br>", "\n").replace("•", "-"))
        
        # Telegram support HTML tags
        cls.send_telegram(msg_text)
        
        # Send Email report
        email_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; padding: 20px;">
            <h2 style="color: #4CAF50;">AI Job Apply Automation - Daily Execution Summary</h2>
            <hr/>
            <table style="border-collapse: collapse; width: 100%; max-width: 400px;">
                <tr style="background-color: #f2f2f2;"><td style="padding: 8px; border: 1px solid #ddd;"><b>Jobs Scraped</b></td><td style="padding: 8px; border: 1px solid #ddd;">{stats.get('scraped', 0)}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Matched Jobs (&gt;80)</b></td><td style="padding: 8px; border: 1px solid #ddd;">{stats.get('matched', 0)}</td></tr>
                <tr style="background-color: #f2f2f2;"><td style="padding: 8px; border: 1px solid #ddd; color: green;"><b>Applied Successfully</b></td><td style="padding: 8px; border: 1px solid #ddd; color: green;">{stats.get('applied', 0)}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd; color: red;"><b>Failed Applications</b></td><td style="padding: 8px; border: 1px solid #ddd; color: red;">{stats.get('failed', 0)}</td></tr>
                <tr style="background-color: #f2f2f2;"><td style="padding: 8px; border: 1px solid #ddd;"><b>Pending Applications</b></td><td style="padding: 8px; border: 1px solid #ddd;">{stats.get('pending', 0)}</td></tr>
            </table>
            <br/>
            <p style="color: #888; font-size: 12px;">This is an automated system email notification from your Job Apply framework.</p>
        </body>
        </html>
        """
        cls.send_email("AI Job Apply Automation Run Summary", email_body)
