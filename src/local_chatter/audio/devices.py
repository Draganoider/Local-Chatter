"""WASAPI-filtered device enumeration.

Run `python -m local_chatter.audio.devices` to print available input/output devices.
"""
from __future__ import annotations

from dataclasses import dataclass

import sounddevice as sd


@dataclass(frozen=True)
class DeviceInfo:
    index: int
    name: str
    channels: int


def _wasapi_index() -> int | None:
    for i, api in enumerate(sd.query_hostapis()):
        if "WASAPI" in api["name"]:
            return i
    return None


def _list(input_side: bool) -> list[DeviceInfo]:
    api_idx = _wasapi_index()
    out: list[DeviceInfo] = []
    for i, d in enumerate(sd.query_devices()):
        if api_idx is not None and d["hostapi"] != api_idx:
            continue
        ch = d["max_input_channels"] if input_side else d["max_output_channels"]
        if ch < 1:
            continue
        out.append(DeviceInfo(index=i, name=d["name"], channels=ch))
    return out


def list_input_devices() -> list[DeviceInfo]:
    return _list(True)


def list_output_devices() -> list[DeviceInfo]:
    return _list(False)


def _find(devices: list[DeviceInfo], name: str) -> int | None:
    if not name:
        return None
    needle = name.lower()
    for d in devices:
        if d.name.lower() == needle:
            return d.index
    for d in devices:
        if needle in d.name.lower():
            return d.index
    return None


def find_input_index(name: str) -> int | None:
    return _find(list_input_devices(), name)


def find_output_index(name: str) -> int | None:
    return _find(list_output_devices(), name)


def main() -> None:
    print("Input devices (WASAPI):")
    for d in list_input_devices():
        print(f"  [{d.index:>3}] {d.name}  ({d.channels}ch)")
    print("\nOutput devices (WASAPI):")
    for d in list_output_devices():
        print(f"  [{d.index:>3}] {d.name}  ({d.channels}ch)")


if __name__ == "__main__":
    main()
