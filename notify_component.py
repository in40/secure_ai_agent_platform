"""Notify: уведомления email / мессенджер «Команда» (VK WorkSpace Bot API) / произвольный HTTP.

Секреты — только из env:
  NOTIFY__SMTP_HOST, NOTIFY__SMTP_PORT (465/587), NOTIFY__SMTP_USER, NOTIFY__SMTP_PASSWORD,
  NOTIFY__SMTP_FROM, NOTIFY__SMTP_SSL (true|false)
  NOTIFY__KOMANDA_URL   (по умолчанию https://api.teams.vk.com/app/bots/v1/sendMessage)
  NOTIFY__KOMANDA_TOKEN (токен бота от @Metabot)
Для http-канала url/метод/заголовки задаются в полях ноды (секреты — через env-подстановку
в виде ${ENV_NAME} в заголовках).
"""

import json
import os
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import DropdownInput, MessageTextInput, StrInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


def _expand_env(value: str) -> str:
    return re.sub(r"\$\{(\w+)}", lambda m: os.environ.get(m.group(1), ""), value or "")


def send_email(to: str, subject: str, body: str, attach: str = "") -> str:
    host = os.environ.get("NOTIFY__SMTP_HOST")
    if not host:
        msg = "NOTIFY__SMTP_HOST не задан"
        raise RuntimeError(msg)
    port = int(os.environ.get("NOTIFY__SMTP_PORT", "465"))
    use_ssl = os.environ.get("NOTIFY__SMTP_SSL", "true").lower() in ("1", "true")
    mail = EmailMessage()
    mail["From"] = os.environ.get("NOTIFY__SMTP_FROM", os.environ.get("NOTIFY__SMTP_USER", ""))
    mail["To"] = to
    mail["Subject"] = subject
    mail.set_content(body)
    if attach and Path(attach).is_file():
        mail.add_attachment(
            Path(attach).read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=Path(attach).name,
        )
    cls = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
    with cls(host, port, timeout=30) as smtp:
        if not use_ssl:
            smtp.starttls()
        user = os.environ.get("NOTIFY__SMTP_USER")
        if user:
            smtp.login(user, os.environ.get("NOTIFY__SMTP_PASSWORD", ""))
        smtp.send_message(mail)
    return f"email sent to {to}"


def send_komanda(chat_id: str, text: str) -> str:
    import httpx

    token = os.environ.get("NOTIFY__KOMANDA_TOKEN")
    if not token:
        msg = "NOTIFY__KOMANDA_TOKEN не задан"
        raise RuntimeError(msg)
    url = os.environ.get("NOTIFY__KOMANDA_URL", "https://api.teams.vk.com/app/bots/v1/sendMessage")
    r = httpx.post(url, params={"access_token": token}, json={"chatId": chat_id, "text": text}, timeout=30)
    if r.status_code >= 400:
        msg = f"Команда API {r.status_code}: {r.text[:200]}"
        raise RuntimeError(msg)
    return f"komanda sent to chat {chat_id}"


def send_http(url: str, method: str, headers: str, body: str) -> str:
    import httpx

    hdrs = {k: _expand_env(v) for k, v in json.loads(headers or "{}").items()}
    r = httpx.request(method.upper(), url, headers=hdrs, content=body.encode("utf-8"), timeout=30)
    if r.status_code >= 400:
        msg = f"HTTP {r.status_code}: {r.text[:200]}"
        raise RuntimeError(msg)
    return f"http {method.upper()} {url} -> {r.status_code}"


class Notify(Component):
    display_name = "Notify"
    description = "Уведомления: email (SMTP), мессенджер «Команда» (VK WorkSpace bot), произвольный HTTP (SMS-шлюз)."
    name = "Notify"

    inputs = [
        DropdownInput(name="channel", display_name="Канал", options=["email", "komanda", "http"], value="email"),
        StrInput(name="target", display_name="Кому", info="email — адрес; komanda — chatId; http — URL."),
        StrInput(name="subject", display_name="Тема (email)"),
        MessageTextInput(name="body", display_name="Текст / JSON-тело для http", required=True),
        StrInput(name="attach_path", display_name="Файл вложения (email, путь на сервере)"),
        StrInput(name="http_method", display_name="HTTP-метод", value="POST"),
        StrInput(name="http_headers", display_name="HTTP-заголовки (JSON)", info='Значения вида "${ENV_NAME}" подставляются из env.'),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
    ]

    def build_message(self) -> Message:
        try:
            if self.channel == "email":
                result = send_email(self.target, self.subject or "Уведомление", self.body, self.attach_path or "")
            elif self.channel == "komanda":
                result = send_komanda(self.target, self.body)
            else:
                result = send_http(self.target, self.http_method or "POST", self.http_headers or "{}", self.body)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Ошибка отправки ({self.channel}): {type(exc).__name__}: {str(exc)[:300]}", error=True)
        return Message(text=result)
