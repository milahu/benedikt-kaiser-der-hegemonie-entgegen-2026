# Add CLI directory options

> in the script "bin/013-scan-cover-fixed-colors.py", add processing of CLI arguments, using the "argparse" python module. the script should have the CLI options "--src DIR" and "--dst DIR", so the user can override the hard-coded paths of the input and output directories

<details><summary>2 previous messages</summary>

> I’ll check how the script uses its directory paths, then add `--src` and `--dst` with the current paths as defaults.
>
> <details><summary>Edited a file, ran 5 commands</summary>
>
> - Ran `git status --short; rg --files --hidden -g AGENTS.md -g '! .git' -g '*scan-cover-fixed-colors*'; sed -n '1,240p' bin/013-scan-cover-fixed-colors.py`
> - Ran `for f in /AGENTS.md /media/AGENTS.md /media/ZYDFB0M9_24TB/AGENTS.md /media/ZYDFB0M9_24TB/root/AGENTS.md /media/ZYDFB0M9_24TB/root/home/AGENTS.md /media/ZYDFB0M9_24TB/root/home/user/AGENTS.md /media/ZYDFB0M9_24TB/root/home/user/src/AGENTS.md /media/ZYDFB0M9_24TB/root/home/user/src/milahu/AGENTS.md AGENTS.md bin/AGENTS.md; do if test -f "$f"; then cat "$f"; fi; done; rg -n -m 2 '"--src"|"--dst"' bin | head -25`
> - Wrote `./bin/013-scan-cover-fixed-colors.py` (+11 -2)
> - Ran `git diff --check; rg -n -A 25 '^def remove_done_files' src/epub_fxl_scanner/shared.py`
> - Ran `PYTHONDONTWRITEBYTECODE=1 python3 bin/013-scan-cover-fixed-colors.py --help`
> - Ran `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
> import contextlib
> import io
> from pathlib import Path
> import runpy
> import sys
> import tempfile
> from types import ModuleType, SimpleNamespace
>
> script = Path("bin/013-scan-cover-fixed-colors.py").resolve()
> sys.modules["cv2"] = ModuleType("cv2")
> sys.modules["tqdm"] = SimpleNamespace(tqdm=None)
> with tempfile.TemporaryDirectory() as work:
>     src = Path(work) / "custom source"
>     dst = Path(work) / "custom destination"
>     src.mkdir()
>     scan = src / "cover.tiff"
>     scan.touch()
>     def remove_done_files(scans, output):
>         assert scans == [scan]
>         assert output == dst
>         return []
>     sys.modules["epub_fxl_scanner.shared"] = SimpleNamespace(
>         config_path=None, load_config=None, remove_done_files=remove_done_files,
>     )
>     sys.argv = [str(script), "--help"]
>     with contextlib.redirect_stdout(io.StringIO()) as output:
>         try:
>             runpy.run_path(str(script), run_name="__main__")
>         except SystemExit as exc:
>             assert exc.code == 0
>     for value in ("--src DIR", "--dst DIR", "010-scan-cover", script.stem):
>         assert value in output.getvalue(), output.getvalue()
>     sys.argv = [str(script), "--src", str(src), "--dst", str(dst)]
>     runpy.run_path(str(script), run_name="__main__")
> print("CLI help and directory overrides passed")
> PY
> git diff --check`
>
> </details>
</details>

Added `--src DIR` and `--dst DIR` to [bin/013-scan-cover-fixed-colors.py](./bin/013-scan-cover-fixed-colors.py). Each option can be supplied independently. The defaults are `010-scan-cover` and `013-scan-cover-fixed-colors`, respectively.

```bash
python3 bin/013-scan-cover-fixed-colors.py --src ./scans --dst ./processed
```

Verified `--help` and both directory overrides with stubbed dependencies. Full processing was untested because OpenCV is unavailable in this environment.
