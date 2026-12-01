"""Small offline fixtures: no official data, downloading, training, or test scoring."""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import torch
from moe_unet_research import data
from PIL import Image


@pytest.fixture
def source(tmp_path, monkeypatch):
    # prepare_data remains strict for the official 1,875 pairs in normal use.
    monkeypatch.setattr(data, "OFFICIAL_IMAGE_COUNT", 40)
    root = tmp_path / "source"
    (root / "Images").mkdir(parents=True)
    (root / "Masks").mkdir()
    rows = []
    for index in range(40):
        identifier = f"bus_{index:04d}"
        mask = np.zeros((7, 9), dtype=np.uint8)
        mask[1:4, 2:6] = 255
        mask[3:6, 4:7] = 255
        image = np.where(mask, 180 + index, 20 + index).astype(np.uint8)
        Image.fromarray(image).save(root / "Images" / f"{identifier}.png")
        Image.fromarray(mask).save(root / "Masks" / f"mask_{identifier[4:]}.png")
        rows.append(
            {
                "ID": identifier,
                "Case": str(index // 2),
                "Pathology": "benign" if index < 20 else "malignant",
                "Width": 9,
                "Height": 8 if index == 0 else 7,
            }
        )
    with (root / "bus_data.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for name in ("5-fold-cv.csv", "10-fold-cv.csv", "LICENSE.txt"):
        (root / name).write_bytes(b"kept unchanged\r\nvalid_1,Case-leaking-fold\r\n")
    (root / ".DS_Store").write_bytes(b"ignored")
    (root / "Images" / ".DS_Store").write_bytes(b"also ignored")
    return root


@pytest.fixture
def prepared(source, tmp_path):
    path = tmp_path / "manifest.json"
    manifest = data.prepare_data(source, tmp_path / "copy", path)
    return manifest, path


def _write(path, manifest):
    path.write_text(json.dumps(manifest))
    return path


def test_prepare_copies_every_file_and_retains_dimension_overrides(source, tmp_path):
    before = {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    path = tmp_path / "manifest.json"
    manifest = data.prepare_data(source, tmp_path / "copy", path)
    assert data.load_manifest(path) == manifest
    assert manifest["schema_version"] == 1
    assert manifest["source"] == "https://zenodo.org/records/8231412"
    assert manifest["split_unit"] == "Case"
    assert manifest["split_seed"] == 42
    assert manifest["patient_identity_independently_verified"] is False
    root = Path(manifest["dataset_root"])
    assert root.is_absolute()
    copied = [p for p in root.rglob("*") if p.is_file()]
    assert len(copied) == 84
    for relative, original in before.items():
        assert (source / relative).read_bytes() == original
        if relative.name != ".DS_Store":
            assert (root / relative).read_bytes() == original
    for row in manifest["rows"]:
        assert row["width"] == row["csv_width"] == 9
        assert row["height"] == 7
        assert row["metadata_dimension_override"] == (row["id"] == "bus_0000")
        assert row["csv_height"] == (8 if row["id"] == "bus_0000" else 7)
        for key in ("image", "mask"):
            assert (
                hashlib.sha256((root / row[key]).read_bytes()).hexdigest()
                == row[f"{key}_sha256"]
            )
    assert data.manifest_sha256(path) == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("seed", [0, 1, 2, 7, 42, 123, 2**40])
def test_grouped_stratified_reproducible_for_every_seed(source, tmp_path, seed):
    first = data.prepare_data(source, tmp_path / "a", tmp_path / "a.json", seed)
    second = data.prepare_data(source, tmp_path / "b", tmp_path / "b.json", seed)
    assert [(r["id"], r["split"]) for r in first["rows"]] == [
        (r["id"], r["split"]) for r in second["rows"]
    ]
    assert first["split_counts"] == {"train": 28, "val": 8, "test": 4}
    for pathology in ("benign", "malignant"):
        cases = {
            r["case"]: r["split"] for r in first["rows"] if r["pathology"] == pathology
        }
        assert {s: list(cases.values()).count(s) for s in data.SPLITS} == {
            "train": 7,
            "val": 2,
            "test": 1,
        }
    for case in {r["case"] for r in first["rows"]}:
        assert len({r["split"] for r in first["rows"] if r["case"] == case}) == 1


def test_different_seeds_can_change_assignments(source, tmp_path):
    a = data.prepare_data(source, tmp_path / "a", tmp_path / "a.json", 42)
    b = data.prepare_data(source, tmp_path / "b", tmp_path / "b.json", 43)
    assert [r["split"] for r in a["rows"]] != [r["split"] for r in b["rows"]]


@pytest.mark.parametrize("existing", ["destination", "manifest"])
def test_prepare_never_overwrites(source, tmp_path, existing):
    destination, path = tmp_path / "copy", tmp_path / "manifest.json"
    if existing == "destination":
        destination.mkdir()
        (destination / "sentinel").write_text("preserved")
    else:
        path.write_text("preserved")
    with pytest.raises(FileExistsError):
        data.prepare_data(source, destination, path)
    if existing == "manifest":
        assert path.read_text() == "preserved"
        assert not destination.exists()
    else:
        assert (destination / "sentinel").read_text() == "preserved"
        assert not path.exists()


@pytest.mark.parametrize(
    "problem", ["missing", "extra", "bad_count", "unsafe_id", "mixed_case_pathology"]
)
def test_bad_source_inventory_and_metadata_refused(
    source, tmp_path, monkeypatch, problem
):
    if problem == "missing":
        (source / "LICENSE.txt").unlink()
    elif problem == "extra":
        (source / "unexpected.txt").write_text("no")
    elif problem == "bad_count":
        monkeypatch.setattr(data, "OFFICIAL_IMAGE_COUNT", 1875)
    elif problem == "unsafe_id":
        path = source / "bus_data.csv"
        path.write_text(path.read_text().replace("bus_0000", "../bus_0000"))
    else:
        path = source / "bus_data.csv"
        path.write_text(
            path.read_text().replace("bus_0001,0,benign", "bus_0001,0,malignant")
        )
    with pytest.raises(ValueError):
        data.prepare_data(source, tmp_path / "copy", tmp_path / "manifest.json")
    assert not (tmp_path / "manifest.json").exists()


@pytest.mark.parametrize(
    "problem",
    [
        "corrupt",
        "not_png",
        "multiframe",
        "nonbinary",
        "wide_integer_mask",
        "dimension_mismatch",
    ],
)
def test_invalid_rasters_never_publish_manifest(source, tmp_path, problem):
    image = source / "Images" / "bus_0000.png"
    mask = source / "Masks" / "mask_0000.png"
    if problem == "corrupt":
        image.write_bytes(image.read_bytes()[:40])
    elif problem == "not_png":
        Image.new("L", (9, 7)).save(image, format="JPEG")
    elif problem == "multiframe":
        Image.new("L", (9, 7)).save(
            image, save_all=True, append_images=[Image.new("L", (9, 7), 255)]
        )
    elif problem == "nonbinary":
        Image.new("L", (9, 7), 128).save(mask)
    elif problem == "wide_integer_mask":
        Image.fromarray(np.full((7, 9), 257, dtype=np.uint16)).save(mask)
    else:
        Image.new("L", (8, 7)).save(mask)
    with pytest.raises((ValueError, OSError, SyntaxError)):
        data.prepare_data(source, tmp_path / "copy", tmp_path / "manifest.json")
    assert not (tmp_path / "manifest.json").exists()


def test_pixel_duplicates_across_splits_refused_even_with_different_png_bytes(
    source, prepared, tmp_path
):
    manifest, _ = prepared
    train = next(r for r in manifest["rows"] if r["split"] == "train")
    val = next(r for r in manifest["rows"] if r["split"] == "val")
    with Image.open(source / train["image"]) as image:
        image.save(source / val["image"], compress_level=0)
    assert (source / val["image"]).read_bytes() != (
        source / train["image"]
    ).read_bytes()
    with pytest.raises(ValueError, match="duplicate crosses splits"):
        data.prepare_data(source, tmp_path / "copy2", tmp_path / "second.json")
    assert not (tmp_path / "second.json").exists()


def test_copy_hash_mismatch_never_publishes_manifest(source, tmp_path, monkeypatch):
    original = data.manifest_sha256

    def bad_copy_hash(path):
        return (
            "0" * 64 if Path(path).is_relative_to(tmp_path / "copy") else original(path)
        )

    monkeypatch.setattr(data, "manifest_sha256", bad_copy_hash)
    with pytest.raises(ValueError, match="Copy SHA-256 mismatch"):
        data.prepare_data(source, tmp_path / "copy", tmp_path / "manifest.json")
    assert not (tmp_path / "manifest.json").exists()


@pytest.mark.parametrize(
    "target",
    ["file", "directory", "ignored", "source", "destination_parent", "manifest_parent"],
)
def test_symlinks_refused(source, tmp_path, target):
    destination, path = tmp_path / "copy", tmp_path / "manifest.json"
    if target == "file":
        image = source / "Images" / "bus_0000.png"
        actual = tmp_path / "actual.png"
        shutil.move(image, actual)
        image.symlink_to(actual)
    elif target == "directory":
        shutil.move(source / "Masks", tmp_path / "actual_masks")
        (source / "Masks").symlink_to(
            tmp_path / "actual_masks", target_is_directory=True
        )
    elif target == "ignored":
        (source / ".DS_Store").unlink()
        (source / ".DS_Store").symlink_to(tmp_path / "nonexistent")
    elif target == "source":
        link = tmp_path / "source_link"
        link.symlink_to(source, target_is_directory=True)
        source = link
    else:
        (tmp_path / "parent").mkdir()
        (tmp_path / "link").symlink_to(tmp_path / "parent", target_is_directory=True)
        if target == "destination_parent":
            destination = tmp_path / "link" / "copy"
        else:
            path = tmp_path / "link" / "manifest.json"
    with pytest.raises(ValueError, match="Symlinks"):
        data.prepare_data(source, destination, path)
    assert not path.exists()


@pytest.mark.parametrize(
    "location",
    [
        "inside_source",
        "source_ancestor",
        "manifest_in_source",
        "parent_traversal",
        "manifest_copy_conflict",
    ],
)
def test_unsafe_output_placement(source, tmp_path, location):
    destination, path = tmp_path / "copy", tmp_path / "manifest.json"
    if location == "inside_source":
        destination = source / "nested"
    elif location == "source_ancestor":
        destination = source.parent
    elif location == "manifest_in_source":
        path = source / "manifest.json"
    elif location == "parent_traversal":
        destination = tmp_path / "x" / ".." / "copy"
    else:
        path = destination / "bus_data.csv"
    with pytest.raises((ValueError, FileExistsError)):
        data.prepare_data(source, destination, path)
    assert not path.exists()


def test_manifest_can_be_inside_new_destination(source, tmp_path):
    path = tmp_path / "copy" / "manifest.json"
    manifest = data.prepare_data(source, path.parent, path)
    assert data.load_manifest(path) == manifest


@pytest.mark.parametrize(
    "unsafe",
    [
        "../escape.png",
        "/tmp/escape.png",
        "Images/../escape.png",
        "Images\\escape.png",
        "C:/escape.png",
        "Images//escape.png",
        "./escape.png",
    ],
)
def test_load_rejects_unsafe_paths_even_without_hash_verification(prepared, unsafe):
    manifest, path = prepared
    manifest["rows"][0]["image"] = unsafe
    _write(path, manifest)
    with pytest.raises(ValueError):
        data.load_manifest(path, verify_files=False)


@pytest.mark.parametrize(
    "problem",
    [
        "version",
        "bool_version",
        "relative_root",
        "duplicate_id",
        "crossing_case",
        "bad_split",
        "bad_hash",
        "bad_dimension",
        "bad_override",
        "bad_counts",
        "verified_patient",
    ],
)
def test_load_schema_and_case_validation(prepared, problem):
    manifest, path = prepared
    row = manifest["rows"][0]
    if problem == "version":
        manifest["schema_version"] = 2
    elif problem == "bool_version":
        manifest["schema_version"] = True
    elif problem == "relative_root":
        manifest["dataset_root"] = "copy"
    elif problem == "duplicate_id":
        manifest["rows"][1]["id"] = row["id"]
    elif problem == "crossing_case":
        other = manifest["rows"][1]
        other["split"] = next(s for s in data.SPLITS if s != row["split"])
    elif problem == "bad_split":
        row["split"] = "pilot"
    elif problem == "bad_hash":
        row["image_sha256"] = "not-a-hash"
    elif problem == "bad_dimension":
        row["width"] = True
    elif problem == "bad_override":
        row["metadata_dimension_override"] = False
    elif problem == "bad_counts":
        manifest["split_counts"]["train"] += 1
    else:
        manifest["patient_identity_independently_verified"] = True
    _write(path, manifest)
    with pytest.raises(ValueError):
        data.load_manifest(path, verify_files=False)


def test_load_rejects_tamper_but_can_explicitly_skip_hashes(prepared):
    manifest, path = prepared
    image = Path(manifest["dataset_root"]) / manifest["rows"][0]["image"]
    with image.open("ab") as handle:
        handle.write(b"tamper")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        data.load_manifest(path)
    assert data.load_manifest(path, verify_files=False) == manifest


def test_load_rejects_symlink_with_or_without_verification(prepared, tmp_path):
    manifest, path = prepared
    image = Path(manifest["dataset_root"]) / manifest["rows"][0]["image"]
    original = tmp_path / "original.png"
    shutil.move(image, original)
    image.symlink_to(original)
    for verify in (True, False):
        with pytest.raises(ValueError, match="Symlinks"):
            data.load_manifest(path, verify_files=verify)


def test_loader_accepts_small_synthetic_dataset_without_official_counts(prepared):
    manifest, path = prepared
    manifest["rows"] = manifest["rows"][:2]
    manifest["split_counts"] = {
        s: sum(r["split"] == s for r in manifest["rows"]) for s in data.SPLITS
    }
    assert data.load_manifest(_write(path, manifest)) == manifest


def test_dataset_shapes_dtypes_originals_and_split_isolation(prepared):
    manifest, _ = prepared
    dataset = data.SegmentationDataset(manifest, "train", size=13)
    assert len(dataset) == manifest["split_counts"]["train"]
    for index in range(len(dataset)):
        sample = dataset[index]
        assert set(sample) == {"image", "mask", "id"}
        assert sample["image"].shape == sample["mask"].shape == (1, 13, 13)
        assert sample["image"].dtype == sample["mask"].dtype == torch.float32
        assert -1 <= sample["image"].min() <= sample["image"].max() <= 1
        assert set(sample["mask"].unique().tolist()) <= {0.0, 1.0}
        image, mask = dataset.original_pair(sample["id"])
        assert image.shape == mask.shape == (7, 9)
        assert image.dtype == np.float32 and mask.dtype == np.uint8
        assert 0 <= image.min() <= image.max() <= 1
        assert np.array_equal(image > 0.5, mask > 0)
    forbidden = next(r["id"] for r in manifest["rows"] if r["split"] == "test")
    with pytest.raises(ValueError):
        dataset.original_pair(forbidden)


def test_explicit_ids_are_unique_ordered_and_split_restricted(prepared):
    manifest, _ = prepared
    ids = [r["id"] for r in manifest["rows"] if r["split"] == "train"][-2:][::-1]
    dataset = data.SegmentationDataset(manifest, "train", ids=ids)
    assert [dataset[i]["id"] for i in range(len(dataset))] == ids
    assert len(data.SegmentationDataset(manifest, "train", ids=[])) == 0
    for invalid in (
        [ids[0], ids[0]],
        ["missing"],
        [next(r["id"] for r in manifest["rows"] if r["split"] == "val")],
    ):
        with pytest.raises(ValueError, match="selected split"):
            data.SegmentationDataset(manifest, "train", ids=invalid)
    with pytest.raises(ValueError):
        dataset.original_pair(
            next(
                r["id"]
                for r in manifest["rows"]
                if r["split"] == "train" and r["id"] not in ids
            )
        )


def test_train_augmentation_paired_reproducible_and_epoch_sensitive(prepared):
    manifest, _ = prepared
    dataset = data.SegmentationDataset(manifest, "train", size=9, augment=True, seed=71)
    other = data.SegmentationDataset(
        copy.deepcopy(manifest), "train", size=9, augment=True, seed=71
    )
    plain = data.SegmentationDataset(manifest, "train", size=9)
    observed = set()
    seed_observed = set()
    for epoch in range(10):
        dataset.set_epoch(epoch)
        other.set_epoch(epoch)
        sample = dataset[0]
        other[len(other) - 1]  # Access order does not affect augmentation.
        repeat = other[0]
        assert torch.equal(sample["image"], repeat["image"])
        assert torch.equal(sample["mask"], repeat["mask"])
        assert torch.equal(sample["image"], dataset[0]["image"])
        # Both tensors must undergo exactly the same flips.
        original = plain[0]
        candidates = []
        for axes in ((), (1,), (2,), (1, 2)):
            image = torch.flip(original["image"], axes)
            mask = torch.flip(original["mask"], axes)
            candidates.append(
                torch.equal(image, sample["image"])
                and torch.equal(mask, sample["mask"])
            )
        assert any(candidates)
        observed.add(sample["mask"].numpy().tobytes())
        seed_observed.add(
            data.SegmentationDataset(
                manifest, "train", size=9, augment=True, seed=epoch
            )[0]["mask"]
            .numpy()
            .tobytes()
        )
    assert len(observed) > 1 and len(seed_observed) > 1


@pytest.mark.parametrize("split", ["val", "test"])
def test_validation_and_test_never_augment_even_if_requested(prepared, split):
    manifest, _ = prepared
    dataset = data.SegmentationDataset(manifest, split, augment=True)
    plain = data.SegmentationDataset(manifest, split)
    for epoch in (0, 1, 99):
        dataset.set_epoch(epoch)
        assert torch.equal(dataset[0]["image"], plain[0]["image"])
        assert torch.equal(dataset[0]["mask"], plain[0]["mask"])


def test_preprocessing_matches_float_pillow_baseline_without_quantization():
    grayscale = np.array([[0.0, 0.1234567], [0.9876543, 1.0]], dtype=np.float32)
    actual = data.preprocess_image(grayscale, 5, 7)
    expected = (
        np.asarray(
            Image.fromarray(grayscale).resize((7, 5), Image.Resampling.BILINEAR),
            dtype=np.float32,
        )
        - 0.5
    ) / 0.5
    np.testing.assert_array_equal(actual, expected[None])
    assert actual.dtype == np.float32 and actual.flags.c_contiguous
    mask = data.resize_mask(np.array([[0, 1], [1, 0]], dtype=np.uint8), 5, 7)
    assert mask.shape == (5, 7) and mask.dtype == np.uint8
    assert set(np.unique(mask)) == {0, 1}
    restored = data.restore_probability(grayscale, 11, 13)
    expected_restore = np.asarray(
        Image.fromarray(grayscale).resize((13, 11), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )
    np.testing.assert_array_equal(restored, expected_restore)
    assert restored.dtype == np.float32
    assert np.any(np.abs(restored * 255 - np.round(restored * 255)) > 1e-3)
    clipped = data.restore_probability(np.array([[-1, 2]], dtype=np.float32), 1, 2)
    np.testing.assert_array_equal(clipped, [[0, 1]])


@pytest.mark.parametrize(
    "array",
    [np.zeros((0, 2)), np.zeros((2, 2, 1)), np.array([[np.nan]]), np.array([[np.inf]])],
)
def test_preprocessing_rejects_invalid_rasters(array):
    for transform in (data.preprocess_image, data.resize_mask):
        with pytest.raises(ValueError):
            transform(array)
    with pytest.raises(ValueError):
        data.restore_probability(array, 3, 3)


def test_invalid_dataset_parameters(prepared):
    manifest, _ = prepared
    for kwargs in ({"size": 0}, {"size": True}, {"seed": "42"}, {"split": "pilot"}):
        with pytest.raises(ValueError):
            data.SegmentationDataset(manifest, **({"split": "train"} | kwargs))
    dataset = data.SegmentationDataset(manifest, "train")
    for epoch in (-1, True, 1.5):
        with pytest.raises(ValueError):
            dataset.set_epoch(epoch)
