"""Email sender (SMTP) using the renderable HTML report."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from typing import Iterable

from ..core.config import Settings
from ..core.logging import get_logger
from ..models import ReviewResult
from ..reports.report_builder import render_html_report, render_markdown_report

log = get_logger(__name__)


class EmailSender:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_configured(self) -> bool:
        return bool(self.settings.smtp_host and self.settings.smtp_from)

    def send_review_report(
        self,
        recipients: Iterable[str],
        result: ReviewResult,
        template_dir: str = "templates",
        attach_diff: Path | None = None,
    ) -> None:
        recipients = [r for r in recipients if r]
        if not recipients:
            return
        if not self.is_configured():
            log.warning("email.skipped_not_configured")
            return

        subject = (
            f"[AI Review] {result.repo} — {result.issue_count} issues, "
            f"{result.fixed_count} fixed, risk={result.risk.overall_risk if result.risk else 'N/A'}"
        )
        html_body = render_html_report(result, template_dir=template_dir)
        text_body = render_markdown_report(result)

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.settings.smtp_from
        msg["To"] = ", ".join(recipients)
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        if attach_diff and attach_diff.exists():
            with attach_diff.open("rb") as fh:
                data = fh.read()
            msg.add_attachment(data, maintype="text", subtype="x-patch",
                               filename=attach_diff.name)

        if self.settings.smtp_use_tls:
            context = ssl.create_default_context()
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30) as smtp:
                smtp.starttls(context=context)
                if self.settings.smtp_user:
                    smtp.login(self.settings.smtp_user, self.settings.smtp_password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30) as smtp:
                if self.settings.smtp_user:
                    smtp.login(self.settings.smtp_user, self.settings.smtp_password)
                smtp.send_message(msg)
        log.info("email.sent", recipients=recipients, subject=subject)
