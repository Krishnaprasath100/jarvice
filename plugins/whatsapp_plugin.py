"""
JARVIS Plugin: WhatsApp Control (plugins/whatsapp_plugin.py)

Open WhatsApp, manage quick contacts (stored on E: drive), draft messages with Gemini,
open direct chats by phone number, or send messages via WhatsApp Desktop / WhatsApp Web.
"""
from __future__ import annotations

import json
import os
import re
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from core import gemini
from core.permissions import get_storage_root
from memory.config_manager import get_plugin_config

PLUGIN = {
    "name": "whatsapp_control",
    "description": (
        "Dedicated WhatsApp plugin: open WhatsApp Desktop or WhatsApp Web, open a direct "
        "chat by phone number or saved contact name, send a WhatsApp message, draft a "
        "WhatsApp reply, or save/list WhatsApp contacts on the E drive. Use this when the "
        "user specifically mentions WhatsApp contacts, WhatsApp Web, or drafting/sending on WhatsApp."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: 'open', 'open_chat', 'send', 'draft', 'save_contact', 'list_contacts'."
                ),
            },
            "contact": {
                "type": "STRING",
                "description": "Contact name or phone number with country code (e.g. '+919876543210').",
            },
            "phone": {
                "type": "STRING",
                "description": "Phone number with country code (used when saving a contact).",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to send or topic to draft.",
            },
            "mode": {
                "type": "STRING",
                "description": "Optional: 'desktop' or 'web'. Defaults to plugin setting.",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "whatsapp_control",
    "title": "WHATSAPP",
    "fields": [
        {
            "key": "default_mode",
            "label": "Default Mode",
            "type": "choice",
            "options": ["desktop", "web"],
            "default": "desktop",
        },
        {
            "key": "default_country_code",
            "label": "Default Country Code (e.g. 91)",
            "type": "text",
            "default": "91",
        },
    ],
}


def _contacts_file() -> Path:
    d = get_storage_root() / "whatsapp"
    d.mkdir(parents=True, exist_ok=True)
    return d / "contacts.json"


def _load_contacts() -> dict[str, str]:
    f = _contacts_file()
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_contacts(contacts: dict[str, str]) -> None:
    _contacts_file().write_text(json.dumps(contacts, indent=2), encoding="utf-8")


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if not digits:
        return ""
    cfg = get_plugin_config("whatsapp_control")
    cc = re.sub(r"\D+", "", str(cfg.get("default_country_code") or "91"))
    if len(digits) == 10 and cc:
        return cc + digits
    return digits


def _resolve_phone(contact: str) -> str:
    contacts = _load_contacts()
    for name, num in contacts.items():
        if name.lower() == contact.lower():
            return _normalize_phone(num)
    if re.search(r"\d{7,}", contact):
        return _normalize_phone(contact)
    return ""


def _open_uri(uri: str) -> None:
    if os.name == "nt" and uri.startswith("whatsapp://"):
        os.startfile(uri)  # type: ignore[attr-defined]
    else:
        webbrowser.open(uri)


def _send_via_action(contact: str, message: str, player) -> None:
    try:
        from actions.send_message import send_message
        result = send_message(
            parameters={"receiver": contact, "message_text": message, "platform": "whatsapp"},
            player=player,
        )
        if player:
            try:
                player.write_log(f"JARVIS: WhatsApp -> {result}")
            except Exception:
                pass
    except Exception as e:
        if player:
            try:
                player.write_log(f"JARVIS: WhatsApp send error: {e}")
            except Exception:
                pass


def _draft_worker(contact: str, topic: str, player) -> None:
    prompt = (
        f"Write a natural, concise WhatsApp message to {contact or 'a contact'}.\n"
        f"Topic / intent: {topic}\n"
        f"Return only the message text."
    )
    text = gemini.text(prompt, tier=gemini.FAST) or topic
    try:
        import pyperclip
        pyperclip.copy(text)
    except Exception:
        pass
    if player:
        try:
            player.show_content(f"WHATSAPP DRAFT -> {contact or 'CONTACT'}", f"{text}\n\n(Copied to clipboard)")
        except Exception:
            pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action", "open")).strip().lower()
        contact = str(parameters.get("contact", "")).strip()
        phone = str(parameters.get("phone", "")).strip()
        message = str(parameters.get("message", "")).strip()
        cfg = get_plugin_config("whatsapp_control")
        mode = str(parameters.get("mode") or cfg.get("default_mode") or "desktop").strip().lower()

        if action == "save_contact":
            if not contact or not phone:
                return "Please provide both a contact name and a phone number to save."
            norm = _normalize_phone(phone)
            if not norm:
                return "That does not look like a valid phone number."
            contacts = _load_contacts()
            contacts[contact] = norm
            _save_contacts(contacts)
            return f"Saved WhatsApp contact {contact} on the E drive."

        if action == "list_contacts":
            contacts = _load_contacts()
            if not contacts:
                return "You have no saved WhatsApp contacts yet."
            text = "\n".join(f"- {k}: +{v}" for k, v in sorted(contacts.items()))
            if player:
                try:
                    player.show_content("WHATSAPP CONTACTS", text)
                except Exception:
                    pass
            return f"You have {len(contacts)} saved WhatsApp contacts. Displayed on the HUD."

        if action == "draft":
            if not message:
                return "Tell me what you want the WhatsApp message to say."
            threading.Thread(target=_draft_worker, args=(contact, message, player), daemon=True).start()
            return "Drafting your WhatsApp message now."

        if action == "open":
            if mode == "web":
                webbrowser.open("https://web.whatsapp.com")
                return "Opened WhatsApp Web."
            try:
                _open_uri("whatsapp://")
                return "Opened WhatsApp Desktop."
            except Exception:
                webbrowser.open("https://web.whatsapp.com")
                return "Opened WhatsApp Web."

        if action == "open_chat":
            num = _resolve_phone(contact or phone)
            if not num:
                return f"I don't have a phone number for '{contact}'. Give me the number or save the contact first."
            qs = f"&text={urllib.parse.quote(message)}" if message else ""
            if mode == "web":
                webbrowser.open(f"https://web.whatsapp.com/send?phone={num}{qs}")
            else:
                try:
                    _open_uri(f"whatsapp://send?phone={num}{qs}")
                except Exception:
                    webbrowser.open(f"https://wa.me/{num}" + (f"?text={urllib.parse.quote(message)}" if message else ""))
            return f"Opened WhatsApp chat for {contact or num}."

        if action == "send":
            if not contact or not message:
                return "I need both the contact name or number and the message to send on WhatsApp."
            num = _resolve_phone(contact)
            if num and mode == "web":
                webbrowser.open(f"https://web.whatsapp.com/send?phone={num}&text={urllib.parse.quote(message)}")
                return f"Opened WhatsApp Web with your message ready for {contact}."
            threading.Thread(target=_send_via_action, args=(contact, message, player), daemon=True).start()
            return f"Sending your WhatsApp message to {contact} now."

        return f"Unknown WhatsApp action '{action}'. Use open, open_chat, send, draft, save_contact, or list_contacts."
    except Exception as e:
        return f"WhatsApp plugin failed: {e}"
