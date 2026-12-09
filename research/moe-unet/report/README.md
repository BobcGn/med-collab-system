# MoE-U-Net 报告写作目录

仅非诊断科研写作材料。本目录不包含原始数据、权重、预测图或科研 PDF；这些都在被 Git 忽略的 `.data/moe-unet/` 下。

## 文件

- `claims.md`：结论—证据—限制矩阵 C1–C30，写作前先维护。
- `cover-zh.md`：课程作业封皮。`<<...>>` 是待填字段，未填时构建会拒绝出稿。
- `course-report-zh.md`：报告正文，10 章 + 4 附录。
- `build_docx.py`：生成含封皮与目录的 DOCX。
- `artifact-status.md`：哪些证据仍在、哪些已丢失，以及这对报告的影响。
- `make_tables.py`：从封存评测 `summary.json` 与机制 CSV 生成 Markdown 表，并对关键数值做断言。
- `figures/`、`build/`：生成物，已忽略。

## 生成表格

```sh
research/moe-unet/.venv/bin/python research/moe-unet/report/make_tables.py
```

只校验、不输出：

```sh
research/moe-unet/.venv/bin/python research/moe-unet/report/make_tables.py --check
```

脚本只读 `.data/moe-unet/runs/busbra-controlled-v1/`，不训练、不推理、不改写封存产物。

## 导出 DOCX

本机只有 pandoc，没有 LaTeX / weasyprint / soffice，因此交付 DOCX/HTML，不生成 PDF。

```sh
python research/moe-unet/report/build_docx.py --check   # 校验封皮与图件
python research/moe-unet/report/build_docx.py           # 写 build/course-report-zh.docx
```

构建顺序是：封皮 → 分页 → 目录 → 分页 → 正文。目录由脚本从正文标题生成，因为 pandoc 自带的 `--toc` 只能放在文档最前面，会跑到封皮之前；DOCX 也不识别 `\newpage`，分页使用 openxml 原始块。

`--check` 会在以下情况失败：封皮仍有 `<<...>>` 占位、正文引用的图件缺失、章节编号重复。未填封皮内容时不会静默生成一份空名字的作业。

DOCX 与 `build/` 均在 `.gitignore` 中，不随仓库提交。

## 图谱模块

证据溯源图谱在 `research/evidence-graph/`，报告第 6 章使用其实测结果。重建与评测：

```sh
cd research/evidence-graph
../../segmentation-service/.venv/bin/python -m evidence_graph.cli build
../../segmentation-service/.venv/bin/python -m evidence_graph.cli eval --write eval/results.md
```

## 边界

- 只引用汇总图，不复制 BUS-BRA 原始超声图或预测对照图。
- 不根据已封存的 287 张 test 重新调参。
- 不写诊断、良恶性、风险或治疗结论。
