"""Opt-in glibc profile for processes that repeatedly exchange large blobs."""

import argparse
import os
import platform

# Experimental settings for the 1 and 10 MiB loopback workloads. These
# thresholds affect the whole process and may increase retained memory.
MMAP_THRESHOLD_BYTES = 32 * 1024 * 1024
TRIM_THRESHOLD_BYTES = 64 * 1024 * 1024


def large_payload_environment():
    """Return a child environment without changing the running allocator."""
    if platform.libc_ver()[0] != "glibc":
        raise RuntimeError("The large-payload allocator profile requires glibc")
    if any(entry.startswith(("glibc.malloc.mmap_threshold=", "glibc.malloc.trim_threshold="))
           for entry in os.environ.get("GLIBC_TUNABLES", "").split(":")):
        raise RuntimeError("Conflicting allocator thresholds in GLIBC_TUNABLES")
    return dict(os.environ, MALLOC_MMAP_THRESHOLD_=str(MMAP_THRESHOLD_BYTES),
                MALLOC_TRIM_THRESHOLD_=str(TRIM_THRESHOLD_BYTES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    command = parser.parse_args().command
    if not command:
        parser.error("Provide the executable and its arguments")
    os.execvpe(command[0], command, large_payload_environment())


if __name__ == "__main__":
    main()
