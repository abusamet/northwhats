# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""NorthWhats core: compliant WhatsApp Cloud API marketing platform toolkit.

Compliance first: opt-in only, approved templates outside the 24-hour
customer-service window, opt-out honoured everywhere, rate limits respected.
No spam, no ban evasion, no unofficial automation.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import urllib.parse
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone

NAVY = "#0A1F44"
GOLD = "#C9A227"

# ---------------------------------------------------------------- phones
def normalize_phone(raw: str, default_country: str = "880") -> str:
    """Normalize to digits-only international format (no +)."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:  # BD local 01XXXXXXXXX
        digits = default_country + digits[1:]
    return digits

def is_valid_phone(raw: str) -> bool:
    d = normalize_phone(raw)
    return 8 <= len(d) <= 15 and d.isdigit()

def mask_phone(raw: str, visible: int = 3) -> str:
    """Phone masking for privacy/compliance: +8801*****820 style."""
    d = normalize_phone(raw)
    if len(d) <= visible + 2:
        return "*" * len(d)
    return f"+{d[:4]}{'*' * (len(d) - 4 - visible)}{d[-visible:]}"

# ---------------------------------------------------------------- contacts
@dataclass
class Contact:
    phone: str
    name: str = ""
    opt_in: bool = False
    tags: list = field(default_factory=list)
    language: str = "en"
    variables: dict = field(default_factory=dict)
    last_inbound_at: str = ""  # ISO timestamp of last customer message

    def __post_init__(self):
        self.phone = normalize_phone(self.phone)

    def within_24h(self, now: datetime | None = None) -> bool:
        if not self.last_inbound_at:
            return False
        now = now or datetime.now(timezone.utc)
        try:
            last = datetime.fromisoformat(self.last_inbound_at.replace("Z", "+00:00"))
        except ValueError:
            return False
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        return now - last <= timedelta(hours=24)

class ContactList:
    def __init__(self, name: str = "default"):
        self.name = name
        self.contacts: dict[str, Contact] = {}

    def add(self, contact: Contact) -> Contact:
        self.contacts[contact.phone] = contact
        return contact

    def opt_out(self, phone: str) -> bool:
        c = self.contacts.get(normalize_phone(phone))
        if c:
            c.opt_in = False
            return True
        return False

    def opt_in(self, phone: str) -> bool:
        c = self.contacts.get(normalize_phone(phone))
        if c:
            c.opt_in = True
            return True
        return False

    def eligible(self, tag: str = "") -> list:
        return [c for c in self.contacts.values()
                if c.opt_in and (not tag or tag in c.tags)]

    def __len__(self):
        return len(self.contacts)

def contacts_to_csv(contacts) -> str:
    """Google Sheets compatible CSV export (masked option via mask_phone)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["phone", "name", "opt_in", "tags", "language"])
    for c in contacts:
        w.writerow([c.phone, c.name, str(c.opt_in).lower(), "|".join(c.tags), c.language])
    return buf.getvalue()

def contacts_from_csv(text: str) -> list:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        phone = (row.get("phone") or "").strip()
        if not is_valid_phone(phone):
            continue
        out.append(Contact(
            phone=phone, name=(row.get("name") or "").strip(),
            opt_in=(row.get("opt_in") or "").strip().lower() in ("true", "1", "yes"),
            tags=[t for t in (row.get("tags") or "").split("|") if t],
            language=(row.get("language") or "en").strip() or "en"))
    return out

# ---------------------------------------------------------------- templates
TEMPLATE_STATES = ("draft", "pending", "approved", "rejected", "paused")
TEMPLATE_CATEGORIES = ("marketing", "utility", "authentication")

@dataclass
class Template:
    name: str
    body: str
    category: str = "marketing"
    language: str = "en"
    status: str = "draft"

    @property
    def variables(self) -> list:
        return sorted(set(re.findall(r"\{\{(\d+)\}\}", self.body)), key=int)

    def render(self, values) -> str:
        text = self.body
        if isinstance(values, dict):
            vals = [values.get(v, values.get(int(v), "")) for v in self.variables]
        else:
            vals = list(values)
        for var, val in zip(self.variables, vals):
            text = text.replace("{{" + var + "}}", str(val))
        return text

    def submit(self):
        if self.category not in TEMPLATE_CATEGORIES:
            raise ValueError(f"bad category {self.category}")
        self.status = "pending"
        return self

    def approve(self):
        self.status = "approved"
        return self

    def reject(self):
        self.status = "rejected"
        return self

    @property
    def sendable(self) -> bool:
        return self.status == "approved"

class TemplateManager:
    def __init__(self):
        self.templates: dict[str, Template] = {}

    def add(self, t: Template) -> Template:
        self.templates[t.name] = t
        return t

    def get(self, name: str):
        return self.templates.get(name)

    def approved(self) -> list:
        return [t for t in self.templates.values() if t.sendable]

# ---------------------------------------------------------------- personalise
def personalise(text: str, contact: Contact) -> str:
    """Replace {name}, {phone_masked} and custom {variables}."""
    values = {"name": contact.name or "there",
              "phone": contact.phone,
              "phone_masked": mask_phone(contact.phone)}
    values.update(contact.variables)
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), text)

# ---------------------------------------------------------------- campaigns
@dataclass
class Campaign:
    name: str
    template: Template
    rate_per_minute: int = 60
    tag: str = ""

    def plan(self, contact_list: ContactList, start: datetime | None = None) -> dict:
        """Schedule opt-in contacts respecting rate limit. Never sends."""
        if not self.template.sendable:
            raise ValueError("template must be approved before campaign")
        start = start or datetime.now(timezone.utc)
        eligible = contact_list.eligible(self.tag)
        skipped = len(contact_list) - len(eligible)
        batches = []
        per_batch = max(1, self.rate_per_minute)
        for i in range(0, len(eligible), per_batch):
            chunk = eligible[i:i + per_batch]
            batches.append({
                "at": (start + timedelta(minutes=i // per_batch)).isoformat(),
                "recipients": [c.phone for c in chunk],
                "messages": [self.template.render(
                    [personalise("{" + v + "}", c) if False else
                     c.variables.get(v, c.name if v == "1" else "") for v in self.template.variables])
                    if self.template.variables else self.template.body for c in chunk],
            })
        return {"campaign": self.name, "eligible": len(eligible),
                "skipped_not_opted_in_or_tag": skipped, "batches": batches,
                "estimated_minutes": len(batches)}

def campaign_report(sent: int, delivered: int, read: int, replied: int,
                    failed: int = 0) -> dict:
    def pct(a, b):
        return round(100.0 * a / b, 2) if b else 0.0
    return {"sent": sent, "delivered": delivered, "read": read,
            "replied": replied, "failed": failed,
            "delivery_rate": pct(delivered, sent),
            "read_rate": pct(read, delivered),
            "reply_rate": pct(replied, delivered)}

# ---------------------------------------------------------------- Cloud API
class WhatsAppCloudClient:
    """WhatsApp Cloud API adapter. Dry-run by default; token from env only."""

    def __init__(self, phone_number_id: str = "", token: str = "",
                 dry_run: bool = True, transport=None):
        self.phone_number_id = phone_number_id or os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
        self._token = token or os.environ.get("WHATSAPP_TOKEN", "")
        self.dry_run = dry_run
        self.transport = transport  # callable(url, payload, headers) for tests

    @property
    def configured(self) -> bool:
        return bool(self.phone_number_id and self._token)

    def build_template_payload(self, contact: Contact, template: Template, values=None) -> dict:
        if not contact.opt_in:
            raise PermissionError("contact has not opted in")
        if not template.sendable:
            raise ValueError("template not approved")
        vals = values if values is not None else [
            contact.variables.get(v, contact.name if v == "1" else "")
            for v in template.variables]
        return {"messaging_product": "whatsapp", "to": contact.phone,
                "type": "template",
                "template": {"name": template.name,
                             "language": {"code": template.language},
                             "components": [{"type": "body", "parameters": [
                                 {"type": "text", "text": str(v)} for v in vals]}]}}

    def build_text_payload(self, contact: Contact, text: str,
                           now: datetime | None = None) -> dict:
        """Free-form text only inside the 24h customer-service window."""
        if not contact.within_24h(now):
            raise PermissionError("outside 24h window: use an approved template")
        return {"messaging_product": "whatsapp", "to": contact.phone,
                "type": "text", "text": {"body": personalise(text, contact)}}

    def send(self, payload: dict) -> dict:
        if self.dry_run or not self.configured:
            return {"dry_run": True, "payload": payload,
                    "note": "set WHATSAPP_TOKEN + WHATSAPP_PHONE_NUMBER_ID and dry_run=False to send"}
        url = f"https://graph.facebook.com/v21.0/{self.phone_number_id}/messages"
        headers = {"Authorization": f"Bearer {self._token}",
                   "Content-Type": "application/json"}
        if self.transport is None:
            raise RuntimeError("no transport configured")
        return self.transport(url, payload, headers)

# ---------------------------------------------------------------- numbers
@dataclass
class WhatsAppNumber:
    phone: str
    display_name: str = ""
    phone_number_id: str = ""
    coexistence: bool = False  # same number on app + API
    quality: str = "green"

    def __post_init__(self):
        self.phone = normalize_phone(self.phone)

class NumberRegistry:
    def __init__(self):
        self.numbers: dict[str, WhatsAppNumber] = {}

    def add(self, n: WhatsAppNumber):
        self.numbers[n.phone] = n
        return n

    def healthy(self) -> list:
        return [n for n in self.numbers.values() if n.quality == "green"]

# ---------------------------------------------------------------- inbox / agents
ROLES = {"admin": {"read", "reply", "assign", "manage", "monitor"},
         "manager": {"read", "reply", "assign", "monitor"},
         "agent": {"read", "reply"},
         "viewer": {"read"}}

@dataclass
class Agent:
    name: str
    role: str = "agent"
    languages: list = field(default_factory=lambda: ["en"])
    skills: list = field(default_factory=list)
    open_chats: int = 0
    max_chats: int = 10

    def can(self, action: str) -> bool:
        return action in ROLES.get(self.role, set())

    @property
    def available(self) -> bool:
        return self.open_chats < self.max_chats

@dataclass
class Conversation:
    contact_phone: str
    messages: list = field(default_factory=list)
    assigned_to: str = ""
    status: str = "open"
    intent: str = ""

    def add(self, sender: str, text: str):
        self.messages.append({"sender": sender, "text": text})
        return self

INTENT_KEYWORDS = {
    "price": ["price", "dam", "koto", "cost", "দাম", "কত"],
    "order": ["order", "buy", "kinbo", "অর্ডার", "কিনব"],
    "delivery": ["delivery", "deliver", "shipping", "ডেলিভারি", "পাঠাবেন"],
    "support": ["help", "problem", "issue", "shahajjo", "সমস্যা", "সাহায্য"],
    "complaint": ["bad", "refund", "kharap", "ফেরত", "খারাপ"],
    "greeting": ["hello", "hi", "assalamu", "salam", "হ্যালো", "আসসালামু"],
    "opt_out": ["stop", "unsubscribe", "bondho", "বন্ধ"],
}

def detect_intent(text: str) -> str:
    low = (text or "").lower()
    for intent, words in INTENT_KEYWORDS.items():
        if any(w in low for w in words):
            return intent
    return "general"

def detect_language(text: str) -> str:
    if re.search(r"[\u0980-\u09FF]", text or ""):
        return "bn"
    banglish = ("ami", "tumi", "koto", "dam", "kinbo", "hobe", "ache")
    return "bn" if any(w in (text or "").lower() for w in banglish) else "en"

def smart_route(conversation: Conversation, agents: list) -> str:
    """Route by language + intent skill + lightest load."""
    last = conversation.messages[-1]["text"] if conversation.messages else ""
    lang = detect_language(last)
    intent = detect_intent(last)
    conversation.intent = intent
    candidates = [a for a in agents if a.available and a.can("reply")]
    if not candidates:
        return ""
    def score(a):
        s = -a.open_chats
        if lang in a.languages:
            s += 10
        if intent in a.skills:
            s += 10
        return s
    best = max(candidates, key=score)
    conversation.assigned_to = best.name
    best.open_chats += 1
    return best.name

def manager_monitoring(conversations: list, agents: list) -> dict:
    return {"open": sum(1 for c in conversations if c.status == "open"),
            "unassigned": sum(1 for c in conversations if not c.assigned_to),
            "by_intent": {i: sum(1 for c in conversations if c.intent == i)
                          for i in sorted({c.intent for c in conversations if c.intent})},
            "agent_load": {a.name: a.open_chats for a in agents}}

# ---------------------------------------------------------------- auto-reply / AI rules
AUTO_REPLIES = {
    "price": {"en": "Thanks {name}! Prices depend on the item — tell me which product and I'll share the exact price.",
              "bn": "ধন্যবাদ {name}! কোন পণ্যটির দাম জানতে চান বলুন, সঠিক দাম জানিয়ে দিচ্ছি।"},
    "delivery": {"en": "Hi {name}, delivery usually takes 2-4 working days inside Bangladesh.",
                 "bn": "হ্যালো {name}, বাংলাদেশে ডেলিভারি সাধারণত ২-৪ কর্মদিবস লাগে।"},
    "greeting": {"en": "Hello {name}! How can I help you today?",
                 "bn": "হ্যালো {name}! আজ কীভাবে সাহায্য করতে পারি?"},
    "opt_out": {"en": "You have been unsubscribed. Reply START to opt in again.",
                "bn": "আপনাকে আনসাবস্ক্রাইব করা হয়েছে। আবার পেতে START লিখুন।"},
}

def auto_reply(text: str, contact: Contact) -> dict:
    intent = detect_intent(text)
    lang = detect_language(text)
    if intent == "opt_out":
        contact.opt_in = False
    tpl = AUTO_REPLIES.get(intent, {}).get(lang) or AUTO_REPLIES.get(intent, {}).get("en", "")
    return {"intent": intent, "language": lang,
            "reply": personalise(tpl, contact) if tpl else "",
            "needs_human": intent in ("complaint", "support", "general")}

def translate_hint(text: str) -> dict:
    """Incoming-chat translation hook (language detection; plug MT provider)."""
    lang = detect_language(text)
    return {"detected_language": lang, "needs_translation": lang == "bn", "text": text}

# ---------------------------------------------------------------- chatbot flow
FLOW_NODE_TYPES = ("start", "message", "question", "condition", "end")

def build_flow(name: str, nodes: list) -> dict:
    return {"name": name, "nodes": nodes}

def validate_flow(flow: dict) -> list:
    errors = []
    nodes = flow.get("nodes", [])
    ids = [n.get("id") for n in nodes]
    if not nodes:
        errors.append("flow has no nodes")
    if len(ids) != len(set(ids)):
        errors.append("duplicate node ids")
    if not any(n.get("type") == "start" for n in nodes):
        errors.append("no start node")
    for n in nodes:
        if n.get("type") not in FLOW_NODE_TYPES:
            errors.append(f"bad node type {n.get('type')}")
        nxt = n.get("next")
        if nxt and nxt not in ids:
            errors.append(f"node {n.get('id')} points to missing {nxt}")
        if n.get("type") == "question" and not n.get("options"):
            errors.append(f"question {n.get('id')} needs options")
    return errors

def run_flow(flow: dict, answers: dict | None = None) -> dict:
    answers = answers or {}
    errors = validate_flow(flow)
    if errors:
        raise ValueError("; ".join(errors))
    by_id = {n["id"]: n for n in flow["nodes"]}
    current = next(n for n in flow["nodes"] if n["type"] == "start")
    transcript, collected, steps = [], {}, 0
    while current and steps < 100:
        steps += 1
        if current.get("text"):
            transcript.append(current["text"])
        if current["type"] == "question":
            ans = answers.get(current["id"], "")
            collected[current.get("save_as", current["id"])] = ans
        if current["type"] == "condition":
            val = collected.get(current.get("field", ""), "")
            nxt = current.get("then") if str(val) == str(current.get("equals", "")) else current.get("else")
            current = by_id.get(nxt) if nxt else None
            continue
        if current["type"] == "end":
            break
        current = by_id.get(current.get("next")) if current.get("next") else None
    return {"transcript": transcript, "collected": collected, "steps": steps}

# ---------------------------------------------------------------- sequences
@dataclass
class SequenceStep:
    delay_hours: float
    template_name: str

def sequence_schedule(steps: list, start: datetime | None = None) -> list:
    start = start or datetime.now(timezone.utc)
    out, elapsed = [], 0.0
    for s in steps:
        elapsed += s.delay_hours
        out.append({"template": s.template_name,
                    "at": (start + timedelta(hours=elapsed)).isoformat()})
    return out

# ---------------------------------------------------------------- links / widget
def click_to_whatsapp(phone: str, text: str = "") -> str:
    url = f"https://wa.me/{normalize_phone(phone)}"
    if text:
        url += "?text=" + urllib.parse.quote(text)
    return url

def chat_widget_html(phone: str, greeting: str = "Chat with us",
                     brand: str = "NorthWhats") -> str:
    link = click_to_whatsapp(phone, greeting)
    return (f'<a href="{html.escape(link)}" target="_blank" rel="noopener" '
            f'style="position:fixed;bottom:20px;right:20px;background:{NAVY};'
            f'color:{GOLD};padding:12px 18px;border-radius:999px;'
            f'font-family:sans-serif;text-decoration:none;box-shadow:0 4px 16px rgba(0,0,0,.25)">'
            f'💬 {html.escape(brand)}</a>')

# ---------------------------------------------------------------- webhooks / integrations
def webhook_payload(event: str, data: dict, target: str = "generic") -> dict:
    base = {"event": event, "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat()}
    if target in ("zapier", "make", "n8n"):
        base["source"] = "northwhats"
        base["target"] = target
    return base

def parse_inbound_webhook(payload: dict) -> list:
    """Parse Meta WhatsApp webhook into simple message dicts."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                out.append({"from": msg.get("from", ""),
                            "type": msg.get("type", ""),
                            "text": (msg.get("text") or {}).get("body", ""),
                            "id": msg.get("id", "")})
    return out

def order_event_template(platform: str, order: dict) -> dict:
    """Shopify/WooCommerce order -> utility template variables."""
    if platform not in ("shopify", "woocommerce"):
        raise ValueError("platform must be shopify or woocommerce")
    return {"platform": platform,
            "template": "order_confirmation",
            "variables": {"1": str(order.get("customer_name", "")),
                          "2": str(order.get("order_id", "")),
                          "3": str(order.get("total", ""))},
            "phone": normalize_phone(str(order.get("phone", "")))}

# ---------------------------------------------------------------- dashboard
def dashboard_html(stats: dict, title: str = "NorthWhats") -> str:
    cards = "".join(
        f'<div class="card"><h2>{html.escape(str(v))}</h2><p>{html.escape(str(k))}</p></div>'
        for k, v in stats.items())
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title)}</title><style>
body{{font-family:sans-serif;background:{NAVY};color:#fff;margin:0;padding:24px}}
h1{{color:{GOLD}}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px}}
.card{{background:rgba(255,255,255,.08);border:1px solid {GOLD};border-radius:12px;padding:16px}}
.card h2{{color:{GOLD};margin:0}}</style></head><body>
<h1>🧭 {html.escape(title)}</h1><div class="grid">{cards}</div>
<p>Compliant WhatsApp API marketing — opt-in only, approved templates, 24h window respected.</p>
</body></html>"""

def demo() -> dict:
    contacts = ContactList("demo")
    for name, phone, opt in [("Rahim", "01712345678", True),
                             ("Karim", "01812345678", True),
                             ("NoConsent", "01912345678", False)]:
        contacts.add(Contact(phone=phone, name=name, opt_in=opt, tags=["customers"]))
    tpl = Template("eid_offer", "Assalamu alaikum {{1}}, Eid offer is live!", status="approved")
    plan = Campaign("eid", tpl, rate_per_minute=1).plan(contacts)
    agents = [Agent("Sadia", "manager", ["bn", "en"], ["price"]),
              Agent("Tanvir", "agent", ["en"], ["support"])]
    conv = Conversation("8801712345678").add("customer", "dam koto?")
    routed = smart_route(conv, agents)
    return {"contacts": len(contacts), "eligible": plan["eligible"],
            "skipped": plan["skipped_not_opted_in_or_tag"],
            "batches": len(plan["batches"]), "routed_to": routed,
            "intent": conv.intent,
            "report": campaign_report(100, 96, 70, 12, 4),
            "masked": mask_phone("01712345678"),
            "link": click_to_whatsapp("01712345678", "Hello")}

# ---------------------------------------------------------------- user system
import hashlib, hmac, secrets as _secrets

@dataclass
class UserAccount:
    email: str
    name: str
    role: str = "agent"  # admin | manager | agent | viewer
    password_hash: str = ""
    salt: str = ""
    active: bool = True

    def set_password(self, password: str):
        self.salt = _secrets.token_hex(16)
        self.password_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(self.salt), 120_000).hex()
        return self

    def check_password(self, password: str) -> bool:
        if not self.password_hash or not self.active:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(self.salt), 120_000).hex()
        return hmac.compare_digest(candidate, self.password_hash)

    def can(self, action: str) -> bool:
        return self.active and action in ROLES.get(self.role, set())

    def public(self) -> dict:
        return {"email": self.email, "name": self.name,
                "role": self.role, "active": self.active}

class UserStore:
    """Multi-user accounts + team management (demo-grade, hashed passwords)."""
    def __init__(self):
        self.users: dict[str, UserAccount] = {}

    def register(self, email: str, name: str, password: str,
                 role: str = "agent") -> UserAccount:
        email = email.strip().lower()
        if "@" not in email:
            raise ValueError("invalid email")
        if role not in ROLES:
            raise ValueError(f"bad role {role}")
        if len(password) < 8:
            raise ValueError("password must be at least 8 characters")
        if email in self.users:
            raise ValueError("user already exists")
        user = UserAccount(email, name, role).set_password(password)
        self.users[email] = user
        return user

    def login(self, email: str, password: str):
        user = self.users.get(email.strip().lower())
        return user if user and user.check_password(password) else None

    def set_role(self, actor: UserAccount, email: str, role: str) -> bool:
        if not actor.can("manage") or role not in ROLES:
            return False
        user = self.users.get(email.strip().lower())
        if not user:
            return False
        user.role = role
        return True

    def deactivate(self, actor: UserAccount, email: str) -> bool:
        if not actor.can("manage"):
            return False
        user = self.users.get(email.strip().lower())
        if not user:
            return False
        user.active = False
        return True

    def team(self) -> list:
        return [u.public() for u in self.users.values()]

# ---------------------------------------------------------------- rich UI
def dashboard_html(stats: dict, title: str = "NorthWhats",  # noqa: F811
                   conversations=None, campaigns=None, contacts=None,
                   team=None, flow=None) -> str:
    """Beautiful professional navy/gold dashboard: inbox, campaigns,
    chatbot builder view, analytics, contacts, team. Responsive, offline."""
    conversations = conversations or []
    campaigns = campaigns or []
    contacts = contacts or []
    team = team or []
    cards = "".join(
        f'<div class="card"><h2>{html.escape(str(v))}</h2><p>{html.escape(str(k))}</p></div>'
        for k, v in stats.items())
    inbox = "".join(
        f'<div class="row"><b>{html.escape(mask_phone(c.contact_phone))}</b>'
        f'<span class="badge">{html.escape(c.intent or "general")}</span>'
        f'<span>{html.escape(c.messages[-1]["text"] if c.messages else "")}</span>'
        f'<em>{html.escape(c.assigned_to or "unassigned")}</em></div>'
        for c in conversations) or '<p class="muted">No conversations yet</p>'
    camp = "".join(
        f'<div class="row"><b>{html.escape(str(c.get("campaign","")))}</b>'
        f'<span>{c.get("eligible",0)} eligible</span>'
        f'<span>{len(c.get("batches",[]))} batches</span></div>'
        for c in campaigns) or '<p class="muted">No campaigns yet</p>'
    contact_rows = "".join(
        f'<div class="row"><b>{html.escape(c.name or "-")}</b>'
        f'<span>{html.escape(mask_phone(c.phone))}</span>'
        f'<span class="badge">{"opted-in" if c.opt_in else "opted-out"}</span></div>'
        for c in contacts) or '<p class="muted">No contacts yet</p>'
    team_rows = "".join(
        f'<div class="row"><b>{html.escape(str(u.get("name","")))}</b>'
        f'<span>{html.escape(str(u.get("email","")))}</span>'
        f'<span class="badge">{html.escape(str(u.get("role","")))}</span></div>'
        for u in team) or '<p class="muted">No team members yet</p>'
    flow_nodes = ""
    if flow:
        flow_nodes = "".join(
            f'<div class="node"><b>{html.escape(str(n.get("type","")))}</b>'
            f'<span>{html.escape(str(n.get("text","")))}</span></div><div class="arrow">↓</div>'
            for n in flow.get("nodes", []))
    flow_html = flow_nodes or '<p class="muted">Build a flow with build_flow() — nodes appear here</p>'
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>
*{{box-sizing:border-box}}body{{font-family:system-ui,sans-serif;background:{NAVY};color:#fff;margin:0}}
header{{padding:20px 24px;border-bottom:2px solid {GOLD};display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}}
h1{{color:{GOLD};margin:0;font-size:26px}}nav a{{color:#fff;margin-right:14px;text-decoration:none;opacity:.85}}
main{{padding:24px;max-width:1180px;margin:auto}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px;margin-bottom:20px}}
.card,.panel{{background:rgba(255,255,255,.07);border:1px solid rgba(201,162,39,.5);border-radius:14px;padding:16px}}
.card h2{{color:{GOLD};margin:0;font-size:30px}}.card p{{opacity:.8;margin:4px 0 0}}
.panels{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
@media(max-width:820px){{.panels{{grid-template-columns:1fr}}}}
.panel h3{{color:{GOLD};margin-top:0}}
.row{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:9px 0;border-bottom:1px solid rgba(255,255,255,.12)}}
.badge{{background:{GOLD};color:{NAVY};border-radius:999px;padding:2px 9px;font-size:12px;font-weight:700}}
.muted{{opacity:.65}}.node{{background:rgba(201,162,39,.14);border:1px solid {GOLD};border-radius:10px;padding:10px}}
.arrow{{text-align:center;color:{GOLD}}}
footer{{padding:18px 24px;opacity:.75;font-size:14px}}
</style></head><body>
<header><h1>🧭 {html.escape(title)}</h1>
<nav><a href="#inbox">Inbox</a><a href="#campaigns">Campaigns</a><a href="#chatbot">Chatbot</a>
<a href="#analytics">Analytics</a><a href="#contacts">Contacts</a><a href="#team">Team</a></nav></header>
<main>
<section id="analytics"><div class="grid">{cards}</div></section>
<div class="panels">
<section class="panel" id="inbox"><h3>📥 Shared Inbox</h3>{inbox}</section>
<section class="panel" id="campaigns"><h3>📣 Campaigns</h3>{camp}</section>
<section class="panel" id="chatbot"><h3>🤖 Chatbot Builder</h3>{flow_html}</section>
<section class="panel" id="contacts"><h3>👥 Contacts</h3>{contact_rows}</section>
<section class="panel" id="team"><h3>🧑‍🤝‍🧑 Team &amp; Roles</h3>{team_rows}</section>
<section class="panel"><h3>✅ Compliance</h3>
<p>Opt-in only · approved templates · 24-hour window respected · opt-out honoured · phone masking on.</p></section>
</div></main>
<footer>NorthWhats by Abu Samet Ibna Haque — compliant WhatsApp API marketing.</footer>
</body></html>"""

def demo_dashboard() -> str:
    d = demo()
    store = UserStore()
    store.register("admin@example.com", "Abu Samet", "demo-password-1", "admin")
    store.register("agent@example.com", "Sadia", "demo-password-2", "agent")
    contacts = [Contact("01712345678", name="Rahim", opt_in=True),
                Contact("01812345678", name="Karim", opt_in=True)]
    conv = Conversation("8801712345678").add("customer", "dam koto?")
    conv.intent, conv.assigned_to = "price", "Sadia"
    flow = build_flow("welcome", [
        {"id": "s", "type": "start", "text": "Assalamu alaikum!", "next": "q"},
        {"id": "q", "type": "question", "text": "Ki kinte chan?",
         "options": ["price", "order"], "save_as": "need", "next": "e"},
        {"id": "e", "type": "end", "text": "Dhonnobad!"}])
    return dashboard_html(d["report"], conversations=[conv],
                          campaigns=[{"campaign": "eid", "eligible": 2, "batches": [1, 2]}],
                          contacts=contacts, team=store.team(), flow=flow)
