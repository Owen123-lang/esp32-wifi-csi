"""Exercise three ESP32-S3 firmware instances over a synthetic UART relay."""

import argparse
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import hashlib
import json
import math
import shutil
import socket
import struct
import subprocess
import time

from csi_tools.processing import align_recording
from csi_tools.protocol import load_json, parse_line, validate_config
from csi_tools.recording import create_recording, finalize, write_json

from run_espemu import ROLES


PROBE = struct.Struct("<IIIIQ")
WORD = struct.Struct("<I")
MAGIC = 0x31495343
SCENARIOS = ("baseline", "loss-a", "outage-b", "silent-b", "bad-marker-a", "duplicate-a", "reboot-b")


class UnexpectedReboot(RuntimeError):
    def __init__(self, role):
        super().__init__(f"{role} rebooted; see the UART logs")
        self.role = role


def uart_records(path):
    with path.open("rb") as stream:
        for line in stream:
            if line.endswith(b"\n") and line.lstrip().startswith(b"{"):
                yield parse_line(line)


def wait_for_records(logs, processes, required, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        records = {role: [] for role in ROLES}
        for role, path in logs.items():
            code = processes[role].poll()
            if code is not None:
                raise RuntimeError(f"{role} emulator exited with code {code}; see {path.parent}")
            records[role] = list(uart_records(path))
            if any(row["device_id"] != role for row in records[role]):
                raise RuntimeError(f"{role} emitted an incorrect device ID")
        counts = {role: Counter(row["kind"] for row in rows) for role, rows in records.items()}
        for role, row in counts.items():
            if row["BOOT"] > 1:
                raise UnexpectedReboot(role)
        if all(counts[role][kind] >= minimum for (role, kind), minimum in required.items()):
            return records
        time.sleep(0.1)
    raise TimeoutError(f"UART records not received: required {required}, observed {counts}")


def reserve_ports(count):
    with ExitStack() as stack:
        reservations = [stack.enter_context(socket.socket()) for _ in range(count)]
        for item in reservations:
            item.bind(("127.0.0.1", 0))
        return [item.getsockname()[1] for item in reservations]


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def read_exact(connection, length, deadline, description):
    data = bytearray()
    while len(data) < length:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Timed out waiting for {description}")
        connection.settimeout(remaining)
        try:
            chunk = connection.recv(length - len(data))
        except TimeoutError as error:
            raise TimeoutError(f"Timed out waiting for {description}") from error
        if not chunk:
            raise ConnectionError(f"UART closed while waiting for {description}")
        data.extend(chunk)
    return bytes(data)


def relay(ports, scenario, count, timeout, control_port):
    accepted = {role: set() for role in ROLES[1:]}
    expected = {(role, kind): 0 for role in ROLES[1:] for kind in ("MARKER", "CSI")}
    expected["tx", "TX"] = count
    with ExitStack() as stack:
        links = {role: stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout))
                 for role, port in ports.items()}
        links["tx"].sendall(WORD.pack(count))
        deadline = time.monotonic() + timeout
        for expected_sequence in range(count):
            packet = read_exact(links["tx"], PROBE.size, deadline, f"TX probe {expected_sequence}")
            magic, boot, sequence, reserved, tx_time = PROBE.unpack(packet)
            if magic != MAGIC or sequence != expected_sequence or reserved:
                raise ValueError(f"Unexpected TX probe at index {expected_sequence}: {packet.hex()}")
            delivered = {}
            for role in ROLES[1:]:
                if role == "rx-a" and scenario == "loss-a" and sequence % 10 == 0:
                    continue
                if role == "rx-b" and (scenario == "silent-b" or
                                       scenario == "outage-b" and count // 3 <= sequence < 2 * count // 3):
                    continue
                damaged = role == "rx-a" and scenario == "bad-marker-a" and sequence == count // 2
                wire = PROBE.pack(magic, boot, sequence, 1, tx_time) if damaged else packet
                copies = 2 if role == "rx-a" and scenario == "duplicate-a" and sequence == count // 2 else 1
                links[role].sendall(wire)
                delivered[role] = (wire, copies)
                expected[role, "CSI"] += copies
                if not damaged:
                    expected[role, "MARKER"] += copies
                    accepted[role].add(sequence)
            # Keep each emulator's virtual UART input bounded to one probe.
            for role, (wire, copies) in delivered.items():
                for index in range(copies):
                    if index:
                        links[role].sendall(wire)
                    ack = read_exact(links[role], WORD.size, deadline, f"{role} ACK for probe {sequence}")
                    if WORD.unpack(ack)[0] != sequence:
                        raise ValueError(f"{role} acknowledged an incorrect probe")
            if control_port is not None and sequence == count // 2:
                with socket.create_connection(("127.0.0.1", control_port), timeout) as control:
                    control.sendall(b"reset --soft\n")
                    reply = control.recv(1024)
                    if not reply or reply.lstrip().lower().startswith((b"error", b"unknown")):
                        raise RuntimeError(f"RX-B reset request failed: {reply!r}")
                break
    return expected, len(accepted["rx-a"] & accepted["rx-b"])


def run(emulator, images, folder, scenario, count, timeout, config, metadata):
    settings = folder / "emulator-settings.json"
    folder.mkdir(parents=True, exist_ok=False)
    write_json(settings, {"autoupdate": False})
    version = subprocess.run([emulator, "--version"], capture_output=True, text=True,
                             timeout=10, check=True).stdout.strip()
    logs = {role: folder / f"{role}.uart.log" for role in ROLES}
    reserved = reserve_ports(len(ROLES) + (scenario == "reboot-b"))
    ports = dict(zip(ROLES, reserved[:len(ROLES)]))
    control_port = reserved[-1] if scenario == "reboot-b" else None
    with ExitStack() as stack:
        processes = {}
        for role in ROLES:
            console = stack.enter_context(logs[role].open("wb"))
            diagnostics = stack.enter_context((folder / f"{role}.esp-emu.log").open("wb"))
            command = [emulator, "--chip", "esp32s3", "--firmware", str(images[role]),
                       "--config", str(settings), "--log-color", "never",
                       "--net", "user,net=10.0.2.0/24,restrict=yes",
                       "--uart1-tcp", f"127.0.0.1:{ports[role]}"]
            if control_port is not None and role == "rx-b":
                command.extend(("--control-tcp", f"127.0.0.1:{control_port}"))
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                       stdout=console, stderr=diagnostics)
            stack.callback(stop, process)
            processes[role] = process

        records = wait_for_records(logs, processes, {(role, "BOOT"): 1 for role in ROLES}, timeout)
        boots = [next(row for row in records[role] if row["kind"] == "BOOT") for role in ROLES]
        if any(row.get("synthetic") is not True or row.get("transport") != "emulated_uart" for row in boots):
            raise ValueError("Expected all three images to declare synthetic UART transport")
        radio = config["radio"]
        for row in boots:
            if any(row[key] != radio[config_key] for key, config_key in (
                ("channel", "channel"), ("nominal_rate_hz", "nominal_rate_hz"), ("idf", "idf_version")
            )):
                raise ValueError(f"{row['device_id']} emulation image does not match the host radio config")
        expected, shared = relay(ports, scenario, count, timeout, control_port)
        if control_port is not None:
            try:
                wait_for_records(logs, processes, {("rx-b", "BOOT"): 2}, timeout)
            except UnexpectedReboot as error:
                if error.role != "rx-b":
                    raise
                report = {"emulator": version, "transport": "emulated_uart", "synthetic": True,
                          "scenario": scenario, "outcome": "rejected_reboot",
                          "reset_after_sequence": count // 2, "error": str(error)}
                write_json(folder / "report.json", report)
                return report
            raise RuntimeError("RX-B reset did not invalidate the recording")
        records = wait_for_records(logs, processes, expected, timeout)

    for (role, kind), required in expected.items():
        observed = sum(row["kind"] == kind for row in records[role])
        if observed != required:
            raise ValueError(f"{role} {kind}: expected {required}, observed {observed}")
    sends = [row for row in records["tx"] if row["kind"] == "TX"]
    if [row["app_seq"] for row in sends if row["send_status"] == 0] != list(range(count)):
        raise ValueError("TX UART log did not confirm every forwarded probe")

    metadata = {**metadata, "consent_confirmed": True, "notes": "Synthetic emulated UART fixture"}
    recording = create_recording(folder / "recording", config, metadata, synthetic=True)
    with (recording / "raw.ndjson").open("x", encoding="utf-8") as out:
        for role in ROLES:
            for record in records[role]:
                out.write(json.dumps(record) + "\n")
    finalize(recording, "complete", {
        "emulator": version, "transport": "emulated_uart", "scenario": scenario,
        "firmware_sha256": {role: hashlib.sha256(image.read_bytes()).hexdigest()
                            for role, image in images.items()},
    })
    report = {"emulator": version, "transport": "emulated_uart", "synthetic": True,
              "scenario": scenario, "tx_probes": count, "expected_shared": shared}
    try:
        result = align_recording(recording, allow_empty=True)[-1]
    except ValueError as error:
        if scenario != "duplicate-a" or "Duplicate application sequence" not in str(error):
            raise
        report.update(outcome="rejected_duplicate", error=str(error))
    else:
        if scenario == "duplicate-a" or result["shared_packets"] != shared:
            raise ValueError(f"QC did not return the expected result: {result}")
        report.update(outcome="matching" if shared else "no_shared_packets", qc=result)
    write_json(folder / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emulator", default="esp-emu")
    parser.add_argument("--firmware-dir", type=Path, default=Path("runs/espemu-topology-firmware"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", choices=SCENARIOS, default="baseline")
    parser.add_argument("--count", type=int, default=1200)
    parser.add_argument("--timeout", type=float, default=45)
    parser.add_argument("--config", type=Path, default=Path("espnow/configs/pilot.example.json"))
    parser.add_argument("--metadata", type=Path, default=Path("espnow/configs/recording.example.json"))
    args = parser.parse_args()

    emulator = shutil.which(args.emulator)
    if emulator is None:
        parser.error(f"esp-emu executable not found: {args.emulator}")
    if not 3 <= args.count <= 20000 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("use 3 to 20000 probes and a positive timeout")
    images = {role: args.firmware_dir / role / "qemu-flash.bin" for role in ROLES}
    for path in images.values():
        if not path.is_file():
            parser.error(f"merged flash image not found: {path}")
    try:
        report = run(emulator, images, args.output, args.scenario, args.count, args.timeout,
                     validate_config(load_json(args.config)), load_json(args.metadata))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{report['scenario']}: {report['outcome']}; report: {args.output / 'report.json'}")


if __name__ == "__main__":
    main()
