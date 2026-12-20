# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
import argparse, json
from .core import demo, dashboard_html, click_to_whatsapp, chat_widget_html, detect_intent

def main(argv=None):
    p = argparse.ArgumentParser(prog="northwhats")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("demo")
    d = sub.add_parser("dashboard"); d.add_argument("--out", default="dashboard.html")
    l = sub.add_parser("link"); l.add_argument("phone"); l.add_argument("--text", default="")
    w = sub.add_parser("widget"); w.add_argument("phone")
    i = sub.add_parser("intent"); i.add_argument("text")
    a = p.parse_args(argv)
    if a.cmd == "dashboard":
        open(a.out, "w").write(dashboard_html(demo()["report"]))
        print(a.out)
    elif a.cmd == "link":
        print(click_to_whatsapp(a.phone, a.text))
    elif a.cmd == "widget":
        print(chat_widget_html(a.phone))
    elif a.cmd == "intent":
        print(detect_intent(a.text))
    else:
        print(json.dumps(demo(), indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
