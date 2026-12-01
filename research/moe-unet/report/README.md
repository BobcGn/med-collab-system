# MoE-U-Net 报告写作目录

仅非诊断科研写作材料。本目录不包含原始数据、权重、预测图或科研 PDF；这些都在被 Git 忽略的 `.data/moe-unet/` 下。

## 文件

- `claims.md`：结论—证据—限制矩阵，写作前先维护。
- `make_tables.py`：从封存评测 `summary.json` 与机制 CSV 生成 Markdown 表，并对关键数值做断言。
- `course-report-zh.md`：报告正文（Phase 2）。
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

## 导出

```sh
mkdir -p research/moe-unet/report/build
pandoc research/moe-unet/report/course-report-zh.md \
  -o research/moe-unet/report/build/course-report-zh.docx
```

本机没有 LaTeX/PDF 引擎，默认交付 DOCX/HTML；安装 xelatex 或 weasyprint 后再生成 PDF。

## 边界

- 只引用汇总图，不复制 BUS-BRA 原始超声图或预测对照图。
- 不根据已封存的 287 张 test 重新调参。
- 不写诊断、良恶性、风险或治疗结论。
