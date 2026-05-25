import time
import json
import paho.mqtt.client as mqtt
from pymodbus.client import ModbusSerialClient

# --- Configuration ---
SERIAL_PORT = '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A50285BI-if00-port0'
BAUD_RATE = 9600
READ_INTERVAL = 2.0

MQTT_BROKER = '127.0.0.1'
MQTT_PORT = 1883
MQTT_KEEPALIVE = 60
MQTT_DEBUG = False  # Set True to log every MQTT publish

# Register Offsets based on Log Analysis [2] and Register Map [4]
REG_PACK_VOLTAGE = 0
REG_PACK_CURRENT = 1
REG_CELL_START = 2
REG_CELL_COUNT = 15
REG_TEMP_START = 18
REG_TEMP_COUNT = 3
REG_SOC = 21
REG_SOH = 22
REG_DESIGN_CAP = 23
REG_REMAIN_CAP = 24


def parse_signed_16(val):
    return val if val < 32768 else val - 65536


def build_mqtt_client():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id='unipower_bms')
    client.on_connect = on_mqtt_connect
    client.on_disconnect = on_mqtt_disconnect
    client.on_publish = on_mqtt_publish
    try:
        client.connect(MQTT_BROKER, MQTT_PORT, MQTT_KEEPALIVE)
        client.loop_start()
        return client
    except Exception as e:
        print(f"⚠️  MQTT connect failed: {e}")
        return None


def on_mqtt_connect(client, userdata, flags, rc, properties):
    if rc == 0:
        print("✅ Connected to MQTT broker")
    else:
        print(f"❌ MQTT connect returned code {rc}")


def on_mqtt_disconnect(client, userdata, rc, properties):
    if rc != 0:
        print("⚠️  Disconnected from MQTT broker")


def on_mqtt_publish(client, userdata, mid, rc, properties):
    pass


def publish_ha_discovery(mqtt_client, slave_name, slave_id):
    device_id = f"unipower_{slave_id}"
    ha_prefix = "homeassistant"
    base_topic = f"unipower/pack_{slave_id}"

    sensors = [
        {
            "key": "voltage",
            "name": f"{slave_name} Voltage",
            "unit": "V",
            "icon": "mdi:silver",
            "state_class": "measurement",
        },
        {
            "key": "current",
            "name": f"{slave_name} Current",
            "unit": "A",
            "icon": "mdi:current-ac",
            "state_class": "measurement",
        },
        {
            "key": "soc",
            "name": f"{slave_name} SOC",
            "unit": "%",
            "icon": "mdi:battery",
            "state_class": "measurement",
        },
        {
            "key": "soh",
            "name": f"{slave_name} SOH",
            "unit": "%",
            "icon": "mdi:battery-outline",
        },
        {
            "key": "remain_capacity",
            "name": f"{slave_name} Remaining Capacity",
            "unit": "Ah",
            "icon": "mdi:battery-50",
            "state_class": "measurement",
        },
        {
            "key": "design_capacity",
            "name": f"{slave_name} Design Capacity",
            "unit": "Ah",
            "icon": "mdi:battery",
        },
    ]

    for i in range(REG_CELL_COUNT):
        sensors.append({
            "key": f"cell_{i+1}",
            "name": f"{slave_name} Cell {i+1}",
            "unit": "V",
            "icon": "mdi:battery-minus",
            "state_class": "measurement",
        })

    for i in range(REG_TEMP_COUNT):
        sensors.append({
            "key": f"temp_{i+1}",
            "name": f"{slave_name} Temperature {i+1}",
            "unit": "°C",
            "icon": "mdi:thermometer",
            "state_class": "measurement",
        })

    for sensor in sensors:
        config = {
            "name": sensor["name"],
            "unique_id": f"{device_id}_{sensor['key']}",
            "state_topic": f"{base_topic}/{sensor['key']}",
            "unit_of_measurement": sensor["unit"],
            "icon": sensor["icon"],
            "device": {
                "identifiers": [device_id],
                "name": slave_name,
                "manufacturer": "Unipower",
                "model": f"BMS Pack {slave_id}",
            },
        }
        if "state_class" in sensor:
            config["state_class"] = sensor["state_class"]

        config_topic = (
            f"{ha_prefix}/sensor/{device_id}/{sensor['key']}/config"
        )
        mqtt_client.publish(config_topic, json.dumps(config), retain=True)

    # Battery level sensor for HA battery entity
    battery_config = {
        "name": f"{slave_name} Battery Level",
        "unique_id": f"{device_id}_battery_level",
        "state_topic": f"{base_topic}/soc",
        "availability_topic": f"{base_topic}/availability",
        "payload_available": "online",
        "payload_not_available": "offline",
        "unit_of_measurement": "%",
        "device_class": "battery",
        "state_class": "measurement",
        "device": {
            "identifiers": [device_id],
            "name": slave_name,
            "manufacturer": "Unipower",
            "model": f"BMS Pack {slave_id}",
        },
    }
    batt_topic = f"{ha_prefix}/sensor/{device_id}/battery_level/config"
    mqtt_client.publish(batt_topic, json.dumps(battery_config), retain=True)
    print(f"   Published HA discovery for {slave_name}")


def publish_pack_data(mqtt_client, slave_id, data):
    base_topic = f"unipower/pack_{slave_id}"

    def pub(topic, payload):
        mqtt_client.publish(topic, payload)
        if MQTT_DEBUG:
            print(f"   MQTT PUB: {topic} -> {payload}")

    pub(f"{base_topic}/availability", "online")
    pub(f"{base_topic}/voltage", f"{data['pack_voltage']:.2f}")
    pub(f"{base_topic}/current", f"{data['pack_current']:+.2f}")
    pub(f"{base_topic}/soc", str(data['soc']))
    pub(f"{base_topic}/soh", str(data['soh']))
    pub(f"{base_topic}/remain_capacity", str(data['remain_capacity']))
    pub(f"{base_topic}/design_capacity", str(data['design_capacity']))

    for i, v in enumerate(data['cell_voltages'], 1):
        payload = f"{v:.3f}" if v is not None else "unavailable"
        pub(f"{base_topic}/cell_{i}", payload)

    for i, t in enumerate(data['temperatures'], 1):
        payload = f"{t:.1f}" if t is not None else "unavailable"
        pub(f"{base_topic}/temp_{i}", payload)

    # Full JSON payload on a summary topic
    pub(f"{base_topic}/json", json.dumps(data))

    # Ensure publish queue is flushed to broker
    mqtt_client.loop_misc()
    time.sleep(0.05)


def read_and_display_bms_data():
    mqtt_client = build_mqtt_client()
    client = ModbusSerialClient(port=SERIAL_PORT, baudrate=BAUD_RATE, timeout=1)

    if not client.connect():
        print("❌ Failed to connect to BMS via Modbus.")
        if mqtt_client:
            mqtt_client.loop_stop()
        return

    print("✅ Connected to BMS. Pulling data every 2 seconds... (Ctrl+C to stop)\n")

    SLAVE_CONFIGS = [
        {"id": 1, "name": "Unipower 1"},
        {"id": 2, "name": "Unipower 2"},
    ]

    # Publish Home Assistant discovery config once
    if mqtt_client:
        for cfg in SLAVE_CONFIGS:
            publish_ha_discovery(mqtt_client, cfg["name"], cfg["id"])

    try:
        while True:
            for cfg in SLAVE_CONFIGS:
                slave_id = cfg["id"]
                slave_name = cfg["name"]

                print(f"\n{'='*42}")
                print(f"  {slave_name} (Slave ID: {slave_id})")
                print(f"{'='*42}")

                result = client.read_holding_registers(
                    address=0, count=39, slave=slave_id
                )

                if result.isError():
                    print(f"  Modbus error for {slave_name}: {result}")
                    if mqtt_client:
                        mqtt_client.publish(
                            f"unipower/pack_{slave_id}/availability",
                            "offline",
                        )
                else:
                    registers = result.registers

                    pack_voltage = registers[REG_PACK_VOLTAGE] * 0.01
                    raw_current = registers[REG_PACK_CURRENT]
                    pack_current = parse_signed_16(raw_current) * 0.01

                    cell_voltages = []
                    for i in range(REG_CELL_COUNT):
                        val = registers[REG_CELL_START + i]
                        cell_voltages.append(val * 0.001 if val != 0xFFFF else None)

                    temperatures = []
                    for i in range(REG_TEMP_COUNT):
                        val = registers[REG_TEMP_START + i]
                        temperatures.append(val * 1.0 if val != 0xFFFF else None)

                    soc = registers[REG_SOC]
                    soh = registers[REG_SOH]
                    design_cap = registers[REG_DESIGN_CAP]
                    remain_cap = registers[REG_REMAIN_CAP]

                    # Console output
                    print(f"  Pack Voltage:    {pack_voltage:.2f} V")
                    print(f"  Pack Current:    {pack_current:+.2f} A")
                    print(
                        f"  Temperatures:    "
                        f"{[f'{t:.1f} C' if t else 'N/A' for t in temperatures]}"
                    )
                    print(f"  SOC:             {soc}%")
                    print(f"  SOH:             {soh}%")
                    print(f"  Capacity:        {remain_cap} Ah / {design_cap} Ah")

                    print("  Cell Voltages:")
                    for i, v in enumerate(cell_voltages, 1):
                        if v:
                            status = "OK" if 3.20 <= v <= 3.40 else "WARN"
                            print(f"    Cell {i:2d}: {v:.3f} V [{status}]")
                        else:
                            print(f"    Cell {i:2d}: N/A")
                    print("-" * 42)

                    # MQTT publish
                    if mqtt_client:
                        pack_data = {
                            "pack_voltage": round(pack_voltage, 2),
                            "pack_current": round(pack_current, 2),
                            "cell_voltages": [
                                round(v, 3) if v else None
                                for v in cell_voltages
                            ],
                            "temperatures": [
                                round(t, 1) if t else None
                                for t in temperatures
                            ],
                            "soc": soc,
                            "soh": soh,
                            "design_capacity": design_cap,
                            "remain_capacity": remain_cap,
                        }
                        publish_pack_data(
                            mqtt_client, slave_id, pack_data
                        )

                time.sleep(READ_INTERVAL)

    except KeyboardInterrupt:
        print("\n  Exiting gracefully...")
    finally:
        # Publish offline status
        if mqtt_client:
            for cfg in SLAVE_CONFIGS:
                mqtt_client.publish(
                    f"unipower/pack_{cfg['id']}/availability",
                    "offline",
                )
            mqtt_client.loop_stop()
        client.close()
        print("  Modbus connection closed.")


if __name__ == "__main__":
    read_and_display_bms_data()
