"""Offline BUSBRA preparation and deterministic, case-grouped research datasets.

No downloads or training occur here. Official fold CSVs are copied verbatim but
never used for splitting: their validation columns can leak Cases. A Case is a
source grouping, not an independently verified patient identity. Failed prepares
may leave an incomplete destination for inspection, but never publish a manifest.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import random
import shutil
import struct
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

OFFICIAL_SOURCE = "https://zenodo.org/records/8231412"
OFFICIAL_IMAGE_COUNT = 1875
SPLITS = ("train", "val", "test")
_METADATA_FILES = {"bus_data.csv", "5-fold-cv.csv", "10-fold-cv.csv", "LICENSE.txt"}


def _absolute(path: Path) -> Path:
    path = Path(path)
    if ".." in path.parts:
        raise ValueError(f"Path traversal is forbidden: {path}")
    absolute = Path(os.path.abspath(path))
    for component in (absolute, *absolute.parents):
        if component.is_symlink():
            raise ValueError(f"Symlinks are forbidden: {component}")
    return absolute


def _relative(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError(f"Unsafe relative path: {value!r}")
    parts = value.split("/")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return path


def _file(root: Path, relative: str, *, must_exist: bool = True) -> Path:
    path = _absolute(root.joinpath(*_relative(relative).parts))
    if not path.is_relative_to(root):
        raise ValueError(f"Path escapes dataset root: {relative}")
    if must_exist and not path.is_file():
        raise ValueError(f"Missing dataset file: {path}")
    return path


def manifest_sha256(path: Path) -> str:
    """SHA-256 of the manifest's exact on-disk bytes (also usable for files)."""
    digest = hashlib.sha256()
    with _absolute(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _positive_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"Invalid {name}: {value!r}")
    if len(_relative(value).parts) != 1:
        raise ValueError(f"Invalid {name}: {value!r}")
    return value


def _png(path: Path, *, binary: bool = False) -> np.ndarray:
    # verify() checks PNG structure/CRC; a separate open+load forces pixel decoding.
    with Image.open(path) as image:
        if image.format != "PNG" or getattr(image, "n_frames", 1) != 1:
            raise ValueError(f"Expected single-frame PNG: {path}")
        image.verify()
    with Image.open(path) as image:
        image.load()
        if binary:
            values = set(np.unique(np.asarray(image)).tolist())
            if not (values <= {0, 1} or values <= {0, 255}):
                raise ValueError(f"Mask is not binary: {path}")
        return np.array(image.convert("L"), dtype=np.uint8)


def _pair(root: Path, row: dict) -> tuple[np.ndarray, np.ndarray]:
    image = _png(_file(root, row["image"]))
    mask = _png(_file(root, row["mask"]), binary=True)
    if image.shape != mask.shape:
        raise ValueError(f"Image/mask dimensions differ: {row['id']}")
    values = set(np.unique(mask).tolist())
    if not (values <= {0, 1} or values <= {0, 255}):
        raise ValueError(f"Mask is not binary: {row['id']}")
    return image, (mask > 0).astype(np.uint8)


def _pixel_key(image: np.ndarray) -> str:
    digest = hashlib.sha256(struct.pack(">QQ", *image.shape))
    digest.update(image.tobytes())
    return digest.hexdigest()


def _case_splits(rows: list[dict], seed: int) -> dict[str, str]:
    classes: dict[str, set[str]] = {}
    case_class: dict[str, str] = {}
    for row in rows:
        case, pathology = row["case"], row["pathology"]
        if case in case_class and case_class[case] != pathology:
            raise ValueError(f"Case has conflicting Pathology values: {case}")
        case_class[case] = pathology
        classes.setdefault(pathology, set()).add(case)
    result = {}
    rng = random.Random(seed)
    for pathology in sorted(classes):
        cases = sorted(classes[pathology])
        rng.shuffle(cases)
        quotas = [len(cases) * ratio for ratio in (0.70, 0.15, 0.15)]
        counts = [math.floor(quota) for quota in quotas]
        # Largest remainder, with train/val/test order breaking exact ties.
        order = sorted(range(3), key=lambda i: (-(quotas[i] - counts[i]), i))
        for index in order[: len(cases) - sum(counts)]:
            counts[index] += 1
        start = 0
        for split, count in zip(SPLITS, counts):
            for case in cases[start : start + count]:
                result[case] = split
            start += count
    return result


def _csv_rows(source: Path) -> list[dict]:
    with (source / "bus_data.csv").open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"ID", "Case", "Pathology", "Width", "Height"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("bus_data.csv lacks required columns")
        rows = []
        seen = set()
        for entry in reader:
            identifier = _identifier(entry["ID"], "ID")
            if not identifier.startswith("bus_") or len(identifier) <= 4:
                raise ValueError(f"Invalid BUSBRA ID: {identifier}")
            if identifier in seen:
                raise ValueError(f"Duplicate ID: {identifier}")
            seen.add(identifier)
            width = _positive_int(int(entry["Width"]), "CSV Width")
            height = _positive_int(int(entry["Height"]), "CSV Height")
            rows.append(
                {
                    "id": identifier,
                    "case": _identifier(entry["Case"], "Case"),
                    "pathology": _identifier(entry["Pathology"], "Pathology"),
                    "image": f"Images/{identifier}.png",
                    "mask": f"Masks/mask_{identifier[4:]}.png",
                    "csv_width": width,
                    "csv_height": height,
                }
            )
    if len(rows) != OFFICIAL_IMAGE_COUNT:
        raise ValueError(f"Expected {OFFICIAL_IMAGE_COUNT} CSV rows, got {len(rows)}")
    return rows


def _inventory(source: Path, rows: list[dict]) -> list[str]:
    expected = _METADATA_FILES | {row[key] for row in rows for key in ("image", "mask")}
    actual = set()
    for directory, dirs, files in os.walk(source, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError(f"Symlinks are forbidden: {path}")
        for name in files:
            if name != ".DS_Store":
                path = Path(directory) / name
                if not path.is_file():
                    raise ValueError(f"Not a regular file: {path}")
                actual.add(path.relative_to(source).as_posix())
    if actual != expected:
        raise ValueError(
            f"Unexpected source inventory; missing={sorted(expected - actual)}, "
            f"extra={sorted(actual - expected)}"
        )
    return sorted(expected)


def prepare_data(
    source: Path,
    destination: Path,
    output_manifest: Path,
    split_seed: int = 42,
) -> dict:
    """Copy the complete official directory, verify all bytes, then publish a manifest.

    All 1,875 image/mask pairs and four ancillary files are required. .DS_Store
    is ignored. Existing output paths are never overwritten. Source archive
    authentication is a separate provenance audit; this function verifies each
    local source-to-copy SHA-256, not the archive's authenticity.
    """
    source, destination, output_manifest = map(
        _absolute, (source, destination, output_manifest)
    )
    if not source.is_dir():
        raise ValueError(f"Source is not a directory: {source}")
    if destination.exists() or output_manifest.exists():
        raise FileExistsError("Destination and output manifest must both be new")
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Source and destination must be disjoint")
    if output_manifest.is_relative_to(source):
        raise ValueError("The source must remain unchanged")
    if type(split_seed) is not int:
        raise ValueError("split_seed must be an integer")
    # Validate names and symlinks before reading even the CSV.
    _file(source, "bus_data.csv")
    rows = _csv_rows(source)
    inventory = _inventory(source, rows)
    if (
        destination.is_relative_to(output_manifest)
        or output_manifest in (destination / "Images", destination / "Masks")
        or (
            output_manifest.is_relative_to(destination)
            and output_manifest.relative_to(destination).as_posix() in inventory
        )
    ):
        raise ValueError("Manifest conflicts with copied dataset files")
    assignments = _case_splits(rows, split_seed)
    destination.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for relative in inventory:
        original, copied = (
            _file(source, relative),
            _file(destination, relative, must_exist=False),
        )
        copied.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with original.open("rb") as reader, copied.open("xb") as writer:
            for chunk in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(chunk)
                writer.write(chunk)
        shutil.copystat(original, copied, follow_symlinks=False)
        hashes[relative] = digest.hexdigest()
        if (
            manifest_sha256(original) != hashes[relative]
            or manifest_sha256(copied) != hashes[relative]
        ):
            raise ValueError(f"Copy SHA-256 mismatch: {relative}")
    pixels: dict[str, str] = {}
    for row in rows:
        row["split"] = assignments[row["case"]]
        image, _ = _pair(destination, row)
        row["height"], row["width"] = map(int, image.shape)
        row["metadata_dimension_override"] = (
            row["width"] != row["csv_width"] or row["height"] != row["csv_height"]
        )
        row["image_sha256"], row["mask_sha256"] = (
            hashes[row["image"]],
            hashes[row["mask"]],
        )
        key = _pixel_key(image)
        if key in pixels and pixels[key] != row["split"]:
            raise ValueError(f"Exact grayscale duplicate crosses splits: {row['id']}")
        pixels[key] = row["split"]
    manifest = {
        "schema_version": 1,
        "source": OFFICIAL_SOURCE,
        "dataset_root": str(destination),
        "split_seed": split_seed,
        "split_unit": "Case",
        "patient_identity_independently_verified": False,
        "rows": rows,
        "split_counts": {
            split: sum(row["split"] == split for row in rows) for split in SPLITS
        },
    }
    _validate_manifest(manifest, verify_files=False)
    serialized = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    output_manifest.parent.mkdir(parents=True, exist_ok=True)
    _absolute(output_manifest)  # Reject symlinks introduced into output parents.
    with output_manifest.open("x", encoding="utf-8") as handle:
        handle.write(serialized)
    return manifest


def _validate_manifest(manifest: dict, *, verify_files: bool) -> Path:
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
    ):
        raise ValueError("Unsupported manifest schema_version")
    if (
        manifest.get("split_unit") != "Case"
        or manifest.get("patient_identity_independently_verified") is not False
    ):
        raise ValueError(
            "Manifest must record Case grouping without verified patient identity"
        )
    if type(manifest.get("split_seed")) is not int:
        raise ValueError("Manifest split_seed must be an integer")
    if not isinstance(manifest.get("source"), str) or not manifest["source"]:
        raise ValueError("Manifest source is required")
    root_value = manifest.get("dataset_root")
    if not isinstance(root_value, str) or not Path(root_value).is_absolute():
        raise ValueError("dataset_root must be absolute")
    root = _absolute(Path(root_value))
    if not root.is_dir():
        raise ValueError("dataset_root must be a directory")
    rows = manifest.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Manifest rows must be a nonempty list")
    ids, cases, pixels = set(), {}, {}
    counts = dict.fromkeys(SPLITS, 0)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Manifest row must be an object")
        identifier = _identifier(row.get("id"), "ID")
        if identifier in ids:
            raise ValueError(f"Duplicate ID: {identifier}")
        ids.add(identifier)
        case = _identifier(row.get("case"), "Case")
        pathology = _identifier(row.get("pathology"), "Pathology")
        split = row.get("split")
        if split not in SPLITS:
            raise ValueError(f"Invalid split: {split}")
        if case in cases and cases[case] != (split, pathology):
            raise ValueError(f"Case crosses splits or Pathology values: {case}")
        cases[case] = split, pathology
        counts[split] += 1
        for name in ("width", "height", "csv_width", "csv_height"):
            _positive_int(row.get(name), name)
        override = (
            row["width"] != row["csv_width"] or row["height"] != row["csv_height"]
        )
        if (
            type(row.get("metadata_dimension_override")) is not bool
            or row["metadata_dimension_override"] != override
        ):
            raise ValueError(f"Inconsistent metadata dimension override: {identifier}")
        for key in ("image", "mask"):
            path = _file(root, row.get(key), must_exist=verify_files)
            digest = row.get(f"{key}_sha256")
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
            ):
                raise ValueError(f"Invalid {key} SHA-256: {identifier}")
            if verify_files and manifest_sha256(path) != digest:
                raise ValueError(f"SHA-256 mismatch: {path}")
        if verify_files:
            image, _ = _pair(root, row)
            if image.shape != (row["height"], row["width"]):
                raise ValueError(f"Manifest dimensions disagree with PNG: {identifier}")
            key = _pixel_key(image)
            if key in pixels and pixels[key] != split:
                raise ValueError(
                    f"Exact grayscale duplicate crosses splits: {identifier}"
                )
            pixels[key] = split
    if manifest.get("split_counts") != counts or any(
        type(v) is not int for v in manifest["split_counts"].values()
    ):
        raise ValueError("Manifest split_counts disagree with rows")
    return root


def load_manifest(path: Path, verify_files: bool = True) -> dict:
    """Validate a schema-v1 manifest; small synthetic manifests are supported.

    Disabling file verification skips hashes and pixel decoding, not schema,
    Case/split isolation, path anchoring, or symlink checks.
    """
    with _absolute(path).open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    _validate_manifest(manifest, verify_files=verify_files)
    return manifest


def read_original(manifest: dict, row: dict) -> tuple[np.ndarray, np.ndarray]:
    """Read original HW grayscale float32 [0,1] and binary uint8 mask."""
    image, mask = _pair(_absolute(Path(manifest["dataset_root"])), row)
    return image.astype(np.float32) / np.float32(255.0), mask


def _raster(array: np.ndarray) -> np.ndarray:
    array = np.asarray(array, dtype=np.float32)
    if array.ndim != 2 or min(array.shape) == 0 or not np.isfinite(array).all():
        raise ValueError("Expected a finite, nonempty two-dimensional raster")
    return array


def _dimensions(height: int, width: int | None) -> tuple[int, int]:
    return _positive_int(height if width is None else width, "width"), _positive_int(
        height, "height"
    )


def preprocess_image(
    grayscale: np.ndarray, height: int = 256, width: int | None = None
) -> np.ndarray:
    """Float32 Pillow bilinear stretch, normalized [-1,1], returning 1xHxW."""
    array = _raster(grayscale)
    if array.min() < 0 or array.max() > 1:
        raise ValueError("Grayscale must be in [0,1]")
    resized = Image.fromarray(array).resize(
        _dimensions(height, width), Image.Resampling.BILINEAR
    )
    normalized = (np.asarray(resized, dtype=np.float32) - 0.5) / 0.5
    return np.ascontiguousarray(normalized[None])


def resize_mask(
    mask: np.ndarray, height: int = 256, width: int | None = None
) -> np.ndarray:
    """Nearest-neighbor stretch of a binary mask, returning uint8 HxW."""
    binary = (_raster(mask) > 0).astype(np.uint8)
    resized = Image.fromarray(binary).resize(
        _dimensions(height, width), Image.Resampling.NEAREST
    )
    return np.asarray(resized, dtype=np.uint8).copy()


def restore_probability(map2d: np.ndarray, height: int, width: int) -> np.ndarray:
    """Restore a float probability raster without 8-bit quantization."""
    array = _raster(map2d)
    resized = Image.fromarray(array).resize(
        _dimensions(height, width), Image.Resampling.BILINEAR
    )
    return np.clip(np.asarray(resized, dtype=np.float32), 0.0, 1.0).copy()


class SegmentationDataset(Dataset):
    """One explicitly selected split; test rows are never included implicitly.

    Explicit IDs retain caller order and must belong to this split. Augmentation
    is train-only and stateless across workers: flips depend on seed/epoch/ID,
    never access order or Python's process-randomized hash().
    """

    def __init__(
        self,
        manifest: dict,
        split: str,
        size: int = 256,
        seed: int = 42,
        augment: bool = False,
        ids: list[str] | None = None,
    ):
        _validate_manifest(manifest, verify_files=False)
        if split not in SPLITS:
            raise ValueError(f"Invalid split: {split}")
        self.size = _positive_int(size, "size")
        if type(seed) is not int:
            raise ValueError("seed must be an integer")
        self.manifest, self.split, self.seed = manifest, split, seed
        self.augment, self.epoch = bool(augment and split == "train"), 0
        available = {
            row["id"]: row for row in manifest["rows"] if row["split"] == split
        }
        selected = list(available) if ids is None else list(ids)
        if len(selected) != len(set(selected)) or any(
            identifier not in available for identifier in selected
        ):
            raise ValueError(
                "Explicit IDs must be unique and restricted to the selected split"
            )
        self.ids = selected
        self.rows = [available[identifier] for identifier in selected]
        self._by_id = {row["id"]: row for row in self.rows}

    def __len__(self) -> int:
        return len(self.rows)

    def set_epoch(self, epoch: int) -> None:
        if type(epoch) is not int or epoch < 0:
            raise ValueError("epoch must be a nonnegative integer")
        self.epoch = epoch

    def original_pair(self, identifier: str) -> tuple[np.ndarray, np.ndarray]:
        if identifier not in self._by_id:
            raise ValueError("ID is not in this dataset selection")
        return read_original(self.manifest, self._by_id[identifier])

    def __getitem__(self, index: int) -> dict:
        row = self.rows[index]
        image, mask = self.original_pair(row["id"])
        image = preprocess_image(image, self.size)
        mask = resize_mask(mask, self.size)[None].astype(np.float32)
        if self.augment:
            key = json.dumps(
                [self.seed, self.epoch, row["id"]], separators=(",", ":")
            ).encode()
            bits = hashlib.sha256(key).digest()[0]
            for bit, axis in ((1, 2), (2, 1)):
                if bits & bit:
                    image, mask = np.flip(image, axis), np.flip(mask, axis)
        return {
            "image": torch.from_numpy(image.copy()),
            "mask": torch.from_numpy(mask.copy()),
            "id": row["id"],
        }
