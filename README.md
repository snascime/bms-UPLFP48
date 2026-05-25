# Unipower BMS Monitor

Reads real-time data from a **Unipower UPLFP48-1003U** battery (48V 100Ah) via its **LL15S100P10G1** BMS using Modbus RT over RS485, and publishes telemetry to an MQTT broker for [Home Assistant](https://www.home-assistant.io/) integration via the native MQTT discovery protocol.

The BMS manufacturer page can be found at [Hunan GCE](https://www.hngce.com/sale-32590526-15s-48v-100a-master-bms-for-telecom-base-station-battery-energy-storage-system.html).

## Hardware

| Component | Model |
|---|---|
| Battery | Unipower UPLFP48-1003U (15S 48V 100Ah LiFePO4) |
| BMS | LL15S100P10G1 (15S master BMS) |
| USB → RS485 Adapter | USB 2.0 to Serial RS485 FTDI FT232RL |

### Connection Diagram

The FT232RL adapter bridges USB to RS485 (Modbus RTU) for communication with the BMS.

![FT232RL USB to RS485 Adapter](images/ft232rl.png)

## How It Works

1. Connects to the BMS via Modbus RTU over the serial port (`/dev/serial/by-id/...`).
2. Reads holding registers at a 2-second interval:
   - Pack voltage & current
   - Per-cell voltages (15 cells)
   - Temperature sensors (3 sensors)
   - SOC, SOH, design capacity, remaining capacity
3. Publishes each metric as an individual MQTT topic under `unipower/pack_<id>/`.
4. Sends Home Assistant MQTT discovery payloads so sensors auto-appear in HA.
5. Supports multiple BMS slave IDs (defaults to 2 packs).

## Requirements

- Python 3.10+
- Linux (serial device paths are Linux-specific)
- Running MQTT broker (e.g., Mosquitto, EMQX)
- Home Assistant (optional, for auto-discovery)

Python dependencies:

```
pymodbus>=3.0.0
paho-mqtt>=2.0.0
```

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure serial port

Edit `unipower_ms.py` and set `SERIAL_PORT` to the USB-to-RS485 adapter path:

```python
SERIAL_PORT = '/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_XXXXXXXX-if00-port0'
```

Find your device path with:

```bash
ls -l /dev/serial/by-id/
```

### 3. Configure MQTT broker

Edit the broker address in `unipower_ms.py`:

```python
MQTT_BROKER = '127.0.0.1'
MQTT_PORT = 1883
```

### 4. Configure slave IDs

If you have a single BMS, edit `SLAVE_CONFIGS` inside `read_and_display_bms_data()`:

```python
SLAVE_CONFIGS = [
    {"id": 1, "name": "Unipower 1"},
]
```

### 5. Run

```bash
python unipower_ms.py
```

## MQTT Topics

For each configured slave, the following topics are published:

| Topic | Payload | Description |
|---|---|---|
| `unipower/pack_N/availability` | `online` / `offline` | Connection status |
| `unipower/pack_N/voltage` | `51.23` | Pack voltage (V) |
| `unipower/pack_N/current` | `+2.50` | Pack current (A, signed) |
| `unipower/pack_N/soc` | `85` | State of charge (%) |
| `unipower/pack_N/soh` | `98` | State of health (%) |
| `unipower/pack_N/remain_capacity` | `85` | Remaining capacity (Ah) |
| `unipower/pack_N/design_capacity` | `100` | Design capacity (Ah) |
| `unipower/pack_N/cell_1` … `cell_15` | `3.312` | Individual cell voltage (V) |
| `unipower/pack_N/temp_1` … `temp_3` | `25.0` | Temperature sensor (°C) |
| `unipower/pack_N/json` | `{...}` | Full JSON snapshot |

Home Assistant discovery configs are published under `homeassistant/sensor/unipower_N/<key>/config`.

## Modbus Register Map

| Register | Field | Scale |
|---|---|---|
| 0 | Pack Voltage | × 0.01 V |
| 1 | Pack Current | × 0.01 A (signed) |
| 2–16 | Cell Voltages (15) | × 0.001 V |
| 18–20 | Temperatures (3) | × 1.0 °C |
| 21 | SOC | % |
| 22 | SOH | % |
| 23 | Design Capacity | Ah |
| 24 | Remaining Capacity | Ah |

## License

MIT
