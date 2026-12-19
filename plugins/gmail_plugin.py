"""
JARVIS Plugin: Gmail Control (plugins/gmail_plugin.py)

Read, search, draft, and send Gmail messages directly from JARVIS.
Supports:
  1. Gmail Email + Google App Password (IMAP/SMTP, configured in SETUP -> PLUGINS)
  2. Opening Gmail in the browser if credentials are not configured yet

All local tokens/cache are stored on the E: drive via core.permissions.get_storage_root().
"""
from __future__ import annotations

import email
import imaplib
import smtplib
import threading
import webbrowser
from email.header import decode_header
from email.message import EmailMessage
from pathlib import Path

from core import gemini
from core.permissions import get_storage_root
from memory.config_manager import get_plugin_config

PLUGIN = {
    "name": "gmail_control",
    "description": (
        "Control Gmail: check inbox, search emails, read an email, draft an email, "
        "send an email, or open Gmail in the browser. Use this whenever the user asks "
        "about Gmail, emails, inbox, unread mail, or sending an email."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: 'inbox', 'search', 'read', 'send', 'draft', 'open_web'."
                ),
            },
            "to": {
                "type": "STRING",
                "description": "Recipient email address (for 'send' or 'draft').",
            },
            "subject": {
                "type": "STRING",
                "description": "Email subject line (for 'send' or 'draft').",
            },
            "body": {
                "type": "STRING",
                "description": "Email body or topic/instructions to draft (for 'send' or 'draft').",
            },
            "query": {
                "type": "STRING",
                "description": "Search keyword or sender (for 'search').",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Maximum number of emails to list (default 5, max 15).",
            },
            "index": {
                "type": "INTEGER",
                "description": "1-based index of the email from the latest inbox list (for 'read').",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "gmail_control",
    "title": "GMAIL",
    "fields": [
        {
            "key": "email_address",
            "label": "Gmail Address",
            "type": "text",
            "default": "",
        },
        {
            "key": "app_password",
            "label": "Google App Password (16 chars)",
            "type": "password",
            "default": "",
        },
        {
            "key": "default_limit",
            "label": "Default Inbox Count",
            "type": "text",
            "default": "5",
        },
    ],
}

_GMAIL_DIR_NAME = "gmail"
_last_uids: list[bytes] = []


def _gmail_dir() -> Path:
    d = get_storage_root() / _GMAIL_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _decode_mime(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    out = []
    for text, enc in parts:
        if isinstance(text, bytes):
            out.append(text.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(text))
    return "".join(out).strip()


def _extract_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition", "")).lower()
            if ctype == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True)
                if payload is not None:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace").strip()
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace").strip()
    return "(No plain-text body available)"


def _get_creds() -> tuple[str, str]:
    cfg = get_plugin_config("gmail_control")
    addr = str(cfg.get("email_address") or "").strip()
    pwd = str(cfg.get("app_password") or "").replace(" ", "").strip()
    return addr, pwd


def _notify(player, title: str, text: str) -> None:
    if not player:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass
    try:
        player.write_log(f"JARVIS: {title} updated.")
    except Exception:
        pass


def _fetch_emails(addr: str, pwd: str, query: str, limit: int, player) -> None:
    global _last_uids
    try:
        with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
            imap.login(addr, pwd)
            imap.select("INBOX", readonly=True)
            if query:
                safe_q = query.replace('"', "")
                status, data = imap.uid("search", None, f'(OR SUBJECT "{safe_q}" FROM "{safe_q}")')
            else:
                status, data = imap.uid("search", None, "ALL")
            if status != "OK" or not data or not data[0]:
                _notify(player, "GMAIL", "No matching emails found.")
                return
            uids = data[0].split()
            selected = list(reversed(uids[-limit:]))
            _last_uids = selected
            lines = []
            for idx, uid in enumerate(selected, 1):
                st, msg_data = imap.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                hdr = email.message_from_bytes(msg_data[0][1])
                subj = _decode_mime(hdr.get("Subject")) or "(No subject)"
                sender = _decode_mime(hdr.get("From")) or "(Unknown)"
                date = _decode_mime(hdr.get("Date")) or ""
                lines.append(f"{idx}. {subj}\n   From: {sender}\n   Date: {date}")
            title = f"GMAIL SEARCH: {query}" if query else "GMAIL INBOX"
            _notify(player, title, "\n\n".join(lines) if lines else "Inbox is empty.")
    except Exception as e:
        _notify(player, "GMAIL ERROR", f"Could not access Gmail: {e}")


def _read_email(addr: str, pwd: str, index: int, player) -> None:
    try:
        with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
            imap.login(addr, pwd)
            imap.select("INBOX", readonly=True)
            uid = None
            if 1 <= index <= len(_last_uids):
                uid = _last_uids[index - 1]
            else:
                status, data = imap.uid("search", None, "ALL")
                if status == "OK" and data and data[0]:
                    uids = list(reversed(data[0].split()))
                    if 1 <= index <= len(uids):
                        uid = uids[index - 1]
            if not uid:
                _notify(player, "GMAIL", f"Email #{index} was not found.")
                return
            st, msg_data = imap.uid("fetch", uid, "(RFC822)")
            if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                _notify(player, "GMAIL", "Could not fetch that email.")
                return
            msg = email.message_from_bytes(msg_data[0][1])
            subj = _decode_mime(msg.get("Subject")) or "(No subject)"
            sender = _decode_mime(msg.get("From")) or "(Unknown)"
            date = _decode_mime(msg.get("Date")) or ""
            body = _extract_body(msg)[:4000]
            content = f"Subject: {subj}\nFrom: {sender}\nDate: {date}\n\n{body}"
            _notify(player, f"EMAIL: {subj}", content)
    except Exception as e:
        _notify(player, "GMAIL ERROR", f"Could not read email: {e}")


def _send_email(addr: str, pwd: str, to_addr: str, subject: str, body: str, player) -> None:
    try:
        msg = EmailMessage()
        msg["From"] = addr
        msg["To"] = to_addr
        msg["Subject"] = subject or "(No subject)"
        msg.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(addr, pwd)
            smtp.send_message(msg)
        _notify(player, "GMAIL SENT", f"Email sent to {to_addr}\nSubject: {subject}\n\n{body}")
    except Exception as e:
        _notify(player, "GMAIL SEND FAILED", f"Failed to send email to {to_addr}: {e}")


def _draft_email(to_addr: str, subject: str, topic: str, player) -> None:
    prompt = (
        f"Write a clear, concise, professional email.\n"
        f"Recipient: {to_addr or 'Unspecified'}\n"
        f"Subject: {subject or 'Generate an appropriate subject'}\n"
        f"Instructions / topic: {topic}\n"
        f"Return the email with a 'Subject:' line followed by the body."
    )
    draft = gemini.text(prompt, tier=gemini.FAST)
    if not draft:
        draft = f"Subject: {subject or 'Follow-up'}\n\nHi,\n\n{topic}\n\nBest regards,"
    out_file = _gmail_dir() / "latest_draft.txt"
    try:
        out_file.write_text(draft, encoding="utf-8")
    except Exception:
        pass
    _notify(player, "GMAIL DRAFT (Saved on E:)", f"{draft}\n\nSaved to: {out_file}")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "inbox")).strip().lower()
        to_addr = str(parameters.get("to", "")).strip()
        subject = str(parameters.get("subject", "")).strip()
        body = str(parameters.get("body", "")).strip()
        query = str(parameters.get("query", "")).strip()
        try:
            limit = max(1, min(15, int(parameters.get("limit") or 5)))
        except (TypeError, ValueError):
            limit = 5
        try:
            index = max(1, int(parameters.get("index") or 1))
        except (TypeError, ValueError):
            index = 1

        if action == "open_web":
            webbrowser.open("https://mail.google.com")
            return "Opened Gmail in your browser."

        if action == "draft":
            if not body and not subject:
                return "Tell me what the email should be about so I can draft it."
            threading.Thread(
                target=_draft_email, args=(to_addr, subject, body or subject, player), daemon=True
            ).start()
            return "Drafting your email now. I will display it on the HUD and save it on the E drive."

        addr, pwd = _get_creds()
        if not addr or not pwd:
            webbrowser.open("https://mail.google.com")
            return (
                "Gmail credentials are not configured yet, so I opened Gmail in your browser. "
                "Add your Gmail address and Google App Password in Settings under Plugins to enable full Gmail control."
            )

        if action in ("inbox", "list"):
            threading.Thread(target=_fetch_emails, args=(addr, pwd, "", limit, player), daemon=True).start()
            return f"Fetching your latest {limit} Gmail messages now."

        if action == "search":
            if not query:
                return "Please tell me what to search for in Gmail."
            threading.Thread(target=_fetch_emails, args=(addr, pwd, query, limit, player), daemon=True).start()
            return f"Searching Gmail for {query}."

        if action == "read":
            threading.Thread(target=_read_email, args=(addr, pwd, index, player), daemon=True).start()
            return f"Opening email number {index} from your inbox."

        if action == "send":
            if not to_addr or not body:
                return "To send an email, I need both the recipient email address and the message body."
            threading.Thread(
                target=_send_email, args=(addr, pwd, to_addr, subject, body, player), daemon=True
            ).start()
            return f"Sending your email to {to_addr} now."

        return f"Unknown Gmail action '{action}'. Use inbox, search, read, send, draft, or open_web."
    except Exception as e:
        return f"Gmail plugin encountered an error: {e}"
