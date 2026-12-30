"""Versioned virtual-device event contract, shared by gateway and ingestion."""
from datetime import datetime, timezone, timedelta
import json
import math
import uuid

TOPIC = 'lab/v1/gateways/gw-sim-01/telemetry'
MAX_MESSAGE = 16384
CATALOG = {
    'sim-pump-01': {'frequency': ('Hz', 0, 60, 52), 'pressure': ('MPa', 0, 2, 0.8), 'running': ('', 0, 1, None)},
    'sim-transformer-01': {'voltage': ('V', 0, 500, 420), 'temperature': ('°C', -40, 180, 85), 'power': ('kW', 0, 2000, 1600)},
}


def now():
    return datetime.now(timezone.utc)


def parse(payload, current=None):
    if not isinstance(payload, bytes) or len(payload) > MAX_MESSAGE:
        raise ValueError('message_size')
    try:
        p = json.loads(payload.decode('utf-8'), parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        if not isinstance(p, dict) or set(p) != {'schemaVersion', 'eventId', 'gatewayId', 'deviceId', 'source', 'sequence', 'sourceTimestamp', 'points'}:
            raise ValueError('event_fields')
        if type(p['schemaVersion']) is not int or p['schemaVersion'] != 1 or p['source'] != 'virtual-device':
            raise ValueError('event_version_or_source')
        if str(uuid.UUID(p['eventId'])) != p['eventId']:
            raise ValueError('event_id')
        if p['gatewayId'] != 'gw-sim-01' or p['deviceId'] not in CATALOG:
            raise ValueError('unknown_virtual_device')
        if type(p['sequence']) is not int or not 0 <= p['sequence'] < 2**53:
            raise ValueError('sequence')
        date = datetime.fromisoformat(p['sourceTimestamp'].replace('Z', '+00:00'))
        if date.utcoffset() is None or date > (current or now()) + timedelta(seconds=60):
            raise ValueError('source_timestamp')
        points = p['points']
        if not isinstance(points, list) or not 1 <= len(points) <= len(CATALOG[p['deviceId']]):
            raise ValueError('points')
        tags = set()
        for point in points:
            if not isinstance(point, dict) or set(point) != {'tag', 'value', 'unit', 'quality'}:
                raise ValueError('point_fields')
            tag = point['tag']
            if not isinstance(tag, str) or tag not in CATALOG[p['deviceId']] or tag in tags:
                raise ValueError('point_tag')
            tags.add(tag)
            unit, low, high, _ = CATALOG[p['deviceId']][tag]
            value = point['value']
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('point_value')
            if tag == 'running' and value not in (0, 1):
                raise ValueError('running_value')
            if point['unit'] != unit or point['quality'] not in ('good', 'bad', 'uncertain'):
                raise ValueError('point_unit_or_quality')
        return p
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        # Reasons are stable codes, never echo the received message or credentials.
        reason = str(exc) if str(exc) in {'event_fields','event_version_or_source','event_id','unknown_virtual_device','sequence','source_timestamp','points','point_fields','point_tag','point_value','running_value','point_unit_or_quality'} else 'invalid_json_or_types'
        raise ValueError(reason) from None


def event(device, sequence, points, timestamp=None):
    p = dict(schemaVersion=1, eventId=str(uuid.uuid4()), gatewayId='gw-sim-01', deviceId=device,
             source='virtual-device', sequence=sequence, sourceTimestamp=(timestamp or now()).isoformat(),
             points=[dict(tag=k, value=v, unit=CATALOG[device][k][0], quality='good') for k, v in points.items()])
    parse(encode(p))
    return p


def encode(p):
    return json.dumps(p, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
