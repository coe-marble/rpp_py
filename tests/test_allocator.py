import os
import sys
from unittest.mock import patch

import pytest

from rpp_py import allocator


def test_allocator_exec_preserves_arguments_and_parent_environment(monkeypatch):
    monkeypatch.setattr(allocator.platform, "libc_ver", lambda: ("glibc", ""))
    monkeypatch.setattr(sys, "argv", ["allocator", "python3", "-u", "with spaces.py"])
    monkeypatch.setenv("MALLOC_MMAP_THRESHOLD_", "123")
    monkeypatch.delenv("GLIBC_TUNABLES", raising=False)
    with patch.object(os, "execvpe") as execute:
        allocator.main()
    command, argv, env = execute.call_args.args
    assert command == "python3"
    assert argv == sys.argv[1:]
    assert env["MALLOC_MMAP_THRESHOLD_"] == str(32 * 1024 * 1024)
    assert env["MALLOC_TRIM_THRESHOLD_"] == str(64 * 1024 * 1024)
    assert os.environ["MALLOC_MMAP_THRESHOLD_"] == "123"


def test_reject_unsupported_or_conflicting_settings(monkeypatch):
    monkeypatch.setattr(allocator.platform, "libc_ver", lambda: ("musl", ""))
    with pytest.raises(RuntimeError, match="glibc"):
        allocator.large_payload_environment()
    monkeypatch.setattr(allocator.platform, "libc_ver", lambda: ("glibc", ""))
    monkeypatch.setenv("GLIBC_TUNABLES", "glibc.malloc.trim_threshold=0")
    with pytest.raises(RuntimeError, match="Conflicting"):
        allocator.large_payload_environment()
