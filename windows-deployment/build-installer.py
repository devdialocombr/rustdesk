#!/usr/bin/env python3
"""Package the compiled Diálo Suporte Windows release."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, type=Path)
    parser.add_argument("--icon", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--test", action="store_true", help="Run installation tests in a disposable Windows VM")
    args = parser.parse_args()
    client = args.client.resolve()
    for name in ("rustdesk.exe", "librustdesk.dll", "flutter_windows.dll", "data/app.so", "WindowInjection.dll"):
        if not (client / name).is_file():
            parser.error(f"Arquivo ausente no build Windows: {name}")
    if args.test and os.name != "nt":
        parser.error("O teste de instalação deve rodar em uma VM Windows descartável.")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="dialo-installer-") as work:
        staging = Path(work)
        with zipfile.ZipFile(staging / "client.zip", "w", zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(client.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(client).as_posix())
        shutil.copyfile(HERE / "setup_windows.go", staging / "setup_windows.go")
        subprocess.run(
            ["rsrc", "-arch", "amd64", "-manifest", str(HERE / "setup.manifest"),
             "-ico", str(args.icon.resolve()), "-o", "resources_windows_amd64.syso"],
            cwd=staging,
            check=True,
        )
        env = {**os.environ, "GOOS": "windows", "GOARCH": "amd64",
               "GO111MODULE": "off", "CGO_ENABLED": "0"}
        subprocess.run(
            ["go", "build", "-trimpath", "-ldflags=-s -w -H=windowsgui", "-o", str(output), "."],
            cwd=staging,
            env=env,
            check=True,
        )
        if args.test:
            shutil.copyfile(HERE / "setup_windows_test.go", staging / "setup_windows_test.go")
            subprocess.run(["go", "test", "-v", "-timeout", "8m", "."], cwd=staging, env=env, check=True)


if __name__ == "__main__":
    main()
