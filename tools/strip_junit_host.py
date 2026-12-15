"""Remove the machine's hostname from a JUnit XML report before sharing it."""
import re
import sys
from pathlib import Path

p = Path(sys.argv[1] if len(sys.argv) > 1 else "evidence/junit_results.xml")
if p.exists():
    p.write_text(re.sub(r'\shostname="[^"]*"', "", p.read_text(encoding="utf-8")), encoding="utf-8")
