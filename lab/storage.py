"""PostgreSQL transactions and idempotent telemetry ingestion. Optional dependency."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path

from . import contract


def connect():
    import psycopg
    dsn = os.environ.get('ZC_LAB_DSN')
    if not dsn:
        raise RuntimeError('lab_database_not_configured')
    return psycopg.connect(dsn, connect_timeout=3, options='-c statement_timeout=5000')


def migrate():
    with connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(418329001)')
        conn.execute(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))


def ingest(payload):
    from psycopg.types.json import Jsonb
    p = contract.parse(payload)
    with connect() as conn:
        inserted = conn.execute('INSERT INTO zc_lab.events(event_id,gateway_id,device_id,sequence,source_at,payload) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING event_id',
                                (p['eventId'], p['gatewayId'], p['deviceId'], p['sequence'], p['sourceTimestamp'], Jsonb(p))).fetchone()
        if not inserted:
            saved = conn.execute('SELECT payload FROM zc_lab.events WHERE event_id=%s', (p['eventId'],)).fetchone()
            if saved[0] != p:
                raise ValueError('event_id_reused_with_different_payload')
            return False
        for point in p['points']:
            threshold = contract.CATALOG[p['deviceId']][point['tag']][3]
            alarm = point['value'] > threshold if threshold is not None and point['quality'] == 'good' else None
            row = (p['deviceId'], point['tag'], p['eventId'], point['value'], point['unit'], point['quality'], p['sourceTimestamp'], p['sequence'], alarm)
            conn.execute('INSERT INTO zc_lab.readings(device_id,tag,event_id,value,unit,quality,source_at,alarm) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)', row[:7] + (alarm,))
            conn.execute('''INSERT INTO zc_lab.latest(device_id,tag,event_id,value,unit,quality,source_at,sequence,alarm)
                            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            ON CONFLICT(device_id,tag) DO UPDATE SET event_id=EXCLUDED.event_id,value=EXCLUDED.value,
                            unit=EXCLUDED.unit,quality=EXCLUDED.quality,source_at=EXCLUDED.source_at,sequence=EXCLUDED.sequence,alarm=EXCLUDED.alarm
                            WHERE (EXCLUDED.source_at,EXCLUDED.sequence) > (zc_lab.latest.source_at,zc_lab.latest.sequence)''', row)
    return True


def reject(payload, reason):
    digest = hashlib.sha256(payload).hexdigest()
    with connect() as conn:
        conn.execute('INSERT INTO zc_lab.rejected(digest,reason) VALUES(%s,%s) ON CONFLICT(digest) DO UPDATE SET occurrences=zc_lab.rejected.occurrences+1,last_seen=clock_timestamp()', (digest, reason[:100]))


def snapshot():
    current = datetime.now(timezone.utc)
    with connect() as conn:
        # One transaction snapshot keeps counters and latest rows consistent.
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        counts = conn.execute('SELECT (SELECT count(*) FROM zc_lab.events),(SELECT count(*) FROM zc_lab.readings),(SELECT COALESCE(sum(occurrences),0) FROM zc_lab.rejected)').fetchone()
        rows = conn.execute('SELECT device_id,tag,event_id,value,unit,quality,source_at,alarm FROM zc_lab.latest ORDER BY device_id,tag').fetchall()
        history = conn.execute('SELECT device_id,tag,value,unit,quality,source_at,alarm FROM zc_lab.readings ORDER BY source_at DESC,event_id DESC,tag LIMIT 30').fetchall()
    latest = []
    for device, tag, event_id, value, unit, quality, date, alarm in rows:
        age = max(0, (current-date).total_seconds())
        latest.append(dict(deviceId=device, tag=tag, eventId=str(event_id), value=value, unit=unit,
                           quality='stale' if age > 5 else quality, sourceQuality=quality,
                           sourceTimestamp=date.isoformat(), ageSeconds=round(age, 1), alarm=alarm if age <= 5 else None))
    return dict(ok=True, source='virtual-device', readOnly=True, database='PostgreSQL', transport='MQTT QoS 1',
                events=counts[0], readings=counts[1], rejected=int(counts[2]), latest=latest,
                history=[dict(deviceId=r[0],tag=r[1],value=r[2],unit=r[3],quality=r[4],sourceTimestamp=r[5].isoformat(),alarm=r[6]) for r in history])
