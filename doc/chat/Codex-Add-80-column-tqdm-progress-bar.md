# Add 80-column tqdm progress bar

> in the script "bin/013-scan-cover-fixed-colors.py", add a progress bar, based on the "tqdm" library, with a fixed width of 80 columns

<details><summary>2 previous messages</summary>

> I’ll check the scan loop and add an 80-column `tqdm` progress bar.
>
> <details><summary>Edited a file, explored 2 searches, a list, ran 2 commands</summary>
>
> <details><summary>Explored 2 searches, a list</summary>
>
> - Listed files
> - Searched for `tqdm|for |print\(` in `013-scan-cover-fixed-colors.py`
> - Searched for `tqdm` in `bin`
>
> </details>
>
> - Ran `cat bin/013-scan-cover-fixed-colors.py; git status --short; ls -a; rg -n 'tqdm' -g '*.nix'`
>
> - Wrote `./bin/013-scan-cover-fixed-colors.py` (+3 -2)
>
> - Ran `git diff --check && python3 -c 'import ast; from pathlib import Path; ast.parse(Path("bin/013-scan-cover-fixed-colors.py").read_text())'`
>
> </details>
</details>

Added a fixed 80-column `tqdm` progress bar to [bin/013-scan-cover-fixed-colors.py](./bin/013-scan-cover-fixed-colors.py:42). The bar counts all scans checked, including up-to-date scans, and keeps `Wrote` messages readable.

Python syntax and `git diff --check` passed.
