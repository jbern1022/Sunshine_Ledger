#!/usr/bin/env python3
"""Remove named top-level resources (and, in the import JSON, their entries) so a template can be used for an IMPORT
change set when some of its resource types cannot be imported. Usage:
  drop-resources.py template.yaml out.yaml import.json out.json LogicalId [LogicalId ...]
Block removal is line based (resources start at two-space indent), so run it on these templates only."""
import json, re, sys
tpl, out_tpl, ids, out_ids, *drop = sys.argv[1:]
L = open(tpl).read().split('\n'); keep = []; skipping = False; in_res = False
for l in L:
    if re.match(r'^Resources:', l): in_res = True; keep.append(l); continue
    if in_res and re.match(r'^[A-Za-z]', l): in_res = False; skipping = False
    m = re.match(r'^  ([A-Za-z0-9]+):\s*$', l) if in_res else None
    if m: skipping = m.group(1) in drop
    if not skipping:
        if re.match(r'^\s+DependsOn:\s*(%s)\s*$' % '|'.join(map(re.escape, drop)), l): continue  # single dependency on a dropped resource
        keep.append(l)
open(out_tpl, 'w').write('\n'.join(keep))
j = [r for r in json.load(open(ids)) if r['LogicalResourceId'] not in drop]
json.dump(j, open(out_ids, 'w'), indent=1)
print(f"dropped {drop}; {len(j)} resources left to import")
