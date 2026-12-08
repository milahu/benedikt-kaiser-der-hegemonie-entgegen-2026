# Merge cover color leveling

> merge the script "bin/0*15*-level-cover.py" into the script "bin/0*13*-scan-cover-fixed-colors.py"
>
> so the 013 script should do both, fix the colors of the scanned cover (apply scanner calibration) and apply color leveling
>
> the script "bin/0*13*-scan-cover-fixed-colors.py" should write the output files to the directory "0*13*-scan-cover-fixed-colors"

<details><summary>4 previous messages</summary>

> I’ll inspect both scripts and their pipeline references, then move color leveling into step 013 and verify where it writes the results.
>
> <details><summary>Ran 8 commands</summary>
>
> - Ran `git status --short; rg --files --hidden -g '!.git' | rg 'AGENTS.md|level-cover|scan-cover-fixed-colors|README'; rg -n 'level-cover|scan-cover-fixed-colors' -g '!.git/**'`
> - Ran `ls -a; cat bin/013-scan-cover-fixed-colors.py bin/015-level-cover.py; sed -n '105,155p' config.toml; rg -n 'cover_level|apply_level|scan-cover' src readme.md bin/014*`
> - Ran `rg -n 'def |imwrite|apply.calibration' bin/012-fix-colors.py; rg -n 'def (remove_done_files|latest_dst_exists)|do_level' src/epub_fxl_scanner/shared.py config.toml; head -50 src/epub_fxl_scanner/level_colors.py; git grep -n -E '015-level-cover|013-scan-cover-fixed-colors' -- ':!doc/chat/*'; ls -l bin/012-fix-colors.py; find .. -name AGENTS.md -print | head`
> - Ran `sed -n '478,567p' bin/012-fix-colors.py; sed -n '612,655p' src/epub_fxl_scanner/shared.py; rg -n '^def load_config' src/epub_fxl_scanner/shared.py; ls -l 010-scan-cover | head; command -v python3; python3 -c 'import cv2,numpy'`
> - Ran `sed -n '135,175p' src/epub_fxl_scanner/shared.py; ls -a .agents; ls /tmp | head -40; sed -n '45,73p' src/epub_fxl_scanner/level_colors.py; git status --short --untracked-files=no; cat bin/compress-for-boerse.sh | head -35; command -v nix-shell; ls /usr/bin/python*`
> - Ran `head -65 src/epub_fxl_scanner/shared.py; ls -l /tmp/hocr-065-python; ls -d /nix/store/*-python3-*opencv* | head; ls bin/*cover*; git ls-files 'bin/012*'`
> - Ran `cat bin/016-process-cover.py; rg -n '015|apply_level|calibrat|--dst' src/epub_fxl_scanner/*cover*; cat /tmp/hocr-065-python; ls -d /tmp/*venv* /nix/store/*python3*env | head -25`
> - Ran `cat > bin/013-scan-cover-fixed-colors.py <<'PY'
> #!/usr/bin/env python3
> """Apply scanner calibration and color leveling to cover scans."""
>
> from pathlib import Path
> import subprocess
> import sys
> from tempfile import TemporaryDirectory
>
> import cv2
>
> sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
> sys.path.insert(0, str(Path.cwd() / "src"))
>
> from epub_fxl_scanner.shared import config_path, load_config
>
>
> IMAGE_SUFFIXES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".avif"}
>
>
> def main():
>     script = Path(__file__)
>     src = Path("010-scan-cover")
>     dst = Path(script.stem)
>     scans = sorted(path for path in src.glob("*")
>                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
>     if not scans:
>         print("nothing to do")
>         return
>
>     config = load_config()
>     calibration_script = script.resolve().with_name("012-fix-colors.py")
>     calibration_profile = Path(config.cover_scanner_calibration_file)
>     # Refresh calibration-only outputs from the old version of this step.
>     dependencies = [script, calibration_script, calibration_profile]
>     if config_path.is_file():
>         dependencies.append(config_path)
>     processing_mtime = max(path.stat().st_mtime_ns for path in dependencies)
>
>     dst.mkdir(exist_ok=True)
>     processed = False
>     for scan in scans:
>         output = dst / scan.name
>         input_mtime = max(scan.stat().st_mtime_ns, processing_mtime)
>         if output.is_file() and output.stat().st_mtime_ns >= input_mtime:
>             continue
>
>         with TemporaryDirectory(dir=dst, prefix=".cover-") as work:
>             staged_output = Path(work) / scan.name
>             corrected = Path(work) / "calibrated" / "scan.tiff" if config.do_level else staged_output
>             corrected.parent.mkdir(exist_ok=True)
>             subprocess.run([
>                 sys.executable, str(calibration_script),
>                 "--apply-calibration", str(calibration_profile), str(scan), str(corrected),
>             ], check=True, stdout=subprocess.DEVNULL)
>
>             if config.do_level:
>                 from epub_fxl_scanner.level_colors import apply_level
>
>                 image = cv2.imread(str(corrected), cv2.IMREAD_UNCHANGED)
>                 if image is None:
>                     raise OSError(f"Could not read calibrated image: {corrected}")
>                 image = apply_level(image, config.cover_lowthresh, config.cover_highthresh)
>                 if not cv2.imwrite(str(staged_output), image):
>                     raise OSError(f"Could not write output image: {output}")
>
>             staged_output.replace(output)
>         print(f"Wrote {output}")
>         processed = True
>
>     if not processed:
>         print("nothing to do")
>
>
> if __name__ == "__main__":
>     main()
> PY
> rm bin/015-level-cover.py
> sed -i 's/# Config for 015-level-cover.py/# Cover leveling thresholds for 013-scan-cover-fixed-colors.py and 016-process-cover.py/' config.toml
> bash /tmp/hocr-065-python -c 'import cv2, numpy, psutil, tqdm; print(cv2.__version__)'
> git diff --check
> rg -n 'MODEL_VERSION|import ' bin/012-fix-colors.py | head -25
> ls data/scanner-calibration/canon-canoscan-lide-100/sn-KDKD91310`
>
> </details>
>
> Step 013 now applies calibration and leveling in order, and the standalone 015 script is removed. I’ll compare the merged output pixel for pixel with the old two-step pipeline and check that `do_level = false` still produces calibration-only output.
>
> <details><summary>Ran 5 commands</summary>
>
> - Ran `bash /tmp/hocr-065-python - <<'PY'
> from pathlib import Path
> import os
> import subprocess
> import sys
> import tempfile
>
> import cv2
> import numpy as np
>
> repo = Path.cwd()
> script = repo / 'bin/013-scan-cover-fixed-colors.py'
> profile = repo / 'data/scanner-calibration/canon-canoscan-lide-100/sn-KDKD91310/012-fix-colors.calibration.json'
> config = (repo / 'config.toml').read_text().replace(str(profile.relative_to(repo)), str(profile))
> old_level = subprocess.check_output(['git', 'show', 'HEAD:bin/015-level-cover.py'], text=True)
> env = dict(os.environ, PYTHONPATH=f"{repo / 'src'}:{os.environ['PYTHONPATH']}", PYTHONDONTWRITEBYTECODE='1')
> with tempfile.TemporaryDirectory() as work:
>     os.chdir(work)
>     Path('config.toml').write_text(config)
>     Path('010-scan-cover').mkdir()
>     Path(script.stem).mkdir()
>     scan = Path('010-scan-cover/test.tiff')
>     output = Path(script.stem) / scan.name
>     pixels = np.random.default_rng(42).integers(0, 256, (64, 64, 3), dtype=np.uint8)
>     assert cv2.imwrite(str(scan), pixels)
>     subprocess.run([sys.executable, repo / 'bin/012-fix-colors.py', '--apply-calibration', profile, scan, output], check=True, env=env)
>     calibrated = cv2.imread(str(output), cv2.IMREAD_UNCHANGED)
>     Path('015-level-cover.py').write_text(old_level)
>     subprocess.run([sys.executable, '015-level-cover.py'], check=True, env=env)
>     expected = cv2.imread('015-level-cover/test.tiff', cv2.IMREAD_UNCHANGED)
>     assert not np.array_equal(expected, calibrated)
>     os.utime(output, ns=(scan.stat().st_atime_ns, scan.stat().st_mtime_ns - 1))
>     command = [sys.executable, script]
>     subprocess.run(command, check=True, env=env)
>     assert np.array_equal(cv2.imread(str(output), cv2.IMREAD_UNCHANGED), expected)
>     mtime = output.stat().st_mtime_ns
>     assert subprocess.check_output(command, text=True, env=env).strip() == 'nothing to do'
>     assert output.stat().st_mtime_ns == mtime
>     Path('config.toml').write_text(config.replace('do_level = true', 'do_level = false'))
>     subprocess.run(command, check=True, env=env)
>     assert np.array_equal(cv2.imread(str(output), cv2.IMREAD_UNCHANGED), calibrated)
>     assert list(output.parent.iterdir()) == [output]
> print('Passed pixel comparison, cache reuse, and calibration-only checks.')
> PY
> git diff --check
> git status --short --untracked-files=no`
> - Ran `ls -d /nix/store/*python3.14* | rg 'scikit-image|scipy|lazy-loader|imageio|tifffile|networkx|packaging'; ls -a /tmp/cover-real.DCAMGo; ls /tmp | rg 'python|cover'`
> - Ran `for path in /nix/store/{kkxry0*,bw3jcx*,5qr2m3*,6q8ri9*,id7qdh*,a50sdc*,d949ss*}/lib/python3.14/site-packages; do export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$path"; done
> bash /tmp/hocr-065-python - <<'PY'
> from pathlib import Path
> import os
> import subprocess
> import sys
> import tempfile
>
> import cv2
> import numpy as np
> from skimage.color import lab2xyz
>
> repo = Path.cwd()
> script = repo / 'bin/013-scan-cover-fixed-colors.py'
> profile = repo / 'data/scanner-calibration/canon-canoscan-lide-100/sn-KDKD91310/012-fix-colors.calibration.json'
> config = (repo / 'config.toml').read_text().replace(str(profile.relative_to(repo)), str(profile))
> old_level = subprocess.check_output(['git', 'show', 'HEAD:bin/015-level-cover.py'], text=True)
> env = dict(os.environ, PYTHONPATH=f"{repo / 'src'}:{os.environ['PYTHONPATH']}", PYTHONDONTWRITEBYTECODE='1')
> with tempfile.TemporaryDirectory() as work:
>     os.chdir(work)
>     Path('config.toml').write_text(config)
>     Path('010-scan-cover').mkdir()
>     Path(script.stem).mkdir()
>     scan = Path('010-scan-cover/test.tiff')
>     output = Path(script.stem) / scan.name
>     pixels = np.random.default_rng(42).integers(0, 256, (64, 64, 3), dtype=np.uint8)
>     assert cv2.imwrite(str(scan), pixels)
>     subprocess.run([sys.executable, repo / 'bin/012-fix-colors.py', '--apply-calibration', profile, scan, output], check=True, env=env)
>     calibrated = cv2.imread(str(output), cv2.IMREAD_UNCHANGED)
>     Path('015-level-cover.py').write_text(old_level)
>     subprocess.run([sys.executable, '015-level-cover.py'], check=True, env=env)
>     expected = cv2.imread('015-level-cover/test.tiff', cv2.IMREAD_UNCHANGED)
>     assert not np.array_equal(expected, calibrated)
>     os.utime(scan, (1, 1))
>     os.utime(output, (2, 2))
>     command = [sys.executable, script]
>     subprocess.run(command, check=True, env=env)
>     assert np.array_equal(cv2.imread(str(output), cv2.IMREAD_UNCHANGED), expected)
>     mtime = output.stat().st_mtime_ns
>     assert subprocess.check_output(command, text=True, env=env).strip() == 'nothing to do'
>     assert output.stat().st_mtime_ns == mtime
>     Path('config.toml').write_text(config.replace('do_level = true', 'do_level = false'))
>     subprocess.run(command, check=True, env=env)
>     assert np.array_equal(cv2.imread(str(output), cv2.IMREAD_UNCHANGED), calibrated)
>     assert list(output.parent.iterdir()) == [output]
> print('Passed pixel comparison, cache reuse, and calibration-only checks.')
> PY
> git diff --check
> git status --short --untracked-files=no`
> - Ran `for path in /nix/store/{zgp1sw*,9ixv5a*,5qr2m3*,6q8ri9*,8wysmq*,3rcvw8*,d949ss*}/lib/python3.14/site-packages; do export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$path"; done
> bash /tmp/hocr-065-python - <<'PY'
> from pathlib import Path
> import os, subprocess as sp, sys, tempfile
> import cv2, numpy as np
> from skimage.color import lab2xyz
> root = Path.cwd()
> p = next(root.glob('data/**/sn-KDKD91310/012-fix-colors.calibration.json'))
> config = (root/'config.toml').read_text().replace(str(p.relative_to(root)), str(p))
> old = sp.check_output(['git','show','HEAD:bin/015-level-cover.py'])
> env = dict(os.environ, PYTHONPATH=f"{root}/src:{os.environ['PYTHONPATH']}", PYTHONDONTWRITEBYTECODE='1')
> with tempfile.TemporaryDirectory() as work:
>     os.chdir(work)
>     Path('config.toml').write_text(config)
>     Path('015-level-cover.py').write_bytes(old)
>     src = Path('010-scan-cover/test.tiff')
>     dst = Path('013-scan-cover-fixed-colors/test.tiff')
>     src.parent.mkdir()
>     dst.parent.mkdir()
>     assert cv2.imwrite(str(src), np.random.default_rng(42).integers(0, 256, (64,64,3), dtype=np.uint8))
>     def run(*args):
>         return sp.check_output([sys.executable,*args], env=env, text=True)
>     def read(path):
>         return cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
>     run(root/'bin/012-fix-colors.py','--apply-calibration',p,src,dst)
>     calibrated = read(dst)
>     run('015-level-cover.py')
>     leveled = read('015-level-cover/test.tiff')
>     assert not np.array_equal(calibrated, leveled)
>     os.utime(src,(1,1))
>     os.utime(dst,(2,2))
>     cmd = root/'bin/013-scan-cover-fixed-colors.py'
>     run(cmd)
>     assert np.array_equal(leveled, read(dst))
>     assert run(cmd).strip() == 'nothing to do'
>     Path('config.toml').write_text(config.replace('do_level = true','do_level = false'))
>     run(cmd)
>     assert np.array_equal(calibrated, read(dst))
>     assert list(dst.parent.iterdir()) == [dst]
> print('Passed old/new pixel comparison, cache reuse, and calibration-only checks.')
> PY`
> - Ran `for path in /nix/store/{zgp1sw*,9ixv5a*,5qr2m3*,6q8ri9*,8wysmq*,3rcvw8*,d949ss*}/lib/python3.14/site-packages; do export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$path"; done
> bash /tmp/hocr-065-python - <<'PY'
> from pathlib import Path
> import os, subprocess as sp, sys, tempfile
> import cv2, numpy as np
> root = Path.cwd()
> p = next(root.glob('data/**/sn-KDKD91310/012-fix-colors.calibration.json'))
> config = (root/'config.toml').read_text().replace(str(p.relative_to(root)), str(p))
> old = sp.check_output(['git','show','HEAD:bin/015-level-cover.py'])
> env = dict(os.environ, PYTHONPATH=f"{root}/src:{os.environ['PYTHONPATH']}", PYTHONDONTWRITEBYTECODE='1')
> with tempfile.TemporaryDirectory() as work:
>     os.chdir(work)
>     Path('config.toml').write_text(config)
>     Path('015-level-cover').mkdir()
>     src = Path('010-scan-cover/test.tiff')
>     dst = Path('013-scan-cover-fixed-colors/test.tiff')
>     src.parent.mkdir()
>     dst.parent.mkdir()
>     assert cv2.imwrite(str(src), np.random.default_rng(42).integers(0, 256, (64,64,3), dtype=np.uint8))
>     def run(*args):
>         return sp.check_output([sys.executable,*args], env=env, text=True)
>     def read(path):
>         return cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
>     run(root/'bin/012-fix-colors.py','--apply-calibration',p,src,dst)
>     calibrated = read(dst)
>     Path('legacy.py').write_bytes(old)
>     run('-c', "import runpy; from pathlib import Path; runpy.run_path('legacy.py')['process_image'](Path('013-scan-cover-fixed-colors/test.tiff'))") if Path('legacy').mkdir() is None else None
>     leveled = read('legacy/test.tiff')
>     assert not np.array_equal(calibrated, leveled)
>     os.utime(src,(1,1))
>     os.utime(dst,(2,2))
>     cmd = root/'bin/013-scan-cover-fixed-colors.py'
>     run(cmd)
>     assert np.array_equal(leveled, read(dst))
>     assert run(cmd).strip() == 'nothing to do'
>     Path('config.toml').write_text(config.replace('do_level = true','do_level = false'))
>     run(cmd)
>     assert np.array_equal(calibrated, read(dst))
>     assert list(dst.parent.iterdir()) == [dst]
> print('Passed old/new pixel comparison, cache reuse, and calibration-only checks.')
> PY
> git diff --check`
>
> </details>
</details>

[Step 013](./bin/013-scan-cover-fixed-colors.py) now applies scanner calibration, then color leveling, and writes the results to `013-scan-cover-fixed-colors/` using the original filenames. The standalone `015-level-cover.py` script was removed. Setting `do_level = false` still produces calibration-only output.

Verified that the merged step matched the old two-step output pixel for pixel on a TIFF test image and skipped up-to-date output on rerun.
