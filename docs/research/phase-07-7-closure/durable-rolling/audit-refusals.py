import json
from pathlib import Path

source = Path('docs/research/phase-07-7-closure/durable-rolling/durable-diagnostic-05.jsonl')
rows = [json.loads(x) for x in source.read_text().splitlines()][1:]
facts = []
for row in rows:
    occupied = 2 + (3 if row['scenario'] == 'mixed' else 0)
    for index, offer in enumerate(row['outcomes']):
        if offer['status'] == 'committed':
            occupied += 1
        elif offer['reason'] == 'rolling_occupancy_cap':
            facts.append({'scenario': row['scenario'], 'repetition': row['repetition'],
                          'limit': row['limit'], 'offer_index': index + 1,
                          'reconstructed_occupied': occupied})
assert len(facts) == 14 and all(f['reconstructed_occupied'] == 10 for f in facts), facts
print(json.dumps(facts, indent=2))
