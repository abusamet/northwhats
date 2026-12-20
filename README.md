<p align="center"><img src="assets/banner.svg" alt="NorthWhats" width="100%"></p>

# NorthWhats 🧭💬

**Compliant WhatsApp Cloud API marketing platform — campaigns, shared inbox, chatbot builder, team roles, beautiful navy/gold dashboard. Bangla + English.**

![License](https://img.shields.io/badge/license-MIT-gold) ![Python](https://img.shields.io/badge/python-3.11%2B-blue) ![Tests](https://img.shields.io/badge/tests-88%20passing-green) ![PRs](https://img.shields.io/badge/PRs-welcome-brightgreen)

## Why
Bangladesh F-commerce sellers need personalised bulk WhatsApp messaging **without getting banned**. The safe way is the official WhatsApp Business API: opt-in contacts, Meta-approved templates, 24-hour window rules, quality-respecting rate limits. NorthWhats implements that full platform feature set as original, dependency-free Python.

## Features
- 📣 **Campaigns** — personalised variables, tag targeting, rate-limited scheduling, opt-in only
- 📝 **Templates** — draft → pending → approved/rejected lifecycle, variable rendering
- 📥 **Multi-agent shared inbox** — assignment, smart routing by intent/language/load, manager monitoring
- 👥 **Multi-user system** — admin/manager/agent/viewer roles, permissions, hashed-password login model, team management
- 📱 **Multiple numbers** — registry with coexistence + quality status
- 🤖 **AI auto-reply + intent detection** — price/order/delivery/support in English, Bangla, Banglish; STOP honoured instantly
- 🧩 **Chatbot flow builder** — JSON nodes (start/message/question/condition/end), validator + executor
- 🔁 **Follow-up sequences**, 📊 **reports** (delivery/read/reply rates)
- 🔗 Click-to-WhatsApp links, website chat widget generator
- 📄 Google Sheets CSV import/export, webhooks, Zapier/Make/n8n payloads, Shopify/WooCommerce order templates
- 🔒 Phone masking, token-from-env only, dry-run by default
- 🎨 **Professional web UI** — responsive navy/gold dashboard: inbox, campaigns, chatbot builder view, analytics, contacts, team

## Architecture
<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

## Quick Start
```bash
git clone https://github.com/abusamet/northwhats.git
cd northwhats
PYTHONPATH=src python3 -m northwhats demo
PYTHONPATH=src python3 -m northwhats dashboard --out dashboard.html
PYTHONPATH=src python3 -m unittest discover -s tests
```
Not on PyPI — install from git: `pip install git+https://github.com/abusamet/northwhats.git`

## Real sending
Set `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID` (see `.env.example`), use `WhatsAppCloudClient(dry_run=False, transport=...)`. You need a Meta WhatsApp Business account, a verified number, and approved templates. Meta charges per conversation by category/country — verify current pricing.

## Compliance (non-negotiable)
Opt-in only · approved templates outside the 24h window · opt-out honoured everywhere · rate limits respected. No spam, no unofficial automation, no ban evasion.

## Honest limits
Stdlib prototype platform core + dashboard generator; no hosted multi-tenant server, billing, or media handling yet. Auto-reply is rule/intent based (plug your LLM via the prompts). Demo user store is in-memory — use a real database + sessions in production.

## Prompts
See `prompts/system_agent.md` and `prompts/automation_workflow.md`.

## Roadmap
Hosted inbox server · media templates · catalog messages · payments links · analytics charts

## Contributing / License
PRs welcome — compliance rules above are mandatory. MIT © 2026 Abu Samet Ibna Haque.
