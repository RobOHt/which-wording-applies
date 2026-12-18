"""Strip local environment details from the recorded transcripts before they are published: drop the CLI's
`system` messages (working directory, installed plugins, local paths) and mask any remaining user paths."""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = re.compile(r"[A-Za-z]:(?:\\|\|/)Users(?:\\|\|/)[^\"\/]+")
n_files = n_dropped = 0
for f in glob.glob(os.path.join(HERE, "runs", "*", "*.jsonl")):
    keep = []
    for line in open(f, encoding="utf-8"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("{"):
            try:
                if json.loads(s).get("type") == "system":
                    n_dropped += 1
                    continue
            except json.JSONDecodeError:
                pass
        keep.append(PATH.sub("<local>", s))
    open(f, "w", encoding="utf-8").write("\n".join(keep) + "\n")
    n_files += 1
print(f"scrubbed {n_files} transcripts, dropped {n_dropped} system messages", file=sys.stderr)
