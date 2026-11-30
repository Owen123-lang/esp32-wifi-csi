"""Run the three ESP32-S3 firmware profiles as independent esp-emu instances."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


ROLES = ("tx", "rx-a", "rx-b")


def examine_uart(path, role):
    counts = Counter()
    error = None
    expression = None
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("ESP-ROM:esp32s3"):
                counts["ROM"] += 1
            if error is None and ("ESP_ERROR_CHECK failed" in line or "abort() was called" in line):
                error = line.strip()
            if error and expression is None and line.startswith("expression: "):
                expression = line.removeprefix("expression: ").strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict) or event.get("device_id") != role:
                continue
            kind = event.get("kind")
            if kind in ("BOOT", "TX", "MARKER", "CSI"):
                counts[kind] += 1
            if kind == "TX" and isinstance(event.get("send_status"), int):
                counts["TX_API_ACCEPTED"] += int(event["send_status"] == 0)
    return {
        "rom_boots": counts["ROM"],
        "boot_events": counts["BOOT"],
        "tx_attempts": counts["TX"],
        "tx_api_accepted": counts["TX_API_ACCEPTED"],
        "marker_events": counts["MARKER"],
        "csi_events": counts["CSI"],
        "first_firmware_error": error,
        "first_failed_expression": expression,
    }


def emulate(emulator, image, config, directory, role, seconds):
    uart = directory / f"{role}.uart.log"
    diagnostics = directory / f"{role}.esp-emu.log"
    with uart.open("wb") as stdout, diagnostics.open("wb") as stderr:
        try:
            result = subprocess.run(
                [emulator, "--chip", "esp32s3", "--firmware", str(image), "--config", str(config),
                 "--log-color", "never", "--net", "user,net=10.0.2.0/24,restrict=yes"],
                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=seconds,
            )
            exit_code = result.returncode
        except subprocess.TimeoutExpired:
            exit_code = None
    return {
        "firmware_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "process_exit_code": exit_code,
        "timed_out": exit_code is None,
        **examine_uart(uart, role),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emulator", default="esp-emu", help="esp-emu executable name or path")
    parser.add_argument("--firmware-dir", type=Path, default=Path("runs/docker/firmware"))
    parser.add_argument("--output", type=Path, required=True, help="new directory for logs and summary")
    parser.add_argument("--seconds", type=int, default=25, help="wall-clock limit per instance")
    args = parser.parse_args()

    emulator = shutil.which(args.emulator)
    if emulator is None:
        parser.error(f"esp-emu executable not found: {args.emulator}")
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    if args.output.exists():
        parser.error(f"output directory already exists: {args.output}")
    images = {role: args.firmware_dir / role / "qemu-flash.bin" for role in ROLES}
    for image in images.values():
        if not image.is_file():
            parser.error(f"merged flash image not found: {image}")

    version = subprocess.run(
        [emulator, "--version"], capture_output=True, text=True, timeout=10, check=True
    ).stdout.strip()
    args.output.mkdir(parents=True, exist_ok=False)
    config = args.output / "emulator-settings.json"
    config.write_text('{"autoupdate": false}\n', encoding="utf-8")
    with ThreadPoolExecutor(max_workers=len(ROLES)) as pool:
        jobs = {
            role: pool.submit(emulate, emulator, image, config, args.output, role, args.seconds)
            for role, image in images.items()
        }
        results = {role: job.result() for role, job in jobs.items()}

    boot_check_passed = all(
        row["boot_events"] == 1 and row["first_firmware_error"] is None
        and row["process_exit_code"] in (None, 0)
        for row in results.values()
    )
    summary = {
        "emulator": version,
        "capture_seconds": args.seconds,
        "shared_radio_configured": False,
        "boot_check_passed": boot_check_passed,
        "roles": results,
    }
    report = json.dumps(summary, indent=2)
    (args.output / "summary.json").write_text(report + "\n", encoding="utf-8")
    print(report)
    return 0 if boot_check_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
