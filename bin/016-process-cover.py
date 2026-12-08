#!/usr/bin/env python3
"""Calibrate, straighten, crop and level timestamped book-cover scans.

Scan each cover upright with a contrasting black or white border around it.
The border can vary in brightness if the cover edges remain visible.
The first full-width cover scanned is assumed to be the front. Use --front,
--back and --spine to identify scans by filename or timestamp when needed.
"""

import argparse
from dataclasses import dataclass
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path.cwd() / "src"))

from epub_fxl_scanner.shared import filename_of_page, load_config


COVER_NAMES = ("front", "back", "spine")
IMAGE_SUFFIXES = {".tif", ".tiff", ".jpg", ".jpeg", ".png", ".avif"}


def workdir_path(path):
    if path.is_absolute():
        # Resolve parent directory aliases, keeping the visible filename.
        path = path.parent.resolve() / path.name
    return Path(os.path.relpath(path))


@dataclass
class CoverScan:
    path: Path
    matrix: np.ndarray
    size: tuple[int, int]
    thumbnail: np.ndarray
    coverage: float

    @property
    def aspect(self):
        return self.size[0] / self.size[1]


def read_image(path):
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"{path}: could not read image")
    return image


def side_lines_to_corners(lines):
    corners = []
    for index, (normal, offset) in enumerate(lines):
        previous, previous_offset = lines[index - 1]
        directions = np.array([previous, normal])
        if abs(np.linalg.det(directions)) < 0.8:
            return None
        corners.append(np.linalg.solve(directions, [previous_offset, offset]))
    return np.asarray(corners, dtype=np.float32)


def fit_line(points):
    vx, vy, x, y = cv2.fitLine(points.astype(np.float32), cv2.DIST_WELSCH, 0,
                              0.01, 0.01).ravel()
    normal = np.array([-vy, vx])
    return normal, normal @ [x, y]


def fit_cover_quad(contour):
    box = cv2.boxPoints(cv2.minAreaRect(contour))
    box = np.roll(box, -np.argmin(box.sum(axis=1)), axis=0)
    edges = np.roll(box, -1, axis=0) - box
    lengths = np.linalg.norm(edges, axis=1)
    width, height = lengths[:2]
    if (width < 8 or height < 30 or abs(edges[0, 1]) > width * 0.15
            or abs(edges[1, 0]) > height * 0.15):
        return None
    coverage = cv2.contourArea(contour) / (width * height)
    if coverage < 0.73:
        return None

    # Fit each edge independently so folds attached to the mask and small
    # deviations from a perfect rectangle do not set the crop.
    points = contour[:, 0] - box[:, None, :]
    directions = edges / lengths[:, None]
    lines = []
    for origin, samples, direction, length, depth in zip(
            box, points, directions, lengths, np.roll(lengths, -1)):
        normal = np.array([-direction[1], direction[0]])
        along = samples @ direction
        across = samples @ normal
        strip = max(3, min(36, depth * 0.22))
        on_side = (along > length * 0.08) & (along < length * 0.92) & (abs(across) < strip)
        if np.count_nonzero(on_side) < length * 0.25:
            return None
        lines.append(fit_line(samples[on_side] + origin))

    corners = side_lines_to_corners(lines)
    if corners is None:
        return None
    sides = np.roll(corners, -1, axis=0) - corners
    sizes = np.linalg.norm(sides, axis=1)
    if (not cv2.isContourConvex(corners) or min(sizes) < 8
            or np.any(sizes > np.roll(sizes, 2) * 1.15)
            or np.any(np.abs(sides[[0, 2], 1]) > sizes[[0, 2]] * 0.15)
            or np.any(np.abs(sides[[1, 3], 0]) > sizes[[1, 3]] * 0.15)):
        return None
    return corners, coverage


def side_samples(corners, count):
    for start, end in zip(corners, np.roll(corners, -1, axis=0)):
        edge = end - start
        inward = np.array([-edge[1], edge[0]]) / np.linalg.norm(edge)
        yield start + np.linspace(0.08, 0.92, count)[:, None] * edge, inward


def sample_across(image, points, inward, offsets):
    positions = points + np.asarray(offsets)[:, None, None] * inward
    x, y = np.round(positions).astype(int).transpose(2, 0, 1)
    return image[y.clip(0, image.shape[0] - 1), x.clip(0, image.shape[1] - 1)]


def score_quad(corners, coverage, image):
    # Reward contrast along the four sides, with a modest preference for
    # larger shapes to avoid cropping down to rectangles printed on the cover.
    scores = []
    for points, inward in side_samples(corners, 64):
        outside, inside = sample_across(image, points, inward, [-5, 5])
        contrast = np.max(np.abs(inside - outside), axis=1)
        scores.append(np.minimum(25, contrast).mean())
    area_fraction = cv2.contourArea(corners) / (image.shape[0] * image.shape[1])
    return np.mean(scores) * math.sqrt(coverage) * area_fraction ** 0.16


def refine_quad(corners, image, min_contrast):
    lines = []
    offsets = np.arange(-8, 9)
    for points, inward in side_samples(corners, 160):
        values = sample_across(image, points, inward, offsets)
        contrast = np.max(np.abs(values[4:] - values[:-4]), axis=2)
        candidates = offsets[2:-2]
        peak = np.argmax(contrast - 0.2 * abs(candidates[:, None]), axis=0)
        usable = contrast[peak, np.arange(len(points))] >= min_contrast
        if usable.mean() >= 0.45:
            samples = points + candidates[peak, None] * inward
            lines.append(fit_line(samples[usable]))
        else:
            lines.append((inward, inward @ points[0]))
    return side_lines_to_corners(lines)


def detect_cover(preview):
    smooth = cv2.medianBlur(preview, 5)
    color = smooth.astype(np.int16)
    chroma = cv2.cvtColor(smooth, cv2.COLOR_BGR2LAB)[:, :, 1:].astype(np.int16)
    close_kernel = np.ones((9, 9), np.uint8)
    open_kernel = np.ones((5, 5), np.uint8)
    best = None
    # Chroma can separate a cover from unevenly lit fabric. Color distance
    # also uses brightness and can separate neutral artwork from the backing.
    for features, thresholds, min_contrast in (
            (chroma, (3, 5, 7, 9, 12), 3),
            (color, (14, 23, 36, 55, 80), 10)):
        border = np.concatenate((features[0], features[-1], features[:, 0], features[:, -1]))
        distance = np.max(np.abs(features - np.median(border, axis=0)), axis=2)
        for threshold in thresholds:
            mask = (distance > threshold).astype(np.uint8)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
                if cv2.contourArea(contour) < 300:
                    break
                fitted = fit_cover_quad(contour)
                if fitted is None:
                    continue
                corners, coverage = fitted
                score = score_quad(corners, coverage, color)
                if best is None or score > best[0]:
                    best = score, corners, coverage, features, min_contrast
    if best is None or best[0] < 2:
        return None
    _, corners, coverage, features, min_contrast = best
    refined = refine_quad(corners, features, min_contrast)
    if (refined is not None and cv2.isContourConvex(refined)
            and np.max(np.linalg.norm(refined - corners, axis=1)) <= 12):
        corners = refined
    return corners, coverage


def inspect_scan(path):
    image = read_image(path)
    scale = min(1.0, 1600 / max(image.shape[:2]))
    preview = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    detected = detect_cover(preview)
    if detected is None:
        raise ValueError(f"{path}: could not find an upright cover with four detectable edges")
    corners, coverage = detected
    lengths = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    width, height = (lengths[:2] + lengths[2:]) / 2

    # Keep the fitted edges just outside the cropped image to exclude the
    # scanner backing. Use the same geometry for the full scan and thumbnail.
    inset = min(2, width / 10, height / 10) / scale
    size = (round(width / scale - 2 * inset), round(height / scale - 2 * inset))
    left, top = -inset - 0.5, -inset - 0.5
    right, bottom = size[0] + inset - 0.5, size[1] + inset - 0.5
    target = np.float32([[left, top], [right, top], [right, bottom], [left, bottom]])
    source = (corners + 0.5) / scale - 0.5
    matrix = cv2.getPerspectiveTransform(source.astype(np.float32), target)

    thumbnail_size = (192, 256)
    factors = np.asarray(thumbnail_size) / size
    thumbnail_target = (target + 0.5) * factors - 0.5
    thumbnail_matrix = cv2.getPerspectiveTransform(corners, thumbnail_target.astype(np.float32))
    thumbnail = cv2.warpPerspective(preview, thumbnail_matrix, thumbnail_size)
    thumbnail = cv2.resize(thumbnail, (48, 64), interpolation=cv2.INTER_AREA)
    return CoverScan(path, matrix, size, thumbnail.astype(np.int16), coverage)


def artwork_distance(first, second):
    if any(max(a, b) > min(a, b) * 1.12 for a, b in zip(first.size, second.size)):
        return math.inf
    return float(np.mean(np.abs(first.thumbnail - second.thumbnail)))


def group_scans(scans):
    groups = []
    for scan in scans:
        # Require a match with every group member to avoid joining through an outlier.
        distances = [max(artwork_distance(scan, other) for other in group) for group in groups]
        best = min(range(len(groups)), key=distances.__getitem__, default=None)
        if best is not None and distances[best] <= 16:
            groups[best].append(scan)
        else:
            groups.append([scan])
    return groups


def select_covers(groups, explicit):
    for group in groups:
        print("Similar scans:", " ".join(str(scan.path) for scan in group), flush=True)

    # All three explicit selections also resolve ambiguous similarity groups.
    if len(explicit) == 3:
        return explicit
    if len(groups) != 3:
        raise ValueError(f"found {len(groups)} similarity groups, expected 3. "
                         "Specify --front, --back and --spine to select scans directly.")

    labels = {}
    for name, scan in explicit.items():
        index = next(i for i, group in enumerate(groups) if any(s is scan for s in group))
        if index in labels:
            raise ValueError("two selected scans are in the same group. "
                             "Specify all three cover scans to override grouping.")
        labels[index] = name
    remaining = [i for i in range(len(groups)) if i not in labels]
    if "spine" not in labels.values():
        narrowest = sorted(remaining, key=lambda i: np.median([s.aspect for s in groups[i]]))
        if len(narrowest) > 1:
            narrow, wide = (np.median([s.aspect for s in groups[i]]) for i in narrowest[:2])
            if narrow > wide * 0.75:
                raise ValueError("spine group is ambiguous. Specify --spine.")
        spine = narrowest[0]
        labels[spine] = "spine"
        remaining.remove(spine)
    labels.update(zip(remaining, (name for name in COVER_NAMES if name not in labels.values())))

    selected = explicit.copy()
    for index, name in labels.items():
        if name not in selected:
            group = groups[index]
            selected[name] = min(group, key=lambda scan: (
                sum(artwork_distance(scan, other) for other in group), -scan.coverage
            ))
    return selected


def prepare_cover(scan, config, corrected):
    calibration = Path(__file__).resolve().with_name("012-fix-colors.py")
    subprocess.run([
        sys.executable, str(calibration), "--apply-calibration",
        str(config.cover_scanner_calibration_file), str(scan.path), str(corrected),
    ], check=True, stdout=subprocess.DEVNULL)
    image = cv2.warpPerspective(read_image(corrected), scan.matrix, scan.size,
                                flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if config.do_level:
        from epub_fxl_scanner.level_colors import apply_level

        image = apply_level(image, config.cover_lowthresh, config.cover_highthresh)
    return image


def write_outputs(selected, config, dst, merge_dst, page_names):
    dst.mkdir(parents=True, exist_ok=True)
    merge_dst.mkdir(parents=True, exist_ok=True)
    # 010-scan-cover.py scans at 600 DPI independently of the page scanner.
    params = [cv2.IMWRITE_TIFF_COMPRESSION, 8, cv2.IMWRITE_TIFF_RESUNIT, 2,
              cv2.IMWRITE_TIFF_XDPI, 600, cv2.IMWRITE_TIFF_YDPI, 600]
    with (TemporaryDirectory(dir=dst, prefix=".cover-") as work,
          TemporaryDirectory(dir=merge_dst, prefix=".cover-") as merge_work):
        work, merge_work = Path(work), Path(merge_work)
        images = {}
        for name in COVER_NAMES:
            scan = selected[name]
            print(f"{name}: using {scan.path}", flush=True)
            images[name] = prepare_cover(scan, config, work / "calibrated.tiff")

        back, spine = images["back"], images["spine"]
        if spine.shape[0] != back.shape[0]:
            spine = cv2.resize(spine, (spine.shape[1], back.shape[0]),
                               interpolation=cv2.INTER_LINEAR)
        images["backspine"] = np.concatenate((back, spine), axis=1)
        outputs = []
        for name, image in images.items():
            temp = work / f"{name}.tiff"
            if not cv2.imwrite(str(temp), image, params):
                raise OSError(f"could not write {dst / temp.name}")
            outputs.append((temp, dst / temp.name))
            if name in page_names:
                page_temp = merge_work / page_names[name]
                if page_temp.suffix.lower() in (".tif", ".tiff"):
                    shutil.copyfile(temp, page_temp)
                elif not cv2.imwrite(str(page_temp), image, config.cv2_imwrite_params):
                    raise OSError(f"could not write {merge_dst / page_temp.name}")
                outputs.append((page_temp, merge_dst / page_temp.name))

        for temp, output in outputs:
            temp.replace(output)
            print(f"done {workdir_path(output)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", nargs="?", type=Path, default=Path("010-scan-cover"),
                        help="cover scan directory (default: %(default)s)")
    parser.add_argument("--batch", action="append", type=Path, default=[],
                        help="include an additional scan directory (repeatable)")
    parser.add_argument("--dst", type=Path, default=Path(Path(__file__).stem),
                        help="cover TIFF directory (default: %(default)s)")
    parser.add_argument("--merge-dst", type=Path, default=Path("055-merge-scans"),
                        help="numbered cover page directory (default: %(default)s)")
    for name in COVER_NAMES:
        parser.add_argument(f"--{name}", metavar="SCAN",
                            help=f"select the {name} scan by path, filename or timestamp")
    args = parser.parse_args()

    directories = {workdir_path(path) for path in [args.src, *args.batch]}
    for directory in sorted(directories):
        if not directory.is_dir():
            parser.error(f"scan directory not found: {directory}")
    if any(directory.resolve() in {args.dst.resolve(), args.merge_dst.resolve()}
           for directory in directories):
        parser.error("output directories must differ from scan directories")
    sources = {}
    for directory in sorted(directories):
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
                sources.setdefault(path.resolve(), path)
    paths = sorted(sources.values(),
                   key=lambda path: (int(path.stem) if path.stem.isdecimal() else math.inf, path))
    if not paths:
        parser.error("no cover scans found")

    try:
        config = load_config()
        if config.num_pages == 0:
            raise ValueError("config.num_pages is zero. hint: update config.toml")
        page_names = {"front": filename_of_page(config.front_cover_page, config),
                      "backspine": filename_of_page(config.back_cover_page, config)}
        if page_names["front"] == page_names["backspine"]:
            raise ValueError("front and back cover page numbers must differ")

        outputs = [args.dst / f"{name}.tiff" for name in (*COVER_NAMES, "backspine")]
        outputs.extend(args.merge_dst / filename for filename in page_names.values())
        newest_scan = max(path.stat().st_mtime_ns for path in paths)
        if all(path.is_file() and path.stat().st_mtime_ns >= newest_scan for path in outputs):
            print("nothing to do")
            return

        scans = []
        for path in paths:
            try:
                scans.append(inspect_scan(path))
            except ValueError as error:
                print(f"Skipping {error}", file=sys.stderr)

        explicit = {}
        for name in COVER_NAMES:
            value = getattr(args, name)
            if value is not None:
                matches = [scan for scan in scans if value in (scan.path.name, scan.path.stem)
                           or Path(value).resolve() == scan.path.resolve()]
                if len(matches) != 1:
                    raise ValueError(f"--{name} must identify exactly one usable scan: {value}")
                explicit[name] = matches[0]
        if len({scan.path for scan in explicit.values()}) != len(explicit):
            raise ValueError("each cover must use a different scan")
        selected = select_covers(group_scans(scans), explicit)
        write_outputs(selected, config, args.dst, args.merge_dst, page_names)
    except (ValueError, OSError, subprocess.CalledProcessError, cv2.error) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
