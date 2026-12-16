"""Reduce unordered database teaching records without inventing recency."""

import csv
import io


def reduce_database_history(csv_text):
    reader = csv.DictReader(io.StringIO(csv_text))
    if not {'swimmer_id', 'instructor_id', 'session'} <= set(reader.fieldnames or []):
        raise ValueError('History must contain swimmer_id, instructor_id and session')
    groups = {}
    for row in reader:
        sid, iid = row['swimmer_id'].strip(), row['instructor_id'].strip()
        if not sid or not iid:
            raise ValueError('History contains missing entity IDs')
        raw_count = row.get('num_sessions', '1').strip()
        if not raw_count.isascii() or not raw_count.isdigit() or int(raw_count) < 1:
            raise ValueError('History num_sessions must be a positive integer')
        records = groups.setdefault(sid, {})
        key = (iid, row['session'].strip())
        count = int(raw_count)
        if key in records and records[key] != count:
            raise ValueError('History contains conflicting counts for the same relationship and session')
        records[key] = count
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=['swimmer_id', 'instructor_id', 'session', 'num_sessions'], lineterminator='\n')
    writer.writeheader()
    reviews = {}
    for sid, records in sorted(groups.items()):
        instructors = {iid for iid, _ in records}
        if len(instructors) > 1:
            reviews[sid] = 'Ambiguous teaching history: different instructors without reliable session order; continuity skipped'
            continue
        # Preserve supplied counts and aggregate distinct selected sessions.
        # Exact duplicate rows are counted once; no chronological order is inferred.
        iid, session = sorted(records)[0]
        writer.writerow(dict(swimmer_id=sid, instructor_id=iid, session=session,
                             num_sessions=sum(records.values())))
    return output.getvalue(), reviews
