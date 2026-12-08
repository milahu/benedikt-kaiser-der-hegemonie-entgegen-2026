# Add cover scan processing script

> add a python script to process book-cover scans created by bin/010-scan-cover.py
>
> currently i am processing the book cover scans with
>
> 1. bin/013-scan-cover-fixed-colors.py (to apply color calibration for my scanner)
> 2. bin/015-level-cover.py (to apply color leveling, to restore the black and white points)
> 3. i use the program "gimp" to manually rotate and crop the book covers, and then i save
>    1. the front cover to "015-level-cover/front.tiff" and f"055-merge-scans/{shared.filename_of_page(config.front_cover_page, config)}"
>    2. the back cover to "015-level-cover/back.tiff"
>    3. the spine cover to "015-level-cover/spine.tiff"
>    4. and a montage/stitching of the back and spine covers (with the spine on the right side of the back cover) to "015-level-cover/backspine.tiff" and f"055-merge-scans/{shared.filename_of_page(config.back_cover_page, config)}"
>
> ... the new script should implement all these steps
>
> the new script should work similar to the existing script bin/055-merge-scans.py
>
> differences to the existing 055 script:
>
> - in the 055 script, we can identify multiple scans of the same page by the page number. here, the input files have no page numbers, here the input filenames only contain a timestamp. but ideally, i want to scan each cover page at least 2 times to compensate for scanner defects (scratches or dirt on the scanner glass). i want multiple scans of each cover page, so later i can copy "good pixels" from one scan to heal "bad pixels" in another scan, but i guess that is too complex to implement in python for now, since book covers can have highly complex graphics which are hard to "auto-heal", harder than "auto-healing" images of black text on white ground. but what the python script can try is to group similar images (for example, all scans of the front cover look similar) and then pick one of each group (front, back, spine) to produce the output images front.tiff (equals f"055-merge-scans/{shared.filename_of_page(config.front_cover_page, config)}"), back.tiff, spine.tiff, backspine.tiff (equals f"055-merge-scans/{shared.filename_of_page(config.back_cover_page, config)}")
> - in the 055 script, we have a midgray scanner background. here, we assume a scanner background of either black or white (depending on the colors of the book cover to maximize contrast to allow edge-detection)
>   - the black color comes from a black Polyester fleece fabric, so it is very close to perfect black
>   - the white color comes from a clean white cotton fabric, so it is very close to perfect white
> - in the 055 script, we get the main page rotation from config.scan_top_edge. here, we assume that the "scan_top_edge" is always "top", meaning: the book covers are always scanned in "reading order", so we have to apply a rotation of only a few degrees (approximately between -5° and +5°)

<details><summary>4 previous messages</summary>

> I’ll inspect how the existing scripts calibrate, level, and name scans, then use those conventions for the cover-processing script.
>
> <details><summary>Ran 5 commands</summary>
>
> - Ran `git status --short; rg --files -g 'AGENTS.md' -g '*cover*' -g '*merge-scans*' -g '*shared*' -g '*config*' -g 'README*'; ls -a`
> - Ran `ls ../AGENTS.md AGENTS.md bin/AGENTS.md
> cat bin/013-scan-cover-fixed-colors.py bin/015-level-cover.py
> rg -n 'def |config\.|import ' bin/055-merge-scans.py
> cat doc/fixme-013-scan-cover-fixed-colors.py.rotstich.txt
> rg -n 'filename_of_page|def load' src/epub_fxl_scanner/shared.py
> rg -n 'opencv|pillow|numpy|scipy' shell.nix
> rg -n '010-scan-cover|tiff' bin/010-scan-cover.py`
> - Ran `cat bin/010-scan-cover.py
> sed -n '865,880p;940,970p;988,1026p' bin/055-merge-scans.py
> sed -n '150,190p;1010,1032p' src/epub_fxl_scanner/shared.py
> rg -n 'cover_|page_width_mm|page_height_mm' config.toml
> rg -n 'imread|imwrite|def |apply-calibration' bin/012-fix-colors.py
> python3 -c 'import cv2,numpy; print(cv2.__version__)'`
> - Ran `sed -n '25,48p' bin/055-merge-scans.py
> ls /tmp
> command -v nix-shell
> rg -n 'def apply_level|cover.*055|015-level-cover' src readme.md
> sed -n '478,523p' bin/012-fix-colors.py
> ls -l data/scanner-calibration/canon-canoscan-lide-100/sn-KDKD91310`
> - Ran `ls -a /tmp/hocr-score-env
> find /nix/store -maxdepth 2 -name '*opencv*' | head -20
> rg -n '055-merge|010-scan-cover' readme.md
> head -55 bin/012-fix-colors.py
> cat src/epub_fxl_scanner/level_colors.py | sed -n '1,80p'
> rg -n 'do_level|scan_format|cv2_imwrite_params' config.toml`
>
> </details>
>
> Timestamped scans can reveal which images look alike, but they don’t identify the front and back covers. I’ll default to front then back in timestamp order, identify the spine by its narrower shape, and add options to label scans explicitly.
>
> <details><summary>Edited 2 files, ran 6 commands</summary>
>
> - Ran `head -55 bin/012-fix-colors.py
> sed -n '35,80p' src/epub_fxl_scanner/level_colors.py
> rg -n 'do_level|scan_format|cv2_imwrite_params' config.toml
> ls -d /nix/store/*python*env | tail -25
> head -20 /tmp/check-055-probe.py
> rg -n '055-merge|010-scan-cover' readme.md`
> - Ran `cat > bin/016-process-cover.py <<'PY'
> #!/usr/bin/env python3
> """Calibrate, straighten, crop and level timestamped book-cover scans.
>
> Scan each cover upright with a contrasting black or white border around it.
> The first full-width cover scanned is assumed to be the front. Use --front,
> --back and --spine to identify scans by filename or timestamp when needed.
> """
>
> import argparse
> from dataclasses import dataclass
> import math
> from pathlib import Path
> import shutil
> import subprocess
> import sys
> from tempfile import TemporaryDirectory
>
> import cv2
> import numpy as np
>
> sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
> sys.path.insert(0, str(Path.cwd() / "src"))
>
> from epub_fxl_scanner.shared import filename_of_page, load_config
>
>
> COVER_NAMES = ("front", "back", "spine")
> IMAGE_SUFFIXES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".avif"}
>
>
> @dataclass
> class CoverScan:
>     path: Path
>     matrix: np.ndarray
>     size: tuple[int, int]
>     thumbnail: np.ndarray
>     coverage: float
>
>     @property
>     def aspect(self):
>         return self.size[0] / self.size[1]
>
>
> def read_image(path):
>     image = cv2.imread(str(path), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
>     if image is None:
>         raise ValueError(f"{path}: could not read image")
>     return image
>
>
> def inspect_scan(path):
>     image = read_image(path)
>     scale = min(1.0, 1600 / max(image.shape[:2]))
>     preview = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
>     border = np.concatenate((preview[0], preview[-1], preview[:, 0], preview[:, -1]))
>     background = np.median(border, axis=0)
>     if not (background.max() < 65 or background.min() > 190):
>         raise ValueError(f"{path}: expected a black or white border around the cover")
>
>     # Use color distance so colorful edges remain visible at similar luminance.
>     smooth = cv2.medianBlur(preview, 5)
>     distance = np.max(np.abs(smooth.astype(np.int16) - background.astype(np.int16)), axis=2)
>     mask = (distance > 18).astype(np.uint8)
>     mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
>     contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
>     if not contours:
>         raise ValueError(f"{path}: could not detect a cover against the background")
>     contour = max(contours, key=cv2.contourArea)
>     rectangle = cv2.minAreaRect(contour)
>     box = cv2.boxPoints(rectangle)
>     edges = np.roll(box, -1, axis=0) - box
>     angles = (np.degrees(np.arctan2(edges[:, 1], edges[:, 0])) + 90) % 180 - 90
>     horizontal = int(np.argmin(np.abs(angles)))
>     angle = float(angles[horizontal])
>     width = np.linalg.norm(edges[horizontal])
>     height = np.linalg.norm(edges[(horizontal + 1) % 4])
>     if width < 8 or height < 30 or abs(angle) > 8:
>         raise ValueError(f"{path}: could not find an upright cover rectangle")
>     coverage = cv2.contourArea(contour) / (width * height)
>     if coverage < 0.6:
>         raise ValueError(f"{path}: detected cover edges do not form a filled rectangle")
>
>     # Crop just inside the fitted edges to exclude the scanner background.
>     inset = min(2, width / 10, height / 10)
>     size = (round((width - 2 * inset) / scale), round((height - 2 * inset) / scale))
>     center = (np.asarray(rectangle[0]) + 0.5) / scale - 0.5
>     matrix = cv2.getRotationMatrix2D(tuple(center), angle, 1)
>     matrix[:, 2] += (np.asarray(size) - 1) / 2 - center
>
>     # Compare normalized artwork and measured dimensions independently.
>     thumbnail_size = (48, 64)
>     thumbnail_matrix = matrix.copy()
>     factors = np.asarray(thumbnail_size) / size
>     thumbnail_matrix[:, 2] += 0.5
>     thumbnail_matrix *= factors[:, None]
>     thumbnail_matrix[:, 2] -= 0.5
>     thumbnail = cv2.warpAffine(cv2.GaussianBlur(image, (0, 0), max(1, min(size) / 100)),
>                                thumbnail_matrix, thumbnail_size)
>     return CoverScan(path, matrix, size, thumbnail.astype(np.int16), coverage)
>
>
> def artwork_distance(first, second):
>     if any(max(a, b) > min(a, b) * 1.12 for a, b in zip(first.size, second.size)):
>         return math.inf
>     return float(np.mean(np.abs(first.thumbnail - second.thumbnail)))
>
>
> def group_scans(scans):
>     groups = []
>     for scan in scans:
>         # Require a match with every group member to avoid joining through an outlier.
>         distances = [max(artwork_distance(scan, other) for other in group) for group in groups]
>         best = min(range(len(groups)), key=distances.__getitem__, default=None)
>         if best is not None and distances[best] <= 16:
>             groups[best].append(scan)
>         else:
>             groups.append([scan])
>     return groups
>
>
> def select_covers(groups, explicit):
>     for group in groups:
>         print("Similar scans:", ", ".join(str(scan.path) for scan in group), flush=True)
>
>     # All three explicit selections also resolve ambiguous similarity groups.
>     if len(explicit) == 3:
>         return explicit
>     if len(groups) != 3:
>         raise ValueError(f"found {len(groups)} similarity groups, expected 3. "
>                          "Specify --front, --back and --spine to select scans directly.")
>
>     labels = {}
>     for name, scan in explicit.items():
>         index = next(i for i, group in enumerate(groups) if any(s is scan for s in group))
>         if index in labels:
>             raise ValueError("two selected scans are in the same group. "
>                              "Specify all three cover scans to override grouping.")
>         labels[index] = name
>     remaining = [i for i in range(len(groups)) if i not in labels]
>     if "spine" not in labels.values():
>         narrowest = sorted(remaining, key=lambda i: np.median([s.aspect for s in groups[i]]))
>         if len(narrowest) > 1:
>             narrow, wide = (np.median([s.aspect for s in groups[i]]) for i in narrowest[:2])
>             if narrow > wide * 0.75:
>                 raise ValueError("spine group is ambiguous. Specify --spine.")
>         spine = narrowest[0]
>         labels[spine] = "spine"
>         remaining.remove(spine)
>     labels.update(zip(remaining, (name for name in COVER_NAMES if name not in labels.values())))
>
>     selected = explicit.copy()
>     for index, name in labels.items():
>         if name not in selected:
>             group = groups[index]
>             selected[name] = min(group, key=lambda scan: (
>                 sum(artwork_distance(scan, other) for other in group), -scan.coverage
>             ))
>     return selected
>
>
> def prepare_cover(scan, config, corrected):
>     calibration = Path(__file__).resolve().with_name("012-fix-colors.py")
>     subprocess.run([
>         sys.executable, str(calibration), "--apply-calibration",
>         str(config.cover_scanner_calibration_file), str(scan.path), str(corrected),
>     ], check=True)
>     image = cv2.warpAffine(read_image(corrected), scan.matrix, scan.size,
>                            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
>     if config.do_level:
>         from epub_fxl_scanner.level_colors import apply_level
>
>         image = apply_level(image, config.cover_lowthresh, config.cover_highthresh)
>     return image
>
>
> def write_outputs(selected, config, dst, merge_dst, page_names):
>     dst.mkdir(parents=True, exist_ok=True)
>     merge_dst.mkdir(parents=True, exist_ok=True)
>     # 010-scan-cover.py scans at 600 DPI independently of the page scanner.
>     params = [cv2.IMWRITE_TIFF_COMPRESSION, 8, cv2.IMWRITE_TIFF_RESUNIT, 2,
>               cv2.IMWRITE_TIFF_XDPI, 600, cv2.IMWRITE_TIFF_YDPI, 600]
>     with (TemporaryDirectory(dir=dst, prefix=".cover-") as work,
>           TemporaryDirectory(dir=merge_dst, prefix=".cover-") as merge_work):
>         work, merge_work = Path(work), Path(merge_work)
>         images = {}
>         for name in COVER_NAMES:
>             scan = selected[name]
>             print(f"{name}: using {scan.path}", flush=True)
>             images[name] = prepare_cover(scan, config, work / "calibrated.tiff")
>
>         back, spine = images["back"], images["spine"]
>         if spine.shape[0] != back.shape[0]:
>             spine = cv2.resize(spine, (spine.shape[1], back.shape[0]),
>                                interpolation=cv2.INTER_LINEAR)
>         images["backspine"] = np.concatenate((back, spine), axis=1)
>         outputs = []
>         for name, image in images.items():
>             temp = work / f"{name}.tiff"
>             if not cv2.imwrite(str(temp), image, params):
>                 raise OSError(f"could not write {dst / temp.name}")
>             outputs.append((temp, dst / temp.name))
>             if name in page_names:
>                 page_temp = merge_work / page_names[name]
>                 if page_temp.suffix.lower() in (".tif", ".tiff"):
>                     shutil.copyfile(temp, page_temp)
>                 elif not cv2.imwrite(str(page_temp), image, config.cv2_imwrite_params):
>                     raise OSError(f"could not write {merge_dst / page_temp.name}")
>                 outputs.append((page_temp, merge_dst / page_temp.name))
>
>         for temp, output in outputs:
>             temp.replace(output)
>             print(f"Wrote {output}")
>
>
> def main():
>     parser = argparse.ArgumentParser(description=__doc__)
>     parser.add_argument("src", nargs="?", type=Path, default=Path("010-scan-cover"))
>     parser.add_argument("--batch", action="append", type=Path, default=[],
>                         help="include an additional scan directory (repeatable)")
>     parser.add_argument("--dst", type=Path, default=Path("015-level-cover"))
>     parser.add_argument("--merge-dst", type=Path, default=Path("055-merge-scans"))
>     for name in COVER_NAMES:
>         parser.add_argument(f"--{name}", metavar="SCAN",
>                             help=f"select the {name} scan by path, filename or timestamp")
>     args = parser.parse_args()
>
>     directories = {path.resolve() for path in [args.src, *args.batch]}
>     for directory in sorted(directories):
>         if not directory.is_dir():
>             parser.error(f"scan directory not found: {directory}")
>     if directories & {args.dst.resolve(), args.merge_dst.resolve()}:
>         parser.error("output directories must differ from scan directories")
>     paths = sorted({path.resolve() for directory in directories for path in directory.iterdir()
>                     if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES},
>                    key=lambda path: (int(path.stem) if path.stem.isdecimal() else math.inf, path))
>     if not paths:
>         parser.error("no cover scans found")
>
>     try:
>         config = load_config()
>         page_names = {"front": filename_of_page(config.front_cover_page, config),
>                       "backspine": filename_of_page(config.back_cover_page, config)}
>         if page_names["front"] == page_names["backspine"]:
>             raise ValueError("front and back cover page numbers must differ")
>         scans = []
>         for path in paths:
>             try:
>                 scans.append(inspect_scan(path))
>             except ValueError as error:
>                 print(f"Skipping {error}", file=sys.stderr)
>
>         explicit = {}
>         for name in COVER_NAMES:
>             value = getattr(args, name)
>             if value is not None:
>                 matches = [scan for scan in scans if value in (scan.path.name, scan.path.stem)
>                            or Path(value).resolve() == scan.path]
>                 if len(matches) != 1:
>                     raise ValueError(f"--{name} must identify exactly one usable scan: {value}")
>                 explicit[name] = matches[0]
>         if len({scan.path for scan in explicit.values()}) != len(explicit):
>             raise ValueError("each cover must use a different scan")
>         selected = select_covers(group_scans(scans), explicit)
>         write_outputs(selected, config, args.dst, args.merge_dst, page_names)
>     except (ValueError, OSError, subprocess.CalledProcessError, cv2.error) as error:
>         parser.exit(1, f"error: {error}\n")
>
>
> if __name__ == "__main__":
>     main()
> PY
> chmod +x bin/016-process-cover.py
> python3 -m py_compile bin/016-process-cover.py
> ls -ld /tmp/hocr-score-env
> rg -n 'python.*env|opencv' /tmp/hocr-score-env`
> - Ran `source /tmp/hocr-score-env
> python3 -c 'import cv2,skimage; print(cv2.__version__)'
> ls -d /nix/store/*-python3.14-scikit-image-*/lib/python3.14/site-packages
> ls -ld 055-merge-scans
> ls -d 010-scan-cover*`
> - Wrote `./bin/016-process-cover.py` (+8 -7)
> - Wrote `./bin/010-scan-cover.py` (+2 -3)
> - Ran `source /tmp/hocr-score-env
> export PYTHONPATH="$PYTHONPATH:$(printf '%s\n' /nix/store/*-python3.14-{scikit-image,scipy,psutil,tqdm,pillow,imageio,tifffile,lazy-loader,packaging}-*/lib/python3.14/site-packages | paste -sd:)"
> python3 -c 'import cv2,skimage,scipy,psutil,tqdm,PIL; print(cv2.__version__)'
> python3 bin/016-process-cover.py --help`
> - Ran `source /tmp/hocr-score-env
> export PYTHONPATH="$PYTHONPATH:$(printf '%s\n' /nix/store/*-python3.14-{scikit-image,scipy,psutil,tqdm,pillow,imageio,tifffile,lazy-loader,packaging}-*/lib/python3.14/site-packages | paste -sd:)"
> python3 - <<'PY'
> from pathlib import Path
> import tempfile
> import subprocess
> import sys
> import cv2
> import numpy as np
> from PIL import Image
>
> repo = Path.cwd()
> sys.path.insert(0, str(repo / 'src'))
> from epub_fxl_scanner.shared import load_config, filename_of_page
>
> script = repo / 'bin/016-process-cover.py'
> with tempfile.TemporaryDirectory() as work:
>     world = Path(work)
>     (world / 'data').symlink_to(repo / 'data', target_is_directory=True)
>     (world / 'config.toml').write_bytes((repo / 'config.toml').read_bytes())
>     for directory in ('010-scan-cover', 'second'):
>         (world / directory).mkdir()
>     for timestamp, width, height, color, angle, background in [
>         (100, 430, 700, (50, 80, 190), 5, 245),
>         (101, 431, 704, (130, 170, 55), -4, 5),
>         (102, 62, 697, (170, 60, 120), 2, 245),
>         (103, 430, 700, (50, 80, 190), -5, 5),
>         (104, 431, 704, (130, 170, 55), 4, 245),
>         (105, 62, 697, (170, 60, 120), -3, 5),
>     ]:
>         art = np.full((height, width, 3), color, np.uint8)
>         cv2.rectangle(art, (8, 85), (width - 10, 124), (170, 140, 180), -1)
>         cv2.rectangle(art, (8, 215), (width - 10, 320), (70, 120, 115), -1)
>         scan = np.full((1710, 1300, 3), background, np.uint8)
>         x, y = 100 + timestamp % 4 * 13, 240
>         scan[y:y+height, x:x+width] = art
>         scan = cv2.warpAffine(scan, cv2.getRotationMatrix2D((x+width/2, y+height/2), angle, 1),
>                               (1300, 1710), borderValue=(background,) * 3)
>         dest = '010-scan-cover' if timestamp < 103 else 'second'
>         cv2.imwrite(str(world / dest / f'{timestamp}.tiff'), scan)
>     cmd = [sys.executable, str(script), '--batch', 'second']
>     result = subprocess.run(cmd, cwd=world, check=True, capture_output=True, text=True)
>     print(result.stdout)
>     assert '100.tiff' in result.stdout.splitlines()[0] and '103.tiff' in result.stdout.splitlines()[0]
>     assert '101.tiff' in result.stdout.splitlines()[1] and '104.tiff' in result.stdout.splitlines()[1]
>     assert '102.tiff' in result.stdout.splitlines()[2] and '105.tiff' in result.stdout.splitlines()[2]
>     dst = world / '015-level-cover'
>     merge = world / '055-merge-scans'
>     config = load_config(world / 'config.toml')
>     assert (dst / 'front.tiff').read_bytes() == (merge / filename_of_page(config.front_cover_page, config)).read_bytes()
>     assert (dst / 'backspine.tiff').read_bytes() == (merge / filename_of_page(config.back_cover_page, config)).read_bytes()
>     for name in ('front', 'back', 'spine', 'backspine'):
>         with Image.open(dst / f'{name}.tiff') as image:
>             assert image.info['dpi'] == (600, 600)
>     back = cv2.imread(str(dst / 'back.tiff'))
>     spine = cv2.imread(str(dst / 'spine.tiff'))
>     montage = cv2.imread(str(dst / 'backspine.tiff'))
>     assert abs(back.shape[1] - 431) < 10 and abs(back.shape[0] - 704) < 10
>     assert abs(spine.shape[1] - 62) < 10
>     assert np.array_equal(back, montage[:, :back.shape[1]])
>     assert np.array_equal(cv2.resize(spine, (spine.shape[1], back.shape[0])), montage[:, back.shape[1]:])
>     original_front = (dst / 'front.tiff').read_bytes()
>     subprocess.run([*cmd, '--front', '101', '--back', '100', '--spine', '102'],
>                    cwd=world, check=True, capture_output=True)
>     assert (dst / 'front.tiff').read_bytes() != original_front
>     old_front = (dst / 'front.tiff').read_bytes()
>     failure = subprocess.run([*cmd, '--front', '9999'], cwd=world, capture_output=True, text=True)
>     assert failure.returncode and 'exactly one usable scan' in failure.stderr
>     assert (dst / 'front.tiff').read_bytes() == old_front
>     print('Synthetic end-to-end checks passed')
> PY`
> - Wrote `./bin/016-process-cover.py` (+7 -4)
> - Ran `git diff --check
> git diff -- bin/010-scan-cover.py
> git status --short -- bin/010-scan-cover.py bin/016-process-cover.py
> python3 -m py_compile bin/010-scan-cover.py bin/016-process-cover.py`
>
> </details>
</details>

Added [bin/016-process-cover.py](./bin/016-process-cover.py). Run it from the book directory after scanning the front, back, and spine.

```bash
bin/016-process-cover.py
```

It groups similar scans and selects one per cover. It uses the configured scanner calibration and color levels, detects edges against black or white backing, and straightens and crops each cover. It writes `front.tiff`, `back.tiff`, `spine.tiff`, and `backspine.tiff` under `015-level-cover/`, plus the configured numbered front and back-with-spine pages under `055-merge-scans/`.

Automatic selection treats the narrowest group as the spine and the earlier full-width group as the front. Use `--front`, `--back`, and `--spine` with scan timestamps or filenames to override those choices. The montage scales the spine to the back cover’s height when they differ.

Verified end to end with six synthetic scans across both backing colors and rotations up to ±5°, including grouping, explicit selection, montage placement, and byte-identical TIFF copies. Real cover scans remain unverified.

> nitpick: in the status messages printed to stdout, the script should not print the absolute image file paths, but it should print the relative image file paths, relative to the current workdir
>
> currently, with relative paths, the output looks like
> ```
> $ 016-process-cover.py
> Skipping 010-scan-cover/1796722101.tiff: detected cover edges do not form a filled rectangle
> Skipping 010-scan-cover/1796722170.tiff: could not find an upright cover rectangle
> Similar scans: 010-scan-cover/1796720781.tiff
> Similar scans: 010-scan-cover/1796721753.tiff
> Similar scans: 010-scan-cover/1796721811.tiff
> Similar scans: 010-scan-cover/1796721861.tiff
> error: found 4 similarity groups, expected 3. Specify --front, --back and --spine to select scans directly.
> ```
>
> one problem with my "black" background is that this polyester fleece fabric is slightly transparent for sunlight, so during day, this black becomes something between black and darkgrey (with visible gradients and curves...), so i guess we should try to detect one "rectangular-like shape" in each scan and treat that shape as the scanned book cover
>
> expected corner positions:
>
> front cover
>
> 010-scan-cover/1796720781.tiff
>
> top-left corner: x=290, y=424
>
> top-right corner: x=3016, y=424
>
> bottom-left corner: x=309, y=4687
>
> bottom-right corner: x=3041, y=4679
>
> front cover
>
> 010-scan-cover/1796721753.tiff
>
> top-left corner: x=2100, y=2512
>
> top-right corner: x=4824, y=2526
>
> bottom-left corner: x=2092, y=6772
>
> bottom-right corner: x=4824, y=6782
>
> back cover
>
> 010-scan-cover/1796721811.tiff
>
> top-left corner: x=248, y=204
>
> top-right corner: x=2970, y=234
>
> bottom-left corner: x=212, y=4465
>
> bottom-right corner: x=2936, y=4490
>
> back cover
>
> 010-scan-cover/1796721861.tiff
>
> top-left corner: x=2047, y=2232
>
> top-right corner: x=4772, y=2288
>
> bottom-left corner: x=1983, y=6494
>
> bottom-right corner: x=4707, y=6539
>
> spine cover
>
> 010-scan-cover/1796722101.tiff
>
> top-left corner: x=1952, y=223
>
> top-right corner: x=2290, y=248
>
> bottom-left corner: x=1680, y=4470
>
> bottom-right corner: x=2014, y=4492
>
> spine cover
>
> 010-scan-cover/1796722170.tiff
>
> top-left corner: x=2991, y=1646
>
> top-right corner: x=3328, y=1648
>
> bottom-left corner: x=3002, y=5906
>
> bottom-right corner: x=3337, y=5905

<details><summary>6 previous messages</summary>

> I’ll make the status paths relative to the working directory and check whether the six scans are available locally so I can test edge detection against your corner coordinates.
>
> <details><summary>Ran 4 commands</summary>
>
> - Ran `pwd; ls -ld 010-scan-cover; ls -l bin/016-process-cover.py; rg --files --hidden -g '179672*.tiff' -g 'AGENTS.md' | head -40; ls -d ../*/010-scan-cover 2>/dev/null | tail -25; sed -n '35,110p' bin/016-process-cover.py`
> - Ran `cat /tmp/hocr-score-env; sed -n '220,310p' bin/016-process-cover.py; ls -l 010-scan-cover; rg -n 'book_(height|width)|cover_scanner' config.toml
> cat > /tmp/cover-lines.py <<'PY'
> import cv2,numpy as np
> from pathlib import Path
> for p in sorted(Path('010-scan-cover').glob('179*.tiff')):
>  im=cv2.imread(str(p)); s=1600/max(im.shape[:2]); im=cv2.resize(im,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
>  sm=cv2.GaussianBlur(im,(5,5),0.9)
>  ed=np.bitwise_or.reduce([cv2.Canny(c,10,26) for c in cv2.split(sm)])
>  ed[:4]=ed[-4:]=ed[:,:4]=ed[:,-4:]=0
>  lines=cv2.HoughLinesP(ed,1,np.pi/720,30,minLineLength=25,maxLineGap=14)
>  print(p.name,im.shape,s,len(lines))
>  for orient in (0,1):
>   good=[]
>   for x,y,X,Y in lines[:,0]:
>    dx,dy=abs(X-x),abs(Y-y)
>    length=(dx,dy)[orient]
>    if length>=12*(dy,dx)[orient]-3:good.append((length,tuple(np.round(np.array([x,y,X,Y])/s).astype(int))))
>   print(orient,sorted(good,reverse=True)[:22])
> PY
> source /tmp/hocr-score-env
> python3 /tmp/cover-lines.py`
> - Ran `cat > /tmp/cover-samples.py <<'PY'
> import cv2,numpy as np
> from pathlib import Path
> C=[[(290,424),(3016,424),(309,4687),(3041,4679)],[(2100,2512),(4824,2526),(2092,6772),(4824,6782)],[(248,204),(2970,234),(212,4465),(2936,4490)],[(2047,2232),(4772,2288),(1983,6494),(4707,6539)],[(1952,223),(2290,248),(1680,4470),(2014,4492)],[(2991,1646),(3328,1648),(3002,5906),(3337,5905)]]
> for p,c in zip(sorted(Path('010-scan-cover').glob('179*.tiff')),C):
>  im=cv2.imread(str(p)); s=1600/max(im.shape[:2]); im=cv2.resize(im,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
>  c=np.array(c)[[0,1,3,2]]*s
>  print(p.name,flush=True)
>  for a,b in zip(c,np.roll(c,-1,axis=0)):
>   along=a+np.linspace(.1,.9,200)[:,None]*(b-a)
>   d=(b-a); normal=np.array([-d[1],d[0]])/np.linalg.norm(d)
>   vals=[]
>   for off in [-12,-6,-2,2,6,12]:
>    x,y=np.round(along+off*normal).astype(int).T
>    pix=im[y,x].mean(1)
>    vals.append(np.percentile(pix,[10,50,90]).astype(int).tolist())
>   print(vals,flush=True)
> PY
> source /tmp/hocr-score-env
> python3 /tmp/cover-samples.py`
> - Ran `source /tmp/hocr-score-env
> python3 - <<'PY'
> import cv2,numpy as np
> from pathlib import Path
> ls=[cv2.resize(cv2.imread(str(p)),(290,400),interpolation=cv2.INTER_AREA) for p in sorted(Path('010-scan-cover').glob('179*.tiff'))]
> cv2.imwrite('/tmp/cover-contact.jpg', np.vstack((np.hstack(ls[:3]),np.hstack(ls[3:]))))
> PY`
>
> </details>
>
> Viewed an image
>
> <details><summary>Ran 3 commands</summary>
>
> - Ran `cat > /tmp/cover-mask.py <<'PY'
> import cv2,numpy as np
> from pathlib import Path
> for p in sorted(Path('010-scan-cover').glob('179*.tiff')):
>  im=cv2.imread(str(p)); s=1600/max(im.shape[:2]); im=cv2.resize(im,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
>  smooth=cv2.medianBlur(im,5)
>  lab = cv2.cvtColor(smooth,cv2.COLOR_BGR2LAB)[:,:,1:].astype(np.int16)
>  b=np.concatenate((lab[4],lab[-5],lab[:,4],lab[:,-5]))
>  d = np.max(np.abs(lab-np.median(b,axis=0)),axis=2)
>  print(p.name,np.median(b,axis=0),flush=True)
>  for th in [3,5,7,9,11,14,18,22]:
>   m=cv2.morphologyEx((d>th).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((9,9),np.uint8))
>   m=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
>   cs,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
>   for c in sorted(cs,key=cv2.contourArea,reverse=True)[:3]:
>    r=cv2.minAreaRect(c)
>    if min(r[1])<10 or max(r[1])<55:continue
>    cov=cv2.contourArea(c)/np.prod(r[1])
>    b=cv2.boxPoints(r)/s
>    print(th,round(cov,2),np.round(b).astype(int).tolist(),flush=True)
> PY
> source /tmp/hocr-score-env
> python3 /tmp/cover-mask.py`
> - Ran `rg -n 'print|calibration' bin/012-fix-colors.py | tail -15; sed -n '1,45p;130,225p' bin/016-process-cover.py; git status --short -- bin/016-process-cover.py`
> - Ran `cat > /tmp/cover-fit.py <<'PY'
> import cv2,numpy as np
> from pathlib import Path
>
> def box_of(contour):
>     rect=cv2.minAreaRect(contour)
>     box=cv2.boxPoints(rect)
>     box=np.roll(box,-np.argmin(box.sum(axis=1)),axis=0)
>     edges=np.roll(box,-1,axis=0)-box
>     lengths=np.linalg.norm(edges,axis=1)
>     w,h=lengths[:2]
>     if w<8 or h<30 or abs(edges[0,1])>w*.15 or abs(edges[1,0])>h*.15:
>         return
>     coverage=cv2.contourArea(contour)/(w*h)
>     if coverage<.73:
>         return
>     points=contour[:,0]
>     lines=[]
>     for a,d,length,depth in zip(box,edges,lengths,np.roll(lengths,-1)):
>         direction=d/length
>         normal=np.array([-direction[1],direction[0]])
>         along=(points-a)@direction
>         across=(points-a)@normal
>         sample=points[(along>length*.08)&(along<length*.92)&(abs(across)<max(3,min(36,depth*.22)))]
>         if len(sample)<length*.25:
>             return
>         vx,vy,x,y=cv2.fitLine(sample,cv2.DIST_WELSCH,0,.01,.01).ravel()
>         lines.append((np.array([-vy,vx]),vy*-x+vx*y))
>     corners=[]
>     for i,(n,r) in enumerate(lines):
>         prev, pr=lines[i-1]
>         corners.append(np.linalg.solve(np.stack([prev,n]),[pr,r]))
>     return np.array(corners),coverage
>
> def score(box,coverage,image):
>     sides=[]
>     for a,b in zip(box,np.roll(box,-1,axis=0)):
>         d=b-a
>         normal=np.array([-d[1],d[0]])/np.linalg.norm(d)
>         pts=a+np.linspace(.1,.9,64)[:,None]*d
>         offsets=pts+np.array([-5,5])[:,None,None]*normal
>         x,y=np.round(offsets).astype(int).transpose(2,0,1)
>         if x.min()<0 or y.min()<0 or x.max()>=image.shape[1] or y.max()>=image.shape[0]:
>             return 0
>         outer,inner=image[y,x]
>         sides.append(np.mean(np.minimum(25,np.max(np.abs(inner-outer),axis=1))))
>     area=cv2.contourArea(box.astype(np.float32))
>     return np.mean(sides) * np.sqrt(coverage) * (area/image.shape[0]/image.shape[1])**.16
>
> def detect(im):
>     smooth=cv2.medianBlur(im,5)
>     lab = cv2.cvtColor(smooth,cv2.COLOR_BGR2LAB).astype(np.int16)
>     rgb=smooth.astype(np.int16)
>     candidates=[]
>     for image,thresholds in [(lab[:,:,1:],(3,5,7,9,12)),(rgb,(14,23,36,55,80))]:
>         border=np.concatenate((image[4],image[-5],image[:,4],image[:,-5]))
>         d=np.max(np.abs(image-np.median(border,axis=0)),axis=2)
>         for th in thresholds:
>             m=cv2.morphologyEx((d>th).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((9,9),np.uint8))
>             m=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
>             cs,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)
>             for c in sorted(cs,key=cv2.contourArea,reverse=True)[:5]:
>                 if cv2.contourArea(c)<300:continue
>                 result=box_of(c)
>                 if result is None:continue
>                 b,cov=result
>                 candidates.append((score(b,cov,rgb),th,b,cov))
>     return sorted(candidates, key=lambda a:a[0], reverse=True)
>
> if __name__=='__main__':
>  for p in sorted(Path('010-scan-cover').glob('179*.tiff')):
>     im=cv2.imread(str(p)); s=1600/max(im.shape[:2]); im=cv2.resize(im,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
>     print(p.name,flush=True)
>     for score_,t,b,c in detect(im)[:5]:
>         print(round(score_,2),t,round(c,2),np.round((b+.5)/s-.5).astype(int).tolist(),flush=True)
> PY
> source /tmp/hocr-score-env
> OPENBLAS_NUM_THREADS=1 python3 /tmp/cover-fit.py`
>
> </details>
>
> All six scans are available. The fleece folds create stronger brightness changes than some cover edges, especially on the spine. Using color differences to propose shapes and checking for contrast along all four sides has located all six covers. I’ll now check the corner accuracy and duplicate grouping.
>
> <details><summary>Edited a file, ran 4 commands</summary>
>
> - Ran `cat > /tmp/cover-refine.py <<'PY'
> from cover_fit import *
> def refine(box,image):
>  lines=[]
>  for a,b in zip(box,np.roll(box,-1,axis=0)):
>     d=b-a
>     normal=np.array([-d[1],d[0]])/np.linalg.norm(d)
>     pts=a+np.linspace(.08,.92,160)[:,None]*d
>     offsets=np.arange(-8,9)
>     xy=pts+offsets[:,None,None]*normal
>     x,y=np.round(xy).astype(int).transpose(2,0,1)
>     x=np.clip(x,0,image.shape[1]-1); y=np.clip(y,0,image.shape[0]-1)
>     values=image[y,x]
>     contrast=np.max(np.abs(values[4:]-values[:-4]),axis=2)
>     offsets=offsets[2:-2]
>     strength=contrast - .20*abs(offsets[:,None])
>     peak=np.argmax(strength,axis=0)
>     useful=contrast[peak,np.arange(len(pts))]>=3
>     if useful.mean()>=.45:
>         samples=pts+offsets[peak,None]*normal
>         vx,vy,x,y=cv2.fitLine(samples[useful].astype(np.float32),cv2.DIST_WELSCH,0,.01,.01).ravel()
>         normal=np.array([-vy,vx])
>         a=np.array([x,y])
>     lines.append((normal,normal@a))
>  return np.array([np.linalg.solve(np.stack([lines[i-1][0],n]),[lines[i-1][1],r]) for i,(n,r) in enumerate(lines)])
> for p in sorted(Path('010-scan-cover').glob('179*.tiff')):
>  im=cv2.imread(str(p)); s=1600/max(im.shape[:2]); im=cv2.resize(im,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
>  score_,t,b,c=detect(im)[0]
>  lab=cv2.cvtColor(cv2.GaussianBlur(im,(3,3),0),cv2.COLOR_BGR2LAB)[:,:,1:].astype(np.int16)
>  out=refine(b,lab)
>  print(p.name,np.round((out+.5)/s-.5).astype(int).tolist(),flush=True)
> PY
> cp /tmp/cover-fit.py /tmp/cover_fit.py
> source /tmp/hocr-score-env
> OPENBLAS_NUM_THREADS=1 python3 /tmp/cover-refine.py`
> - Ran `python3 - <<'PY'
> from pathlib import Path
> p=Path('bin/016-process-cover.py')
> s=p.read_text().replace('import math\n','import math\nimport os\n')
> start=s.index('def inspect_scan')
> end=s.index('def artwork_distance',start)
> s=s[:start]+'''def side_lines_to_corners(lines):
>     corners = []
>     for index, (normal, offset) in enumerate(lines):
>         previous, previous_offset = lines[index - 1]
>         corners.append(np.linalg.solve([previous, normal], [previous_offset, offset]))
>     return np.asarray(corners, dtype=np.float32)
>
>
> def fit_line(points):
>     vx, vy, x, y = cv2.fitLine(points.astype(np.float32), cv2.DIST_WELSCH, 0,
>                               0.01, 0.01).ravel()
>     normal = np.array([-vy, vx])
>     return normal, normal @ [x, y]
>
>
> def fit_cover_quad(contour):
>     box = cv2.boxPoints(cv2.minAreaRect(contour))
>     box = np.roll(box, -np.argmin(box.sum(axis=1)), axis=0)
>     edges = np.roll(box, -1, axis=0) - box
>     lengths = np.linalg.norm(edges, axis=1)
>     width, height = lengths[:2]
>     if (width < 8 or height < 30 or abs(edges[0, 1]) > width * 0.15
>             or abs(edges[1, 0]) > height * 0.15):
>         return None
>     coverage = cv2.contourArea(contour) / (width * height)
>     if coverage < 0.73:
>         return None
>
>     # Fit each edge independently so folds attached to the mask and small
>     # deviations from a perfect rectangle do not set the crop.
>     points = contour[:, 0] - box[:, None, :]
>     directions = edges / lengths[:, None]
>     lines = []
>     for origin, samples, direction, length, depth in zip(
>             box, points, directions, lengths, np.roll(lengths, -1)):
>         normal = np.array([-direction[1], direction[0]])
>         along = samples @ direction
>         across = samples @ normal
>         strip = max(3, min(36, depth * 0.22))
>         on_side = (along > length * 0.08) & (along < length * 0.92) & (abs(across) < strip)
>         if np.count_nonzero(on_side) < length * 0.25:
>             return None
>         lines.append(fit_line(samples[on_side] + origin))
>
>     corners = side_lines_to_corners(lines)
>     sides = np.roll(corners, -1, axis=0) - corners
>     sizes = np.linalg.norm(sides, axis=1)
>     if (not cv2.isContourConvex(corners) or min(sizes) < 8
>             or np.any(sizes > np.roll(sizes, 2) * 1.15)
>             or np.any(np.abs(sides[[0, 2], 1]) > sizes[[0, 2]] * 0.15)
>             or np.any(np.abs(sides[[1, 3], 0]) > sizes[[1, 3]] * 0.15)):
>         return None
>     return corners, coverage
>
>
> def side_samples(corners, count):
>     for start, end in zip(corners, np.roll(corners, -1, axis=0)):
>         edge = end - start
>         inward = np.array([-edge[1], edge[0]]) / np.linalg.norm(edge)
>         yield start + np.linspace(0.08, 0.92, count)[:, None] * edge, inward
>
>
> def sample_across(image, points, inward, offsets):
>     positions = points + np.asarray(offsets)[:, None, None] * inward
>     x, y = np.round(positions).astype(int).transpose(2, 0, 1)
>     return image[y.clip(0, image.shape[0] - 1), x.clip(0, image.shape[1] - 1)]
>
>
> def score_quad(corners, coverage, image):
>     # Reward contrast along the four sides, with a modest preference for
>     # larger shapes to avoid cropping down to rectangles printed on the cover.
>     scores = []
>     for points, inward in side_samples(corners, 64):
>         outside, inside = sample_across(image, points, inward, [-5, 5])
>         contrast = np.max(np.abs(inside - outside), axis=1)
>         scores.append(np.minimum(25, contrast).mean())
>     area_fraction = cv2.contourArea(corners) / (image.shape[0] * image.shape[1])
>     return np.mean(scores) * math.sqrt(coverage) * area_fraction ** 0.16
>
>
> def refine_quad(corners, image, min_contrast):
>     lines = []
>     offsets = np.arange(-8, 9)
>     for points, inward in side_samples(corners, 160):
>         values = sample_across(image, points, inward, offsets)
>         contrast = np.max(np.abs(values[4:] - values[:-4]), axis=2)
>         candidates = offsets[2:-2]
>         peak = np.argmax(contrast - 0.2 * abs(candidates[:, None]), axis=0)
>         usable = contrast[peak, np.arange(len(points))] >= min_contrast
>         if usable.mean() >= 0.45:
>             samples = points + candidates[peak, None] * inward
>             lines.append(fit_line(samples[usable]))
>         else:
>             lines.append((inward, inward @ points[0]))
>     return side_lines_to_corners(lines)
>
>
> def detect_cover(preview):
>     smooth = cv2.medianBlur(preview, 5)
>     color = smooth.astype(np.int16)
>     chroma = cv2.cvtColor(smooth, cv2.COLOR_BGR2LAB)[:, :, 1:].astype(np.int16)
>     close_kernel = np.ones((9, 9), np.uint8)
>     open_kernel = np.ones((5, 5), np.uint8)
>     best = None
>     # Chroma can separate a cover from unevenly lit fabric. Color distance
>     # also uses brightness and can separate neutral artwork from the backing.
>     for features, thresholds, min_contrast in (
>             (chroma, (3, 5, 7, 9, 12), 3),
>             (color, (14, 23, 36, 55, 80), 10)):
>         border = np.concatenate((features[0], features[-1], features[:, 0], features[:, -1]))
>         distance = np.max(np.abs(features - np.median(border, axis=0)), axis=2)
>         for threshold in thresholds:
>             mask = (distance > threshold).astype(np.uint8)
>             mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel)
>             mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel)
>             contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
>             for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
>                 if cv2.contourArea(contour) < 300:
>                     break
>                 fitted = fit_cover_quad(contour)
>                 if fitted is None:
>                     continue
>                 corners, coverage = fitted
>                 score = score_quad(corners, coverage, color)
>                 if best is None or score > best[0]:
>                     best = score, corners, coverage, features, min_contrast
>     if best is None or best[0] < 2:
>         return None
>     _, corners, coverage, features, min_contrast = best
>     refined = refine_quad(corners, features, min_contrast)
>     if cv2.isContourConvex(refined) and np.max(np.linalg.norm(refined - corners, axis=1)) <= 12:
>         corners = refined
>     return corners, coverage
>
>
> def inspect_scan(path):
>     image = read_image(path)
>     scale = min(1.0, 1600 / max(image.shape[:2]))
>     preview = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
>     detected = detect_cover(preview)
>     if detected is None:
>         raise ValueError(f"{path}: could not find an upright cover with four detectable edges")
>     corners, coverage = detected
>     lengths = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
>     width, height = (lengths[:2] + lengths[2:]) / 2
>
>     # Keep the fitted edges just outside the cropped image to exclude the
>     # scanner backing. Use the same geometry for the full scan and thumbnail.
>     inset = min(2, width / 10, height / 10) / scale
>     size = (round(width / scale - 2 * inset), round(height / scale - 2 * inset))
>     left, top = -inset - 0.5, -inset - 0.5
>     right, bottom = size[0] + inset - 0.5, size[1] + inset - 0.5
>     target = np.float32([[left, top], [right, top], [right, bottom], [left, bottom]])
>     source = (corners + 0.5) / scale - 0.5
>     matrix = cv2.getPerspectiveTransform(source.astype(np.float32), target)
>
>     thumbnail_size = (192, 256)
>     factors = np.asarray(thumbnail_size) / size
>     thumbnail_target = (target + 0.5) * factors - 0.5
>     thumbnail_matrix = cv2.getPerspectiveTransform(corners, thumbnail_target.astype(np.float32))
>     thumbnail = cv2.warpPerspective(preview, thumbnail_matrix, thumbnail_size)
>     thumbnail = cv2.resize(thumbnail, (48, 64), interpolation=cv2.INTER_AREA)
>     return CoverScan(path, matrix, size, thumbnail.astype(np.int16), coverage)
>
>
> '''+s[end:]
> s=s.replace('], check=True)\n    image = cv2.warpAffine','], check=True, stdout=subprocess.DEVNULL)\n    image = cv2.warpPerspective')
> s=s.replace('print(f"Wrote {output}")','print(f"Wrote {os.path.relpath(output)}")')
> s=s.replace('directories = {path.resolve() for path in [args.src, *args.batch]}','directories = {Path(os.path.relpath(path)) for path in [args.src, *args.batch]}')
> s=s.replace('if directories & {args.dst.resolve(), args.merge_dst.resolve()}:','if any(directory.resolve() in {args.dst.resolve(), args.merge_dst.resolve()}\n           for directory in directories):')
> s=s.replace('    paths = sorted({path.resolve() for directory in directories for path in directory.iterdir()\n                    if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES},\n                   key=', '''    sources = {}
>     for directory in sorted(directories):
>         for path in sorted(directory.iterdir()):
>             if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
>                 sources.setdefault(path.resolve(), path)
>     paths = sorted(sources.values(),
>                    key=''')
> s=s.replace('or Path(value).resolve() == scan.path]', 'or Path(value).resolve() == scan.path.resolve()]')
> p.write_text(s)
> PY
> python3 -m py_compile bin/016-process-cover.py
> source /tmp/hocr-score-env
> export PYTHONPATH="$PYTHONPATH:$(printf '%s\n' /nix/store/*-python3.14-{scikit-image,scipy,psutil,tqdm,pillow,imageio,tifffile,lazy-loader,packaging}-*/lib/python3.14/site-packages | paste -sd:)"
> cover_run_dir=$(mktemp -d /tmp/cover-real.XXXXXX)
> OPENBLAS_NUM_THREADS=1 python3 bin/016-process-cover.py "$PWD/010-scan-cover" --dst "$cover_run_dir/level" --merge-dst "$cover_run_dir/merge"`
> - Wrote `./bin/016-process-cover.py` (+18 -5)
> - Ran `source /tmp/hocr-score-env
> OPENBLAS_NUM_THREADS=1 python3 - <<'PY'
> import os
> import runpy
> import tempfile
> from pathlib import Path
> import cv2
> import numpy as np
> m = runpy.run_path('bin/016-process-cover.py')
> assert m['workdir_path'](Path(os.environ['PWD']) / '010-scan-cover') == Path('010-scan-cover')
> expected = [
>     [(290,424),(3016,424),(3041,4679),(309,4687)],
>     [(2100,2512),(4824,2526),(4824,6782),(2092,6772)],
>     [(248,204),(2970,234),(2936,4490),(212,4465)],
>     [(2047,2232),(4772,2288),(4707,6539),(1983,6494)],
>     [(1952,223),(2290,248),(2014,4492),(1680,4470)],
>     [(2991,1646),(3328,1648),(3337,5905),(3002,5906)],
> ]
> for path, corners in zip(sorted(Path('010-scan-cover').glob('179*.tiff')), expected, strict=True):
>     scan = m['inspect_scan'](path)
>     image = cv2.imread(str(path))
>     scale = 1600 / max(image.shape[:2])
>     preview = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
>     detected, _ = m['detect_cover'](preview)
>     measured = (detected + 0.5) / scale - 0.5
>     error = np.linalg.norm(measured - corners, axis=1).max()
>     warped = cv2.perspectiveTransform(np.float32([corners]), scan.matrix)[0]
>     print(path, scan.size, f'max corner difference {error:.1f} px')
>     assert error < 30 and np.isfinite(warped).all()
>
> with tempfile.TemporaryDirectory() as d:
>     scans = []
>     for i, (background, width, angle) in enumerate([(252,380,5),(3,380,-5),(252,52,-4),(3,52,4)]):
>         image = np.full((900,700,3), background, np.uint8)
>         cv2.rectangle(image, (95,115), (95+width-1,755), (105,105,105), -1)
>         cv2.rectangle(image, (102,185), (95+width-7,285), (125,125,125), -1)
>         transform = cv2.getRotationMatrix2D((95+width/2,435),angle,1)
>         image = cv2.warpAffine(image,transform,(700,900),borderValue=(background,)*3)
>         path = Path(d) / f'{i}.tiff'
>         cv2.imwrite(str(path),image)
>         scan = m['inspect_scan'](path)
>         assert abs(scan.size[0]-width) <= 8 and abs(scan.size[1]-641) <= 8, scan.size
>         scans.append(scan)
>     assert [len(g) for g in m['group_scans'](scans)] == [2,2]
>     assert m['detect_cover'](np.full((900,700,3), 60, np.uint8)) is None
> print('Geometry and path checks passed')
> PY
> git diff --check`
> - Ran `source /tmp/hocr-score-env
> OPENBLAS_NUM_THREADS=1 python3 - <<'PY'
> from contextlib import redirect_stdout
> from io import StringIO
> from pathlib import Path
> import cv2
> import os
> import runpy
> import sys
> m = runpy.run_path('bin/016-process-cover.py')
> main = m['main']
> def verify(selected, *args):
>     assert [selected[name].path.name for name in ('front','back','spine')] == [
>         '1796720781.tiff','1796721811.tiff','1796722101.tiff'
>     ]
> main.__globals__['write_outputs'] = verify
> sys.argv = ['016-process-cover.py', str(Path(os.environ['PWD']) / '010-scan-cover')]
> out = StringIO()
> with redirect_stdout(out):
>     main()
> lines = out.getvalue().splitlines()
> assert len(lines) == 3 and all(line.count('010-scan-cover/') == 2 for line in lines), lines
> assert all(line.startswith('Similar scans: 010-scan-cover/') and '/../' not in line for line in lines), lines
> print(*lines, sep='\n')
> base = Path('/tmp/cover-real.DCAMGo')
> level, merge = base / 'level', base / 'merge'
> assert (level / 'front.tiff').read_bytes() == (merge / '001.tiff').read_bytes()
> assert (level / 'backspine.tiff').read_bytes() == (merge / '002.tiff').read_bytes()
> back = cv2.imread(str(level / 'back.tiff'))
> spine = cv2.imread(str(level / 'spine.tiff'))
> montage = cv2.imread(str(level / 'backspine.tiff'))
> assert montage.shape[:2] == (back.shape[0], back.shape[1]+spine.shape[1])
> print('Real outputs and relative grouping messages verified')
> PY
> git diff --check
> git status --short -- bin/016-process-cover.py`
> - Wrote `./bin/016-process-cover.py` (+1 -0)
>
> </details>
</details>

Updated the cover processor to print paths relative to the working directory, even when given an absolute input directory. It now fits a four-sided cover outline using local color and brightness contrast, so it can handle the uneven lighting on the black fleece.

All six real scans grouped into the expected front, back, and spine pairs, and the script generated all six output files. The fitted corners were within 9 pixels of your coordinates for the front and back scans and within 24 pixels for the spine scans.

> nitpick: the default args.dst should be "016-process-cover" (the "stem" of the script filename)

<details><summary>2 previous messages</summary>

> I’ll derive the default output directory from the script filename and verify the CLI help shows it.
>
> <details><summary>Edited a file, ran a command</summary>
>
> - Wrote `./bin/016-process-cover.py` (+1 -1)
> - Ran `source /tmp/hocr-score-env
> python3 bin/016-process-cover.py --help | rg 'cover TIFF directory'
> git diff --check`
>
> </details>
</details>

`--dst` now defaults to the script’s filename stem, `016-process-cover`. Verified with `--help`.
