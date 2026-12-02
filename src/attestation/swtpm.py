"""Each drone has its own software TPM (swtpm)
Handles starting the TPM, enrolling drones, extending PCRs, and generating and verifying TPM quotes.

PCR 8 stores measurements of the mission agent code, PCR 9 stores measurements of the flight parameters, 
and PCR 10 stores measurements of the PX4 firmware.

Each drone's TPM runs on port `TPM_PORT_BASE + 2*i`, with its control port being the next port. 
The private attestation key (AK) stays inside the drone's TPM, and only the public key (`ak.pem`) is shared with the ground station during enrollment.
"""
import base64
import binascii
import os
import re
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

AK_HANDLE = "0x81000100"  # persistent (0x81...), so quotes don't fill swtpm's object slots
PCR_SOFTWARE = 8          # mission-agent code
PCR_CONFIG = 9            # flight parameters
PCR_FIRMWARE = 10         # PX4 binary
PCR_SELECTION = f"sha256:{PCR_SOFTWARE},{PCR_CONFIG},{PCR_FIRMWARE}"
QUOTE_FILES = ("msg", "sig", "pcrs")

_NONCE = re.compile(r"(?:[0-9a-f]{2}){1,64}")
_PCR_LINE = re.compile(r"^\s*(\d+)\s*:\s*0x([0-9A-Fa-f]{64})\s*$", re.MULTILINE)


def tpm_port(drone_id: int) -> int:
    return int(os.environ.get("TPM_PORT_BASE", "2321")) + 2 * drone_id


def _tpm(drone_id: int, *args: str, cwd=None) -> subprocess.CompletedProcess:
    # run one tpm2-tools command against this drone's TPM.
    env = {**os.environ, "TPM2TOOLS_TCTI": f"swtpm:host=localhost,port={tpm_port(drone_id)}"}
    return subprocess.run(args, env=env, cwd=cwd, check=True, capture_output=True, text=True)


def start_swtpm(drone_id: int, state_dir: Path) -> subprocess.Popen:
    port = tpm_port(drone_id)
    proc = subprocess.Popen(
        [
            "swtpm", "socket", "--tpm2",
            "--tpmstate", f"dir={state_dir}",
            "--server", f"type=tcp,port={port}",
            "--ctrl", f"type=tcp,port={port + 1}",
            "--flags", "not-need-init,startup-clear",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 5
    while True:
        try:
            socket.create_connection(("localhost", port), timeout=0.2).close()
            return proc
        except OSError:
            if proc.poll() is not None or time.monotonic() > deadline:
                proc.kill()
                raise RuntimeError(f"swtpm for drone {drone_id} did not start on port {port}")
            time.sleep(0.05)


def enroll(drone_id: int, ak_pem: Path) -> Path:
   # Create the drone's AK inside its TPM and export the public key.
    with tempfile.TemporaryDirectory() as d:
        _tpm(drone_id, "tpm2_createek", "-c", "ek.ctx", "-G", "ecc", "-u", "ek.pub", cwd=d)
        _tpm(drone_id, "tpm2_flushcontext", "-t")
        _tpm(drone_id, "tpm2_createak", "-C", "ek.ctx", "-c", "ak.ctx", "-G", "ecc",
             "-g", "sha256", "-s", "ecdsa", "-u", str(ak_pem), "-f", "pem", "-n", "ak.name", cwd=d)
        _tpm(drone_id, "tpm2_flushcontext", "-t")
        _tpm(drone_id, "tpm2_flushcontext", "-s")
        _tpm(drone_id, "tpm2_evictcontrol", "-C", "o", "-c", "ak.ctx", AK_HANDLE, cwd=d)
        _tpm(drone_id, "tpm2_flushcontext", "-t")
    return ak_pem


@contextmanager
def swarm_tpms(drone_ids, state_root):
    # Start and enroll one TPM per drone, yield, and stop them on exit.
    procs = []
    try:
        ak_keys = {}
        for drone_id in drone_ids:
            state_dir = Path(state_root) / f"drone_{drone_id}"
            state_dir.mkdir(parents=True)
            procs.append(start_swtpm(drone_id, state_dir))
            ak_keys[drone_id] = enroll(drone_id, state_dir / "ak.pem")
        yield ak_keys
    finally:
        for proc in procs:
            proc.terminate()
            proc.wait()


def extend_pcr(drone_id: int, pcr: int, digest_hex: str) -> None:
    _tpm(drone_id, "tpm2_pcrextend", f"{pcr}:sha256={digest_hex}")


def create_tpm_report(drone_id: int, nonce: str) -> dict:
    # Drone side: have this drone's TPM sign its PCRs together with the verifier's nonce
    if not isinstance(nonce, str) or not _NONCE.fullmatch(nonce):
        raise ValueError("nonce must be 1-64 bytes of lowercase hex")
    with tempfile.TemporaryDirectory() as d:
        _tpm(drone_id, "tpm2_quote", "-c", AK_HANDLE, "-l", PCR_SELECTION, "-q", nonce,
             "-m", "q.msg", "-s", "q.sig", "-o", "q.pcrs", "-g", "sha256", cwd=d)
        quote = {
            name: base64.b64encode((Path(d) / f"q.{name}").read_bytes()).decode("ascii")
            for name in QUOTE_FILES
        }
    return {"drone_id": drone_id, "nonce": nonce, "quote": quote}


def is_well_formed_tpm_report(report: object) -> bool:
    # Check the report's shape before using anything in it
    # Returns false if any check fails

    # The report must be a dict with exactly these three keys
    if not isinstance(report, dict):
        return False
    if set(report.keys()) != {"drone_id", "nonce", "quote"}:
        return False

    drone_id = report["drone_id"]
    if not isinstance(drone_id, int):
        return False
    if isinstance(drone_id, bool):
        return False

    # nonce must be a string of lowercase hex (1-64 bytes).
    nonce = report["nonce"]
    if not isinstance(nonce, str):
        return False
    if _NONCE.fullmatch(nonce) is None:
        return False

    # quote must be a dict with exactly the keys msg, sig and pcrs, and each value must be a string (the base64 of that file).
    quote = report["quote"]
    if not isinstance(quote, dict):
        return False
    if set(quote.keys()) != set(QUOTE_FILES):
        return False
    for value in quote.values():
        if not isinstance(value, str):
            return False

    return True


def check_quote(report: dict, ak_pem: Path) -> dict[int, str] | None:
    # Ground-station side: return the quoted PCR values, or None if the signature nonce or PCR digest doesn't check out
    try:
        files = {name: base64.b64decode(report["quote"][name], validate=True) for name in QUOTE_FILES}
    except (binascii.Error, ValueError):
        return None
    with tempfile.TemporaryDirectory() as d:
        for name, data in files.items():
            (Path(d) / f"q.{name}").write_bytes(data)
        result = subprocess.run(
            ["tpm2_checkquote", "-u", str(ak_pem), "-m", "q.msg", "-s", "q.sig",
             "-f", "q.pcrs", "-g", "sha256", "-q", report["nonce"]],
            cwd=d, capture_output=True, text=True,
        )
    if result.returncode != 0:
        return None
    return {int(pcr): value.lower() for pcr, value in _PCR_LINE.findall(result.stdout)}
