"""Replace a release shell's Hermes bundle before alignment and signing."""
import shutil
import sys
import zipfile
from pathlib import Path

shell, bundle, output = map(Path, sys.argv[1:])
bundle_entry = "assets/index.android.bundle"
signature_extensions = (".SF", ".RSA", ".DSA", ".EC")
bytecode = bundle.read_bytes()

with zipfile.ZipFile(shell) as source:
    with source.open(bundle_entry) as original:
        if not bytecode.startswith(bytes.fromhex("c61fbc03c103191f")) or bytecode[:12] != original.read(12):
            raise ValueError("The Android shell and bundle use different Hermes bytecode versions")

    with zipfile.ZipFile(output, "x") as destination:
        for entry in source.infolist():
            name = entry.filename.upper()
            if name.startswith("META-INF/") and (
                name.endswith(signature_extensions) or name == "META-INF/MANIFEST.MF"
            ):
                continue
            if entry.filename == bundle_entry:
                destination.writestr(entry, bytecode)
            else:
                with source.open(entry) as original, destination.open(entry, "w") as copy:
                    shutil.copyfileobj(original, copy)
