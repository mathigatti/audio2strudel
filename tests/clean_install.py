"""Install in a fresh environment and exercise the CLI outside the source tree."""

import os
import subprocess
import tempfile
import venv
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        venv.create(work / "env", with_pip=True)
        bindir = work / "env" / ("Scripts" if os.name == "nt" else "bin")
        python = bindir / ("python.exe" if os.name == "nt" else "python")
        cli = bindir / ("audio2strudel.exe" if os.name == "nt" else "audio2strudel")

        def run(*args, cwd=work):
            subprocess.run(args, cwd=cwd, env=env, check=True)

        run(python, "-m", "pip", "install", str(root))
        run(python, "-m", "unittest", "discover", "-s", "tests", cwd=root)
        run(
            cli,
            root / "examples/pulse.mp3",
            "out",
            "--mode",
            "all",
            "--compare",
            "--bpm",
            "100",
            "--budget",
            "4",
            "8",
            "4",
        )
        for name in (
            "compare.html",
            "samples/ready.js",
            "synth/ready.js",
            "samples/preview.wav",
            "synth/preview.wav",
            "musical/ready.js",
            "musical/score.json",
            "musical/preview.wav",
        ):
            if not (work / "out" / name).stat().st_size:
                raise RuntimeError(f"Empty output file {name}")


if __name__ == "__main__":
    main()
