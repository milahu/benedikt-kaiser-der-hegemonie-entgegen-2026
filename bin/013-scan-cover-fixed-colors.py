#!/usr/bin/env python3
"""Apply scanner calibration and color leveling to cover scans."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path.cwd() / "src"))

from epub_fxl_scanner.shared import (
    config_path,
    load_config,
    remove_done_files,
)


IMAGE_SUFFIXES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".avif"}


def main():
    script = Path(__file__)
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--src", type=Path, default=Path("010-scan-cover"),
                        metavar="DIR", help="Input directory for cover scans")
    parser.add_argument("--dst", type=Path, default=Path(script.stem),
                        metavar="DIR", help="Output directory for processed covers")
    args = parser.parse_args()
    src = args.src
    dst = args.dst
    scans = sorted(path for path in src.glob("*")
                   if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
    scans = remove_done_files(scans, dst)
    if not scans:
        print("nothing to do")
        return

    config = load_config()
    calibration_script = script.resolve().with_name("012-fix-colors.py")
    calibration_profile = Path(config.cover_scanner_calibration_file)
    # Refresh calibration-only outputs from the old version of this step.
    dependencies = [script, calibration_script, calibration_profile]
    if config_path.is_file():
        dependencies.append(config_path)
    processing_mtime = max(path.stat().st_mtime_ns for path in dependencies)

    dst.mkdir(exist_ok=True)
    processed = False
    for scan in tqdm(scans, ncols=80, unit="scan"):
        output = dst / scan.name
        input_mtime = max(scan.stat().st_mtime_ns, processing_mtime)
        if output.is_file() and output.stat().st_mtime_ns >= input_mtime:
            continue

        with TemporaryDirectory(dir=dst, prefix=".cover-") as work:
            staged_output = Path(work) / scan.name
            corrected = Path(work) / "calibrated" / "scan.tiff" if config.do_level else staged_output
            corrected.parent.mkdir(exist_ok=True)
            subprocess.run([
                sys.executable, str(calibration_script),
                "--apply-calibration", str(calibration_profile), str(scan), str(corrected),
            ], check=True, stdout=subprocess.DEVNULL)

            if config.do_level:
                from epub_fxl_scanner.level_colors import apply_level

                image = cv2.imread(str(corrected), cv2.IMREAD_UNCHANGED)
                if image is None:
                    raise OSError(f"Could not read calibrated image: {corrected}")
                image = apply_level(image, config.cover_lowthresh, config.cover_highthresh)
                if not cv2.imwrite(str(staged_output), image):
                    raise OSError(f"Could not write output image: {output}")

            staged_output.replace(output)
        tqdm.write(f"done {output}")
        processed = True

    if not processed:
        print("nothing to do")


if __name__ == "__main__":
    main()
