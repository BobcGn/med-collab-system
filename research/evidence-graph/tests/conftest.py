"""Shared fixtures: a tiny synthetic repository that exercises every importer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

BUNDLE_MANIFEST = {
    "schema_version": 1,
    "architecture": "unet2d_v1",
    "intended_use": "research",
    "model_config": {
        "in_channels": 1,
        "output_classes": 1,
        "base_channels": 32,
        "input_height": 256,
        "input_width": 256,
        "supported_image_types": ["ULTRASOUND"],
    },
    "preprocessing": {"name": "grayscale_minus1_plus1_v1"},
    "threshold": 0.5,
    "weights": {"file": "weights-test.pt", "sha256": "0" * 64},
    "training": {
        "manifest_path": "/tmp/dataset.json",
        "manifest_sha256": "1" * 64,
        "dataset_sha256": "2" * 64,
        "source": {
            "url": "https://example.invalid",
            "license": "CC0",
            "verification": "user-confirmed",
        },
        "patient_independence_verified": False,
        "split_ids": {"train": ["a", "b"], "val": ["c"], "test": ["d"]},
        "split_counts": {"train": 2, "val": 1, "test": 1},
        "seed": 42,
        "epoch": 6,
        "device": "mps",
        "precision": "fp32",
        "validation_metrics": {"dice": 0.65},
    },
}


@pytest.fixture
def synthetic_repo(tmp_path: Path) -> Path:
    """Create the minimal file set every importer expects."""

    def write(relative: str, content: str) -> None:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    write(
        "segmentation-service/var/coursework/augmented/best_model/manifest.json",
        json.dumps(BUNDLE_MANIFEST),
    )
    write("segmentation-service/var/coursework/augmented/best_model/weights-test.pt", "weights")
    write(
        "segmentation-service/var/coursework/curated-v1/curation.json",
        json.dumps(
            {
                "curated_images": 4,
                "excluded_ids": ["benign/x"],
                "patient_independence_verified": False,
            }
        ),
    )
    write(
        "segmentation-service/var/coursework/validation-selection.json",
        json.dumps({"selected_run": "augmented", "min_region_pixels": 1024}),
    )
    write(
        "segmentation-service/var/coursework/results/summary.json",
        json.dumps(
            {
                "rows": [
                    {
                        "method": "UNet + augmentation + BFS",
                        "images": 4,
                        "macro_dice": 0.65,
                        "macro_iou": 0.56,
                        "empty_gt_false_positives": 6,
                        "empty_gt_false_positive_rate": 0.3,
                    }
                ]
            }
        ),
    )
    write(
        ".data/moe-unet/prepared-busbra/preparation-summary.json",
        json.dumps(
            {
                "manifest_sha256": "3" * 64,
                "split_seed": 42,
                "split_unit": "Case",
                "counts": {
                    "train": {"images": 8, "cases": 4},
                    "val": {"images": 2, "cases": 1},
                    "test": {"images": 2, "cases": 1},
                },
            }
        ),
    )
    write(
        ".data/moe-unet/runs/busbra-controlled-v1/frozen-protocol.json",
        json.dumps({"source_sha256": "4" * 64, "manifest_sha256": "3" * 64}),
    )
    write(
        ".data/moe-unet/runs/busbra-controlled-v1/sealed-evaluation-complete.json",
        json.dumps({"selection_sha256": "5" * 64}),
    )
    run = {
        "experiment": "E3",
        "seed": 42,
        "best_epoch": 29,
        "trained_epochs": 30,
        "training": {"best_val_raw_macro_dice": 0.87},
        "test": {
            "variants": {
                "raw": {
                    "image_count": 2,
                    "macro_dice": 0.87,
                    "macro_iou": 0.79,
                    "macro_precision": 0.87,
                    "macro_recall": 0.9,
                    "macro_hd95_px": 19.0,
                }
            }
        },
    }
    write(
        ".data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/report/summary.json",
        json.dumps({"runs": [run]}),
    )
    write(
        ".data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/report/report.md",
        "# Frozen evaluation\n",
    )
    write(
        ".data/moe-unet/runs/busbra-controlled-v1/mechanism-intervention-v1/report/"
        "tables/segmentation-fixed-three-seed.csv",
        "experiment,intervention,variant\nE3,I0,raw\n",
    )
    write(
        "BUSBRA/bus_data.csv",
        "ID,Case,Pathology\nbus_1-l,1,benign\nbus_1-r,1,benign\nbus_2-l,2,malignant\n",
    )
    write("BUSBRA/5-fold-cv.csv", "ID,fold\nbus_1-l,1\n")
    write(
        "docs/hospital-ai-boundary-policy.md",
        "# 医院 AI 边界\n\n"
        "## 1. 目标\n\n- 只允许结构化分析\n\n"
        "## 2. 角色边界\n\n### 2.4 课程科研结果与报告\n\n"
        "- 课程模型包必须明确为 research\n- 不得升级为临床正式报告\n\n"
        "## 4. 策略图的强制规则\n\n### 4.4 失败阶段\n\n"
        "- 只允许返回失败说明或人工复核提示\n",
    )
    write(
        "segmentation-service/API.md",
        "## 1. 地址与路由\n\n"
        "| GET | `/health` | 无 | health |\n"
        "| POST | `/api/v1/segment` | req | resp |\n"
        "| POST | `/api/v1/segment/batch` | req | resp |\n"
        "| GET | `/api/v1/models/current` | 无 | info |\n\n"
        "`POST /api/v1/research/segment`缺省关闭，要求内部 token。\n",
    )
    write(
        "research/moe-unet/report/claims.md",
        "# 结论\n\n"
        "| ID | 结论 | 证据文件 | 位置 | 限制 |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| C1 | 测试结论：矩阵可解析 | `claims.md` | 表 1 | 无 |\n"
        "| C2 | 引用运行汇总 | `summary.json` | 表 2 | 无 |\n",
    )
    write(
        "research/moe-unet/report/course-report-zh.md",
        "# 报告\n\n## 参考文献\n\n"
        "1. Ronneberger O. U-Net. *MICCAI*, 2015. arXiv:1505.04597.\n"
        "2. Gómez-Flores W. BUS-BRA. *Medical Physics*, 2024. DOI: 10.1002/mp.16812.\n",
    )
    write(
        ".data/evidence-graph/research-results.json",
        json.dumps(
            [
                {
                    "id": "res-1",
                    "status": "completed",
                    "createdAt": "2026-12-01T00:00:00Z",
                    "originalWidth": 256,
                    "originalHeight": 256,
                    "sourceImageSha256": "6" * 64,
                    "intendedUse": "research",
                    "imageType": "ULTRASOUND",
                    "qualityGate": {"status": "PASS", "reason": "ok"},
                    "model": {
                        "architectureId": "moe_unet_soft_v1",
                        "experiment": "E3",
                        "seed": 42,
                        "checkpointEpoch": 29,
                        "checkpointSha256": "7" * 64,
                        "trainingSourceSha256": "4" * 64,
                        "trainingManifestSha256": "3" * 64,
                        "bundleManifestSha256": "8" * 64,
                        "device": "mps",
                        "dtype": "fp32",
                        "minRegionPixels": 64,
                        "intendedUse": "research",
                    },
                    "artifacts": [
                        {
                            "id": "art-1",
                            "kind": "mask",
                            "mimeType": "image/png",
                            "sha256": "9" * 64,
                            "bytes": 128,
                            "rasterSha256": "a" * 64,
                        }
                    ],
                }
            ]
        ),
    )
    return tmp_path
