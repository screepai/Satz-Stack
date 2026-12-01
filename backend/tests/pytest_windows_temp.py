"""Opt-in workaround for Windows sandbox temp ACLs, including the xdist controller."""
import os
from pathlib import Path

import pytest

def pytest_configure(config):
    # Python 3.13+ Windows mode 0700 can exclude the sandbox identity. Opt in
    # only on affected hosts; inherit the existing Temp directory ACL instead.
    if os.name == "nt" and os.environ.get("SATZ_PYTEST_INHERIT_TEMP_PERMISSIONS") == "1":
        import tempfile
        original = os.mkdir
        root = Path(tempfile.gettempdir()).resolve()
        patch = pytest.MonkeyPatch()

        def mkdir(path, mode=0o777, **kwargs):
            if mode == 0o700 and Path(path).resolve().is_relative_to(root):
                mode = 0o777
            return original(path, mode, **kwargs)

        patch.setattr(os, "mkdir", mkdir)
        config.add_cleanup(patch.undo)
