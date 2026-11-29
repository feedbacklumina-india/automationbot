"""Stage 6 client: Sends formatted daily brief to the Baileys WhatsApp API."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any, Dict

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import Settings

logger = logging.getLogger(__name__)


class WhatsAppDeliveryError(RuntimeError):
    """Raised when the Baileys service rejects or fails to deliver the report."""


class WhatsAppReportSender:
    """Delivers the daily brief over HTTPS to the Baileys Node.js service."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        retry = Retry(
            total=3,
            backoff_factor=1.5,
            status_forcelist=[502, 503, 504],
            allowed_methods=["GET", "POST"],
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))

    def check_health(self) -> Dict[str, Any]:
        url = f"{self.settings.whatsapp_api_url}/health"
        resp = self.session.get(url, timeout=12)
        resp.raise_for_status()
        return resp.json()

    def send_report(
        self,
        report_text: str,
        report_date: str,
        messages: list[str] | None = None,
    ) -> Dict[str, Any]:
        if not self.settings.whatsapp_target_group_id:
            raise WhatsAppDeliveryError("WHATSAPP_TARGET_GROUP_ID is not configured.")
        if not self.settings.whatsapp_api_secret:
            raise WhatsAppDeliveryError("WHATSAPP_API_SECRET is not configured.")

        url = f"{self.settings.whatsapp_api_url}/api/send-report"
        headers = {
            "Authorization": f"Bearer {self.settings.whatsapp_api_secret}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "groupId": self.settings.whatsapp_target_group_id,
            "reportDate": report_date,
        }
        if messages:
            payload["messages"] = messages
        else:
            payload["message"] = report_text

        try:
            resp = self.session.post(url, json=payload, headers=headers, timeout=120)
            data = resp.json() if resp.content else {}
            if resp.status_code >= 400 or not data.get("ok"):
                raise WhatsAppDeliveryError(
                    f"Baileys API error ({resp.status_code}): {data.get('error') or resp.text}"
                )
            logger.info("WhatsApp report delivered cleanly: %s", data)
            return data
        except WhatsAppDeliveryError:
            raise
        except Exception as exc:
            raise WhatsAppDeliveryError(f"Failed to reach Baileys API at {url}: {exc}") from exc

    def send_pdf(self, pdf_path: Path, caption: str, report_date: str) -> Dict[str, Any]:
        if not self.settings.whatsapp_target_group_id:
            raise WhatsAppDeliveryError("WHATSAPP_TARGET_GROUP_ID is not configured.")
        if not self.settings.whatsapp_api_secret:
            raise WhatsAppDeliveryError("WHATSAPP_API_SECRET is not configured.")

        url = f"{self.settings.whatsapp_api_url}/api/send-pdf"
        headers = {
            "Authorization": f"Bearer {self.settings.whatsapp_api_secret}",
            "Content-Type": "application/json",
        }
        pdf_b64 = base64.b64encode(pdf_path.read_bytes()).decode("ascii")
        payload = {
            "groupId": self.settings.whatsapp_target_group_id,
            "fileName": pdf_path.name,
            "caption": caption,
            "pdfBase64": pdf_b64,
            "reportDate": report_date,
        }
        try:
            resp = self.session.post(url, json=payload, headers=headers, timeout=120)
            data = resp.json() if resp.content else {}
            if resp.status_code >= 400 or not data.get("ok"):
                raise WhatsAppDeliveryError(
                    f"Baileys PDF API error ({resp.status_code}): {data.get('error') or resp.text}"
                )
            logger.info("WhatsApp PDF delivered cleanly: %s", data)
            return data
        except WhatsAppDeliveryError:
            raise
        except Exception as exc:
            raise WhatsAppDeliveryError(f"Failed to send PDF to Baileys API at {url}: {exc}") from exc
