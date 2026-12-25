"""Checks that update.json carries a good signature from Arvox's update key. Run on every push, so an update.json changed by anyone
without the private key is caught at once (and every Arvox would refuse it anyway)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from signing import signed

with open(os.path.join(HERE, "..", "update.json"), encoding="utf-8") as f: new = json.load(f)
ok = signed(new)
print("update.json signature:", "good" if ok else "MISSING OR BAD")
sys.exit(0 if ok else 1)
