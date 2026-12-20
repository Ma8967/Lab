"""Build a self-contained deployment bundle for the 2048 hybrid player.

Hybrid is *not* a single set of neural weights: it is the fine-tuned model plus
an expectimax search fallback.  This builder copies the merged model, the
inference code and launchers into one folder, writes a manifest/checksum, and
optionally creates a zip archive.

Example:
    python scripts/tools/build_hybrid_package.py --zip
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def copy_tree(src: Path, dst: Path) -> None:
    if not src.exists():
        raise SystemExit(f"missing source: {src}")
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".cache"),
    )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", default=f"2048-hybrid-d2-{date.today().isoformat()}")
    p.add_argument("--out-root", default="dist")
    p.add_argument("--model", default="models/deployed/Qwen3.5-0.8B-2048-Best")
    p.add_argument("--threshold", type=float, default=0.55)
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--sample-cells", type=int, default=4)
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--zip", action="store_true")
    p.add_argument("--force", action="store_true", help="replace an existing package directory")
    args = p.parse_args()

    model_src = (ROOT / args.model).resolve()
    if not model_src.exists():
        raise SystemExit(f"model not found: {model_src}")

    package = (ROOT / args.out_root / args.name).resolve()
    if package.exists():
        if not args.force:
            raise SystemExit(f"package exists: {package} (use --force to replace)")
        shutil.rmtree(package)
    package.mkdir(parents=True)

    model_dst = package / "model" / model_src.name
    copy_tree(model_src, model_dst)
    copy_tree(ROOT / "src" / "game2048", package / "src" / "game2048")
    (package / "scripts" / "gui").mkdir(parents=True, exist_ok=True)
    (package / "scripts" / "eval").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "scripts" / "gui" / "model_server.py", package / "scripts" / "gui" / "model_server.py")
    shutil.copy2(ROOT / "scripts" / "eval" / "play.py", package / "scripts" / "eval" / "play.py")
    if (ROOT / "prompts").exists():
        copy_tree(ROOT / "prompts", package / "prompts")
    if (ROOT / "requirements.txt").exists():
        shutil.copy2(ROOT / "requirements.txt", package / "requirements.txt")

    config = {
        "mode": "hybrid",
        "model": f"model/{model_src.name}",
        "threshold": args.threshold,
        "search": {"type": "expectimax", "depth": args.depth, "sample_cells": args.sample_cells},
        "server": {"host": "127.0.0.1", "port": args.port},
        "metrics_10g": {
            "score_mean": 12699.2,
            "max_tile_mean": 947.0,
            "reach_1024": 0.7,
            "reach_2048": 0.1,
            "seeds": "10000-10009",
        },
    }
    write(package / "config.json", json.dumps(config, indent=2, ensure_ascii=False))

    run_server = f"""$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\\Scripts\\python.exe"
if (-not (Test-Path $python)) {{
    $projectPython = Join-Path $root "..\\..\\.venv\\Scripts\\python.exe"
    if (Test-Path $projectPython) {{ $python = (Resolve-Path $projectPython).Path }}
}}
if ($env:PYTHON) {{ $python = $env:PYTHON }}
if (-not (Test-Path $python)) {{ $python = (Get-Command python -ErrorAction Stop).Source }}
$env:PYTHONPATH = "$root\\src"
$env:HF_HOME = "$root\\.hf"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
$env:no_proxy = $env:NO_PROXY
$env:TOKENIZERS_PARALLELISM = "false"
& $python "$root\\scripts\\gui\\model_server.py" --backend hybrid `
  --model "$root\\model\\{model_src.name}" --host 127.0.0.1 --port {args.port} `
  --depth {args.depth} --sample-cells {args.sample_cells} --hybrid-threshold {args.threshold} @args
"""
    write(package / "run_server.ps1", run_server)
    write(
        package / "run_server.bat",
        '@echo off\r\ncd /d "%~dp0"\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_server.ps1" %*\r\n',
    )

    run_play = f"""$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\\Scripts\\python.exe"
if (-not (Test-Path $python)) {{
    $projectPython = Join-Path $root "..\\..\\.venv\\Scripts\\python.exe"
    if (Test-Path $projectPython) {{ $python = (Resolve-Path $projectPython).Path }}
}}
if ($env:PYTHON) {{ $python = $env:PYTHON }}
if (-not (Test-Path $python)) {{ $python = (Get-Command python -ErrorAction Stop).Source }}
$env:PYTHONPATH = "$root\\src"
$env:HF_HOME = "$root\\.hf"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
$env:no_proxy = $env:NO_PROXY
$env:TOKENIZERS_PARALLELISM = "false"
& $python "$root\\scripts\\eval\\play.py" --model "$root\\model\\{model_src.name}" `
  --hybrid --depth {args.depth} --sample-cells {args.sample_cells} `
  --hybrid-threshold {args.threshold} --delay 0.2 @args
"""
    write(package / "run_play.ps1", run_play)
    write(
        package / "run_play.bat",
        '@echo off\r\ncd /d "%~dp0"\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_play.ps1" %*\r\n',
    )

    readme = f"""# 2048 Hybrid (model + expectimax d2)

This package is a **hybrid player**, not a single merged neural network:

- **model**: `model/{model_src.name}` — merged `grpo_more/best`
- **search**: expectimax depth {args.depth}, sample-cells {args.sample_cells}
- **gate**: if the model's top action probability >= {args.threshold}, use the model;
  otherwise call the search fallback.

## Start the HTTP service

Double-click `run_server.bat`, or:

```powershell
.\\run_server.ps1
```

The service listens on `http://127.0.0.1:{args.port}`.

```http
POST /move
{{"board":[0,0,0,2,0,2,0,0,0,0,0,0,0,0,0,0],"score":0,"steps":0}}
```

Response includes `action`, `source` (`model` or `search`), `confidence`,
`model_action`, `search_action`, `probs`, `latency_ms`.

## Play in the terminal

```powershell
.\\run_play.ps1
```

## Expected strength (10 games, seeds 10000-10009)

| score | max tile | reach 1024 | reach 2048 |
|---:|---:|---:|---:|
| 12699.2 | 947 | 70% | 10% |

## Python environment

The package does **not** include `.venv`. `run_server.ps1` / `run_play.ps1` use,
in order: the package's `.venv`, the project venv at `..\\..\\.venv`, `$env:PYTHON`,
then `python` on PATH. The environment needs the versions in `requirements.txt`
(PyTorch CUDA first, then Unsloth/TRL; see the root project README).

## Note

Expectimax is an algorithm, not weights. You cannot merge it into the model
parameters. If you need a *single network* that approximates hybrid, that is a
new distillation training run (use hybrid to label states, then SFT), not a
file merge.
"""
    write(package / "README.md", readme)

    model_file = model_dst / "model.safetensors"
    model_size = model_file.stat().st_size if model_file.exists() else 0
    manifest = {
        "name": args.name,
        "created": date.today().isoformat(),
        "mode": "hybrid",
        "model": f"model/{model_src.name}",
        "model_source": str(model_src.relative_to(ROOT)).replace("\\", "/"),
        "model_sha256": sha256_file(model_file) if model_file.exists() else None,
        "model_bytes": model_size,
        "threshold": args.threshold,
        "depth": args.depth,
        "sample_cells": args.sample_cells,
        "server": {"host": "127.0.0.1", "port": args.port},
        "metrics_10g": config["metrics_10g"],
        "note": "hybrid = model + expectimax search; search is code, not merged weights",
    }
    write(package / "MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))

    print(f"package={package}")
    print(f"model_bytes={model_size}")
    print(f"sha256={manifest['model_sha256']}")

    if args.zip:
        archive = shutil.make_archive(
            str(package),
            "zip",
            root_dir=str(package.parent),
            base_dir=package.name,
        )
        print(f"zip={archive}")
        print(f"zip_bytes={Path(archive).stat().st_size}")


if __name__ == "__main__":
    main()
