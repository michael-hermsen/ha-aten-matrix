# Changelog

## 0.1.1

- Read the routing and firmware from the `read` reply of the VM0404HA (firmware V1.1.105:
  `Out01: In03, Out ON , CEC OFF,` and `FW version:V1.1.105`), so the selects show the
  real input instead of staying unknown. `Out OFF` marks the output as off; `CEC OFF` is ignored.
- Tests: pin `habluetooth` to the version Home Assistant 2026.10.4 expects.

## 0.1.0

- First release: config flow with serial port selector, select entity per output,
  input names in the options, `aten_matrix.send_command` action with response,
  automatic reconnect, diagnostics, English and Dutch translations.
