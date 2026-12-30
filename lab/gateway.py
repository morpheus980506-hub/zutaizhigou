"""Virtual sensors + durable file outbox + MQTT publisher. No PLC drivers."""
import math
import os
from pathlib import Path
import threading
import time

from . import contract


class Outbox:
    def __init__(self, folder, limit=10000):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.limit = limit

    def append(self, p):
        raw = contract.encode(p)
        contract.parse(raw)
        target = self.folder / (p['eventId'] + '.json')
        if target.exists():
            if target.read_bytes() != raw:
                raise ValueError('outbox_event_id_conflict')
            return
        if len(list(self.folder.glob('*.json'))) >= self.limit:
            raise RuntimeError('outbox_full_acquisition_paused')
        tmp = target.with_suffix('.tmp')
        try:
            with tmp.open('wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)

    def flush(self, client):
        for file in sorted(self.folder.glob('*.json'), key=lambda p: (p.stat().st_mtime_ns, p.name)):
            raw = file.read_bytes()
            contract.parse(raw)
            result = client.publish(contract.TOPIC, raw, qos=1, retain=False)
            result.wait_for_publish(timeout=5)
            if not result.is_published():
                raise RuntimeError('broker_ack_timeout')
            file.unlink()


def sample(tick):
    phase = tick % 40
    yield contract.event('sim-pump-01', tick, dict(frequency=round(43+3*math.sin(tick/5),2), pressure=0.92 if 25 <= phase < 30 else round(0.55+0.04*math.sin(tick/7),3), running=1))
    yield contract.event('sim-transformer-01', tick, dict(voltage=round(398+3*math.sin(tick/4),1), temperature=92 if 30 <= phase < 35 else round(62+2*math.sin(tick/6),1), power=round(500+30*math.sin(tick/8),1)))


def main():
    import paho.mqtt.client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='zc-lab-virtual-gateway', protocol=mqtt.MQTTv311)
    client.reconnect_delay_set(1, 5)
    client.max_inflight_messages_set(1)
    client.max_queued_messages_set(100)
    outbox = Outbox(os.environ.get('ZC_LAB_OUTBOX', '/outbox'))
    client.connect_async(os.environ.get('ZC_LAB_MQTT_HOST', 'broker'), 1883, 20)
    client.loop_start()
    tick = int(time.time())
    try:
        while True:
            started = time.monotonic()
            try:
                # Drain an already full buffer before attempting new acquisition.
                if client.is_connected():
                    outbox.flush(client)
                for p in sample(tick):
                    outbox.append(p)
                if client.is_connected():
                    outbox.flush(client)
            except (OSError, ValueError, RuntimeError):
                print('Gateway backlog retained; retrying when storage/broker recovers.', flush=True)
            tick += 1
            threading.Event().wait(max(0.1, 1-(time.monotonic()-started)))
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == '__main__':
    main()
