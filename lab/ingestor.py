"""Commit PostgreSQL transaction before acknowledging an MQTT delivery."""
import os
import time
from pathlib import Path
from . import contract, storage


def main():
    import paho.mqtt.client as mqtt
    storage.migrate()
    ready = Path('/tmp/zc-subscribed')
    ready.unlink(missing_ok=True)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='zc-lab-ingestor-v1', clean_session=False,
                         protocol=mqtt.MQTTv311, manual_ack=True)
    client.reconnect_delay_set(1, 5)
    def connected(c, userdata, flags, reason, properties):
        if reason == 0:
            c.subscribe(contract.TOPIC, qos=1)
    def message(c, userdata, msg):
        try:
            if msg.topic != contract.TOPIC:
                raise ValueError('unexpected_topic')
            storage.ingest(msg.payload)
        except ValueError as exc:
            try:
                storage.reject(msg.payload, str(exc))
            except Exception:
                c.disconnect()
                return
        except Exception:
            # No ACK on transient storage failure: reconnect the same session.
            print('Database unavailable; delivery not acknowledged.', flush=True)
            c.disconnect()
            return
        c.ack(msg.mid, msg.qos)
    client.on_connect = connected
    client.on_message = message
    def subscribed(c, userdata, mid, reasons, properties):
        if not any(getattr(r, 'is_failure', False) for r in reasons):
            ready.touch()
    def disconnected(c, userdata, flags, reason, properties):
        ready.unlink(missing_ok=True)
    client.on_subscribe = subscribed
    client.on_disconnect = disconnected
    while True:
        try:
            client.connect(os.environ.get('ZC_LAB_MQTT_HOST', 'broker'), 1883, 20)
            client.loop_forever(retry_first_connection=True)
        except (OSError, RuntimeError):
            print('MQTT reconnect pending.', flush=True)
        time.sleep(1)


if __name__ == '__main__':
    main()
