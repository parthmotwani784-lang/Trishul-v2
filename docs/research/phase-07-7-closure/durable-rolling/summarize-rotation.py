import collections
import json
import math
from pathlib import Path

root = Path('.foundation/rolling-reproduction')
rows = [json.loads(line) for line in (root/'durable-rotation-diagnostic-01.jsonl').read_text().splitlines()]
waves = rows[1:]

def stats(values):
    data = sorted(values)
    if not data:
        return {'n':0, 'p50':None, 'p95':None, 'max':None}
    return {'n':len(data), 'p50':round(data[math.ceil(.5*len(data))-1]/1e6,3),
            'p95':round(data[math.ceil(.95*len(data))-1]/1e6,3), 'max':round(data[-1]/1e6,3)}

groups = []
for scenario in ('clear','mixed'):
    for size in (1,2,3,4,5,10):
        subset = [w for w in waves if (w['scenario'],w['limit']) == (scenario,size)]
        offers = [o for w in subset for o in w['outcomes']]
        groups.append({'scenario':scenario,'size':size,'selected':sum(w['selected_count'] for w in subset),
            'committed':sum(o['status']=='committed' for o in offers),
            'complete':sum(w['complete_wave'] for w in subset),'waves':len(subset),
            'selection_ms':stats([w['selection_ns'] for w in subset]),
            'complete_signal_ms':stats([w['signal_terminal_ns'] for w in subset if w['complete_wave']]),
            'incomplete_terminal_ms':stats([w['signal_terminal_ns'] for w in subset if not w['complete_wave']]),
            'all_offer_ms':stats([o['elapsed_ns'] for o in offers]),
            'success_offer_ms':stats([o['elapsed_ns'] for o in offers if o['status']=='committed']),
            'preflight_ms':stats([o['preflight_ns'] for o in offers]),
            'refusals':dict(collections.Counter(o['reason'] for o in offers if o['status']!='committed'))})
protections = [p for w in waves for p in w['protection']]
offers = [o for w in waves for o in w['outcomes']]
bad = [o for o in offers if o['reason']=='rolling_occupancy_cap' and
       (len(o['claim_audit']) != 1 or o['claim_audit'][0]['occupied_count'] != 10)]
hashes = {}
mismatches = []
for w in waves:
    for account, digest in zip(w['selected'],w['offer_digests'],strict=True):
        key = (w['scenario'],account)
        if key in hashes and hashes[key] != digest:
            mismatches.append([*key,hashes[key],digest])
        hashes[key] = digest
result = {'environment':rows[0],'groups':groups,'cap_refusals':sum(o['reason']=='rolling_occupancy_cap' for o in offers),
          'bad_cap_snapshots':bad, 'matched_digest_mismatches':mismatches,
          'preflight':dict(collections.Counter(str(o['preflight_plan_available']) for o in offers)),
          'protection_claim_ms':stats([p['durable_claim_elapsed_ns'] for p in protections if p['durable_claim_elapsed_ns'] is not None]),
          'protection_claim_missing':sum(p['durable_claim_elapsed_ns'] is None for p in protections),
          'protection_queue_ms':stats([p['queue_ns'] for p in protections if p['queue_ns'] is not None]),
          'protection_misses':sum(p['fixture_deadline_missed'] or p['writer_deadline_missed'] for p in protections),
          'protection_unknown':sum(p['writer_deadline_unknown'] for p in protections),
          'recovery':dict(collections.Counter(x for w in waves for x in w['recovery'])),
          'protective_reconciliation':dict(collections.Counter(x['status'] for w in waves for x in w['protective_reconciliation'])),
          'startup_ms':stats([w['writer_startup_ns'] for w in waves]),
          'cpu_ms':stats([w['client_cpu_ns'] for w in waves]),
          'memory_min_max_mib':[min(w['client_working_set_before_bytes'] for w in waves)/1048576,max(w['client_working_set_after_bytes'] for w in waves)/1048576],
          'sqlite_min_max_mib':[min(w['storage_bytes'] for w in waves)/1048576,max(w['storage_bytes'] for w in waves)/1048576]}
(root/'durable-rotation-summary-01.json').write_text(json.dumps(result, indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
