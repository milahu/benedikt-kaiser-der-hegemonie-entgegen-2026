# Handle noop in cover processing

> in the script "bin/016-process-cover.py", also handle the "noop" case, where all output files exist, and all output files are newer than all input files.
> only if one or more input files are newer than the existing output files, then process all input files again

<details><summary>2 previous messages</summary>

> I’ll check how the script maps inputs to outputs, then add a timestamp check so it can skip a run when every output is current.
>
> <details><summary>Edited a file, ran 4 commands</summary>
>
> - Ran `git status --short; rg --files --hidden -g AGENTS.md -g '*process-cover*' -g '*test*'; cat bin/016-process-cover.py`
> - Ran `rg -n 'nothing to do|st_mtime_ns|016-process-cover' bin src | head -45; ls -a | head -35; python3 -c 'import cv2, numpy'`
> - Ran `cat bin/013-scan-cover-fixed-colors.py; ls /usr/bin/python*; ls -a .agents`
> - Wrote `./bin/016-process-cover.py` (+8 -0)
> - Ran `python3 - <<'PY'
> import os
> from pathlib import Path
> import runpy
> import sys
> import tempfile
> from types import SimpleNamespace
> from unittest.mock import patch
>
> script = Path('bin/016-process-cover.py').resolve()
> shared = SimpleNamespace(
>     load_config=lambda: SimpleNamespace(num_pages=10, front_cover_page=1, back_cover_page=10),
>     filename_of_page=lambda page, config: f'{page}.png',
> )
> with patch.dict(sys.modules, {'cv2': SimpleNamespace(error=RuntimeError),
>                               'numpy': SimpleNamespace(ndarray=object),
>                               'epub_fxl_scanner.shared': shared}):
>     main = runpy.run_path(str(script))['main']
>
> with tempfile.TemporaryDirectory() as work:
>     os.chdir(work)
>     for name in ('src', 'batch', 'tiffs', 'merged'):
>         Path(name).mkdir()
>     def stamp(path, time):
>         path.touch()
>         os.utime(path, ns=(time, time))
>
>     scans = [Path('src/1.tiff'), Path('batch/2.tiff')]
>     outputs = [Path(f'tiffs/{name}.tiff') for name in ('front', 'back', 'spine', 'backspine')]
>     outputs += [Path('merged/1.png'), Path('merged/10.png')]
>     for path in scans:
>         stamp(path, 100)
>     for path in outputs:
>         stamp(path, 200)
>
>     seen, writes = [], []
>     main.__globals__.update(inspect_scan=seen.append, group_scans=lambda scans: scans,
>                             select_covers=lambda groups, explicit: groups,
>                             write_outputs=lambda *args: writes.append(args))
>     sys.argv = [str(script), 'src', '--batch', 'batch', '--dst', 'tiffs', '--merge-dst', 'merged']
>     main()
>     assert not seen and not writes
>     stamp(scans[1], 200)
>     main()
>     assert not seen and not writes
>     stamp(scans[1], 201)
>     main()
>     assert seen == scans and len(writes) == 1
>     stamp(scans[1], 100)
>     for output in outputs:
>         seen.clear()
>         writes.clear()
>         output.unlink()
>         main()
>         assert seen == scans and len(writes) == 1, output
>         stamp(output, 200)
>     print('Timestamp checks passed')
> PY
> git diff --check`
>
> </details>
</details>

[bin/016-process-cover.py](./bin/016-process-cover.py) now prints `nothing to do` and skips image processing when all six outputs exist and are at least as new as the newest scan. If any output is missing or any scan is newer than an output, the script reprocesses all scans, including those from `--batch`.

Verified the timestamp behavior with temporary files and mocked image processing. `git diff --check` passed.
