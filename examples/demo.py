import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from northwhats.core import demo, demo_dashboard
print(json.dumps(demo(), indent=2))
open("dashboard.html", "w").write(demo_dashboard())
print("dashboard.html written")
