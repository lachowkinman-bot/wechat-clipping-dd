# 去重策略

## 判定顺序

1. **同一 canonical URL**（最强）：微信 `/s/<token>` 或 `__biz+mid+idx+sn`；X `user/status/<id>`；其他 URL 去掉 query/fragment。
2. **同一 sha256**：同一文件被重复剪藏/复制。
3. **高相似正文**：清洗 frontmatter、图片、链接、标点后的正文前缀相同，且相似度 ≥ `--similarity`（默认 0.85）。

正文相似只作 `proposal`，**不自动应用**：模板化营销页（同一机构的多个训练营）可能高度相似但并非同一篇。

## canonical 选择

`done` > `processing` > `pending` > `blocked` > `skipped`，同级取更早 `clipped-on`，再取更长正文。

## 应用规则

- `pending` 重复 → `status=skipped`，`skip_reason=duplicate_of:<canonical>`。
- `done` 重复 → 保留报告供审计，`duplicate_of` + `dedup` + `count_as_unique=false`，不计入唯一完成。
- `processing` 重复 → **不自动处理**，写入报告等待人工。
- 原剪藏永不修改；只在 `_manifest.json` 记标注。
- `triage` 重建 manifest 时必须保留去重字段（见 `dd_pipeline.py cmd_triage`），否则去重会被下一次 triage 抹掉。

## 证据要求

- 每组附 canonical URL 或 sha256 或相似度。
- 跨号转载（同一正文不同公众号）注明“reprint_same_content”。
- 文件名/标题与正文不一致的剪藏注明“标题错配”，canonical 以正文/URL 为准。
