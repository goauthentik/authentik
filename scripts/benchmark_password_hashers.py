#!/usr/bin/env python3
"""Compare what a password hash costs authentik with what it costs an attacker.

For each hasher this measures:

- Server cost: CPU time per hash on this machine, single-threaded and under concurrent
  logins. CPU time, not wall time, because Argon2 lanes run on extra threads.
- Attacker cost: guesses per second with hashcat on this machine's GPUs, brute-forcing a
  hash that can't be cracked in the time given. Skipped when hashcat isn't installed.

The number to compare is the attacker's advantage: guesses per second on one GPU, times
the server's CPU seconds per hash. It says how many server CPU cores it takes to match
one attacker GPU. Lower is better. Because it divides out the server's cost, hashers
with different work factors can be compared fairly.

A laptop GPU is not a cracking rig: the absolute guess rates are low, but the ratio
between hashers is what this measures. Run it on the hardware you care about.

Usage:
    uv run scripts/benchmark_password_hashers.py
    uv run scripts/benchmark_password_hashers.py --argon2 46:1:1 --argon2 19:2:1
    uv run scripts/benchmark_password_hashers.py --min-improvement 5

The default hasher follows authentik's configuration, so a candidate configuration can
be measured as the default:
    AUTHENTIK_PASSWORD_HASHING__ARGON2__MEMORY_MIB=128 \\
        uv run scripts/benchmark_password_hashers.py --min-improvement 5
"""

import json
import os
import re
import shutil
import statistics
import subprocess  # nosec
import sys
from argparse import ArgumentParser, ArgumentTypeError
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import perf_counter, process_time
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from authentik.root.setup import setup  # noqa: E402

setup()

from django.contrib.auth.hashers import (  # noqa: E402
    Argon2PasswordHasher,
    BasePasswordHasher,
    PBKDF2PasswordHasher,
    get_hasher,
)

HASHCAT_MODES = {"pbkdf2_sha256": 10000, "argon2": 34000}
# 95^8 candidates: an attacker's search, which never finishes in the runtime given.
HASHCAT_MASK = "?a?a?a?a?a?a?a?a"


@dataclass
class Result:
    name: str
    parameters: dict[str, Any]
    memory_mib: float
    cpu_ms: float
    wall_ms: float
    concurrency: int
    concurrent_hashes_per_second: float
    concurrent_p95_ms: float
    gpu_guesses_per_second: float | None = None
    gpu_devices: list[str] = field(default_factory=list)

    @property
    def attacker_advantage(self) -> float | None:
        """Server CPU cores needed to keep up with one attacker GPU."""
        if self.gpu_guesses_per_second is None:
            return None
        return self.gpu_guesses_per_second * self.cpu_ms / 1000


def argon2_parameters(value: str) -> tuple[int, int, int]:
    """Parse `MEMORY_MIB:TIME_COST:PARALLELISM`"""
    try:
        memory, time, parallelism = (int(part) for part in value.split(":"))
    except ValueError:
        raise ArgumentTypeError("expected MEMORY_MIB:TIME_COST:PARALLELISM, e.g. 64:2:1") from None
    return memory, time, parallelism


def make_argon2(memory_mib: int, time_cost: int, parallelism: int) -> Argon2PasswordHasher:
    hasher = Argon2PasswordHasher()
    hasher.memory_cost = memory_mib * 1024
    hasher.time_cost = time_cost
    hasher.parallelism = parallelism
    return hasher


def describe(hasher: BasePasswordHasher) -> tuple[dict[str, Any], float]:
    """Parameters and memory per hash"""
    if isinstance(hasher, Argon2PasswordHasher):
        params = {
            "memory_cost_kib": hasher.memory_cost,
            "time_cost": hasher.time_cost,
            "parallelism": hasher.parallelism,
        }
        return params, hasher.memory_cost / 1024
    if isinstance(hasher, PBKDF2PasswordHasher):
        return {"iterations": hasher.iterations}, 0.0
    raise ValueError(f"Unsupported hasher: {hasher.algorithm}")


def measure_server(
    hasher: BasePasswordHasher, rounds: int, concurrency: int
) -> tuple[float, float, float, float]:
    """Median CPU and wall ms per hash, then hashes/s and p95 ms under concurrency"""
    hasher.encode(token_urlsafe(12), hasher.salt())  # warm up
    cpu, wall = [], []
    for _ in range(rounds):
        password, salt = token_urlsafe(12), hasher.salt()
        start_cpu, start_wall = process_time(), perf_counter()
        hasher.encode(password, salt)
        cpu.append(process_time() - start_cpu)
        wall.append(perf_counter() - start_wall)

    def timed(_: int) -> float:
        start = perf_counter()
        hasher.encode(token_urlsafe(12), hasher.salt())
        return perf_counter() - start

    total = rounds * concurrency
    start = perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        latencies = sorted(pool.map(timed, range(total)))
    elapsed = perf_counter() - start
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
    return (
        statistics.median(cpu) * 1000,
        statistics.median(wall) * 1000,
        total / elapsed,
        p95 * 1000,
    )


def hashcat_hash(hasher: BasePasswordHasher) -> str:
    """A hash of a password outside the mask, in hashcat's format"""
    encoded = hasher.encode(token_urlsafe(24), hasher.salt())
    if hasher.algorithm == "argon2":
        # Django prefixes the PHC string with its algorithm name.
        return encoded.removeprefix("argon2")
    return encoded


def measure_attacker(
    hashcat: str, hasher: BasePasswordHasher, runtime: int
) -> tuple[float, list[str]]:
    """Guesses per second across all of hashcat's devices"""
    with TemporaryDirectory() as tmp:
        target = Path(tmp) / "hash.txt"
        target.write_text(hashcat_hash(hasher) + "\n")
        proc = subprocess.run(  # nosec
            [
                hashcat,
                "--hash-type",
                str(HASHCAT_MODES[str(hasher.algorithm)]),
                "--attack-mode",
                "3",
                str(target),
                HASHCAT_MASK,
                "--workload-profile",
                "3",
                "--runtime",
                str(runtime),
                "--potfile-disable",
                "--restore-disable",
                "--logfile-disable",
                "--session",
                f"ak-bench-{os.getpid()}",
                "--status",
                "--status-json",
                "--status-timer",
                str(max(5, runtime // 4)),
            ],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    statuses = []
    for line in re.split(r"[\r\n]+", proc.stdout):
        start = line.find('{ "session"')
        if start != -1:
            try:
                statuses.append(json.loads(line[start:]))
            except json.JSONDecodeError:
                continue
    if not statuses:
        raise RuntimeError(
            f"hashcat reported no status (exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    # The first report can predate autotuning; use the best one after it.
    reports = statuses[1:] or statuses
    best = max(reports, key=lambda s: sum(d["speed"] for d in s["devices"]))
    return (
        float(sum(d["speed"] for d in best["devices"])),
        sorted({d["device_name"] for d in best["devices"]}),
    )


def fmt(value: float | None, unit: str = "", digits: int = 1) -> str:
    return "-" if value is None else f"{value:,.{digits}f}{unit}"


def print_table(results: list[Result], baseline: Result) -> None:
    rows = [
        (
            "hasher",
            "memory/hash",
            "CPU/hash",
            f"server @{baseline.concurrency} (hash/s, p95)",
            "GPU guesses/s",
            "attacker advantage",
            "vs PBKDF2",
        )
    ]
    for result in results:
        improvement = None
        if result.attacker_advantage and baseline.attacker_advantage:
            improvement = baseline.attacker_advantage / result.attacker_advantage
        rows.append(
            (
                result.name,
                fmt(result.memory_mib, " MiB", 0) if result.memory_mib else "~0",
                fmt(result.cpu_ms, " ms"),
                f"{result.concurrent_hashes_per_second:,.1f}, {result.concurrent_p95_ms:,.0f} ms",
                fmt(result.gpu_guesses_per_second, "", 0),
                fmt(result.attacker_advantage, " cores"),
                fmt(improvement, "x harder"),
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    for i, row in enumerate(rows):
        print("  ".join(cell.ljust(widths[j]) for j, cell in enumerate(row)).rstrip())
        if i == 0:
            print("  ".join("-" * width for width in widths))


def main() -> int:
    parser = ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--argon2",
        type=argon2_parameters,
        action="append",
        default=[],
        metavar="MIB:T:P",
        help="Also measure Argon2id with these parameters (repeatable)",
    )
    parser.add_argument("--rounds", type=int, default=20, help="Hashes per server measurement")
    parser.add_argument(
        "--concurrency",
        type=int,
        default=8,
        help="Concurrent logins to simulate (default: 2 web workers x 4 threads)",
    )
    parser.add_argument("--hashcat", default=shutil.which("hashcat"), help="Path to hashcat")
    parser.add_argument("--no-hashcat", action="store_true", help="Skip the attacker benchmark")
    parser.add_argument(
        "--hashcat-runtime", type=int, default=30, help="Seconds per hashcat run (default: 30)"
    )
    parser.add_argument(
        "--min-improvement",
        type=float,
        help="Exit 1 unless the default hasher's attacker advantage is this many times "
        "lower than PBKDF2's",
    )
    parser.add_argument("--json", action="store_true", help="Print results as JSON")
    args = parser.parse_args()

    default = get_hasher("default")
    hashers: list[tuple[str, BasePasswordHasher]] = [("pbkdf2_sha256", PBKDF2PasswordHasher())]
    if default.algorithm != "pbkdf2_sha256":
        hashers.append((f"{default.algorithm} (default)", default))
    else:
        hashers[0] = ("pbkdf2_sha256 (default)", default)
    for memory, time, parallelism in args.argon2:
        hashers.append(
            (f"argon2 m={memory}M t={time} p={parallelism}", make_argon2(memory, time, parallelism))
        )

    run_hashcat = not args.no_hashcat and args.hashcat is not None
    if not args.no_hashcat and args.hashcat is None:
        print("hashcat not found, skipping the attacker benchmark", file=sys.stderr)
    if args.min_improvement is not None and (not run_hashcat or default is hashers[0][1]):
        parser.error("--min-improvement needs hashcat and a default hasher other than PBKDF2")

    results = []
    for name, hasher in hashers:
        print(f"measuring {name}...", file=sys.stderr)
        params, memory_mib = describe(hasher)
        cpu_ms, wall_ms, rate, p95 = measure_server(hasher, args.rounds, args.concurrency)
        result = Result(name, params, memory_mib, cpu_ms, wall_ms, args.concurrency, rate, p95)
        if run_hashcat:
            result.gpu_guesses_per_second, result.gpu_devices = measure_attacker(
                args.hashcat, hasher, args.hashcat_runtime
            )
        results.append(result)

    baseline = results[0]
    if args.json:
        print(
            json.dumps(
                [asdict(r) | {"attacker_advantage": r.attacker_advantage} for r in results],
                indent=2,
            )
        )
    else:
        devices = sorted({d for r in results for d in r.gpu_devices})
        print(
            f"\nCPU cost on this machine; GPU guesses with hashcat on: {', '.join(devices) or '-'}"
        )
        print_table(results, baseline)

    if args.min_improvement is not None:
        default_result = results[1]
        assert default_result.attacker_advantage and baseline.attacker_advantage  # nosec
        improvement = baseline.attacker_advantage / default_result.attacker_advantage
        if improvement < args.min_improvement:
            print(
                f"{default_result.name} is only {improvement:.1f}x harder to attack than "
                f"PBKDF2, expected at least {args.min_improvement}x",
                file=sys.stderr,
            )
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
