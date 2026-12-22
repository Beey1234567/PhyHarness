# Extensible Multi-Physics Node Slots (v1.0+ Roadmap)

This directory reserves first-class plugin slots aligned with `schemas/hardware_ir.py`:

- `thermal/`: Electro-thermal PCB copper + TIM silicone pad + 5-face natural convection enclosure solver nodes.
- `acoustics/`: Speaker cavity acoustic resonance, microphone port sealing, and mechanical micro-vibration rib nodes.
- `optics_photonics/`: High-speed optical transceiver (800G/1.6T) waveguide coupling, VCSEL/PD alignment, and optical FOV keepout nodes.

See [docs/node_plugin_sdk.md](../../docs/node_plugin_sdk.md) for the `TOVNodeBase` implementation contract.
