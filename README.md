# ATEN Matrix (RS-232) for Home Assistant

Control an ATEN VanCryst HDMI matrix switch (VM0404 / VM0404H / VM0404HA, VM0808 family)
from Home Assistant over its RS-232 port.

- One **select** entity per output: pick the input it shows, or `off`.
- Your own **input names** (for example *Nintendo, PS4, PS5, PC*).
- An action **`aten_matrix.send_command`** that sends any raw command and returns the
  matrix' reply, for scripts and troubleshooting.
- Reconnects automatically when the cable or USB adapter is unplugged; entities are
  unavailable meanwhile.
- Works with a USB-to-RS232 adapter on the Home Assistant host, or with an ESPHome
  serial proxy.
- Diagnostics include the last 50 lines of serial traffic.

## Requirements

- Home Assistant 2026.10 or newer.
- A serial connection to the matrix' RS-232 port: 19200 baud, 8 data bits, no parity,
  1 stop bit (8N1), no flow control. Use a straight (not null-modem) cable unless your
  adapter says otherwise.

## Installation

Through the Home Assistant Marketplace (HACS):

1. **Settings → Marketplace → ⋮ → Custom repositories**, add
   `https://github.com/michael-hermsen/ha-aten-matrix` as type *Integration*.
2. Download **ATEN Matrix (RS-232)** and restart Home Assistant.
3. **Settings → Devices & services → Add integration → ATEN Matrix (RS-232)**, choose the
   serial port and the model.
4. Optional: **Configure** to name the inputs.

## Entities

| Entity | Description |
| --- | --- |
| `select.<matrix>_output_N` | Input shown on output N; `off` switches the output off. |

When the matrix does not report its routing, the entities are marked *assumed state*:
Home Assistant then shows the last input it selected itself, which can be wrong after
someone used the front panel or IR remote.

## Actions

### `aten_matrix.send_command`

| Field | Description |
| --- | --- |
| `config_entry_id` | The matrix. |
| `command` | Raw command without line ending, for example `read` or `sw i02 o01`. |

The response contains the lines the matrix sent back:

```yaml
action: aten_matrix.send_command
data:
  config_entry_id: 01J...
  command: read
response_variable: reply
```

Useful commands (see the ATEN manual for the full list):

| Command | Meaning |
| --- | --- |
| `sw i02 o01` | Input 2 to output 1 |
| `sw i03 o*` | Input 3 to all outputs |
| `sw o01 off` / `sw o01 on` | Output 1 off / on |
| `read` | Status and firmware |
| `echo on` | Acknowledge every command (the integration turns this on) |

## Removing

Delete the integration under **Settings → Devices & services**, then remove it in the
Marketplace and restart.

## Development

```bash
pip install -r requirements_test.txt
pytest -p no:respx
ruff check . && ruff format --check .
```

Bug reports with diagnostics attached are welcome in the
[issue tracker](https://github.com/michael-hermsen/ha-aten-matrix/issues).

This project is not affiliated with ATEN International.
