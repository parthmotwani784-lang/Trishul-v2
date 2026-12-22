import collections
import json
import math
import pathlib
import sys

source = pathlib.Path(sys.argv[1])
rows = [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines()]
waves = rows[1:]

def distribution(values):
    values = sorted(values)
    if not values:
        return {'count': 0, 'p50_ms': None, 'p95_ms': None, 'max_ms': None}
    return {'count': len(values), 'p50_ms': values[math.ceil(len(values) * .50)-1] / 1e6,
            'p95_ms': values[math.ceil(len(values) * .95)-1] / 1e6, 'max_ms': values[-1] / 1e6}

digests = {}
mismatches = []
for wave in waves:
    for account, digest in zip(wave['selected'], wave['offer_digests'], strict=True):
        key = (wave['scenario'], account)
        if key in digests and digests[key] != digest:
            mismatches.append([*key, digests[key], digest])
        digests[key] = digest
groups = []
for scenario in ('clear', 'mixed'):
    for limit in (1, 2, 3, 4, 5, 10):
        subset = [w for w in waves if (w['scenario'], w['limit']) == (scenario, limit)]
        offers = [o for w in subset for o in w['outcomes']]
        protection = [p for w in subset for p in w['protection']]
        groups.append({'scenario': scenario, 'limit': limit, 'waves': len(subset),
                       'selected': sum(w['selected_count'] for w in subset),
                       'committed': sum(o['status']=='committed' for o in offers),
                       'complete_waves': sum(w['complete_wave'] for w in subset),
                       'refusals': dict(collections.Counter(o['reason'] for o in offers if o['status']!='committed')),
                       'selection': distribution([w['selection_ns'] for w in subset]),
                       'signal_terminal': distribution([w['signal_terminal_ns'] for w in subset]),
                       'successful_offer': distribution([o['elapsed_ns'] for o in offers if o['status']=='committed']),
                       'all_offer': distribution([o['elapsed_ns'] for o in offers]),
                       'protection_queue': distribution([p['queue_ns'] for p in protection if p['queue_ns'] is not None]),
                       'protection_operation': distribution([p['operation_ns'] for p in protection if p['operation_ns'] is not None]),
                       'protection_deadline_misses': sum(bool(p['fixture_deadline_missed'] or p['writer_deadline_missed']) for p in protection),
                       'client_cpu_ns': [w['client_cpu_ns'] for w in subset],
                       'memory_after_bytes': [w['client_working_set_after_bytes'] for w in subset],
                       'storage_bytes': [w['storage_bytes'] for w in subset]})
result = {'environment': rows[0], 'matched_offer_digest_mismatches': mismatches, 'groups': groups,
          'all_outcomes': dict(collections.Counter(o['status'] + ':' + o['reason'] for w in waves for o in w['outcomes'])),
          'all_recovery': dict(collections.Counter(x for w in waves for x in w['recovery'])),
          'protective_recovery': dict(collections.Counter(x['status'] for w in waves for x in w['protective_reconciliation'])),
          'max_occupied_after_reconciliation': max(w['occupied'] for w in waves),
          'unattempted': sum(w['unattempted'] for w in waves)}
print(json.dumps(result, indent=2))
