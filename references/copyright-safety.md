# 版权、商标与平台风控边界（Copyright / trademark / DMCA-safe posture）

> 适用：`wechat-clipping-dd`（对外展示名 `clipping-dd`）的仓库主页、README、description、topics、release 资产、issue/PR 模板与日常维护。  
> 本文是运营与发布规则，不构成法律意见；具体案件请咨询专业律师。

## 1. 硬边界（任何版本不得削弱）

- **只处理用户本地合法持有的剪藏**：工具读取用户自己的 `.md` 剪藏并全部写回本地 `_DD_Reports/`；不托管、不上传、不抓取、不分发第三方文章正文。
- **不做绕过**：不绕过登录、验证码、付费墙、DRM、Cookie 注入或代理池；`401/403/429/captcha/超时` 一律记 `access_blocked` / `needs_manual_browser`。
- **仓库不含第三方正文**：不提交剪藏原文、`.dd.md` 报告、`_data/*.json`、`_attempts`、`_cache`、`_reuse`、`_graph`、`_skills/_evidence` 或含长段引文的截图/截图文本；只用合成夹具（`tests/`、`evals/cases-golden.json`）。
- **引用长度**：测试与文档中的引文一律用合成占位文本；真实尽调报告可能含短引文，默认留在用户本地，不公开分享整篇报告。
- **非关联声明**：本项目与腾讯、微信（WeChat）或任何内容平台无关联、未获其背书或赞助；平台名称仅用于说明剪藏来源/用户触发词，所有商标归各自权利人。
- **许可证范围**：Apache-2.0 只覆盖本仓库的代码与文档，不授予任何第三方文章/图片/商标的权利；署名与 `NOTICE` 要求见根目录 `LICENSE`、`NOTICE`。

## 2. 公开仓库与发布规则（降低投诉/风控暴露面）

1. **主页英文优先**：`README.md` 为英文主页，顶部链接 `README.zh-CN.md`；避免以平台名称+「抓取/下载/破解」作为卖点。
2. **中性命名**：对外标题使用 `clipping-dd`；仓库 slug 与 skill id（`wechat-clipping-dd`）为历史兼容保留，不在标题、description、topics、release 文件名中突出平台商标。`topics` 不保留 `wechat`，改用 `clipping-dd`、`markdown`、`due-diligence`、`fact-checking`、`provenance` 等。
3. **description 模板**：只描述本地尽调/溯源/审计能力与「无抓取、无绕过、无内容再分发」，附 Apache-2.0 与署名要求；不写「WeChat 批量下载/搬运营利」之类文案。
4. **release 资产**：使用中性文件名 `clipping-dd-<version>.zip`；不把真实剪藏、报告或第三方正文打进包；只包含 `git archive` 的代码/文档/合成夹具。
5. **issue/PR**：提醒提交者不要粘贴受版权保护的原文；需要示例时用合成/已获授权的片段。

## 3. 版权投诉 / DMCA 处理流程

1. 收到版权或商标投诉（GitHub issue、邮件或平台通知）后，**先记录**：投诉对象、URL/文件、权利人、诉求、时间。
2. **核实**该内容是否由本仓库分发（代码/文档/夹具），还是用户本地生成物（本仓库不托管）。
3. 对仓库内涉嫌侵权内容：立即移除或替换（在 `_WORKFLOW_CHANGELOG.md` 记 REV）；若是历史 commit，评估是否需要 `git filter-repo` 并通知维护者。
4. 对非仓库内容（用户本地报告/剪藏）：说明本工具仅本地运行、不托管内容，并建议投诉人联系内容实际发布方。
5. 回复投诉人处理结果；不得伪造「已获授权」「已删除」等记录；不晚于合理时限完成处置。
6. 发布新版本或下架资产时同步更新 release notes；保留审计记录。

## 4. 维护者发布前检查单

- [ ] 仓库中不含真实剪藏、真实报告、`_cache`、`_data` 业务数据或第三方正文/图片。
- [ ] 英文 `README.md` 为默认主页，含指向 `README.zh-CN.md` 的链接、非关联声明、无再分发/无绕过声明、`COPYRIGHT.md` 链接。
- [ ] GitHub description / topics 已去除平台商标词（如 `wechat`）；release 资产名为中性名。
- [ ] `LICENSE`、`NOTICE` 完整保留，非作者分发/商用署名要求显著可见。
- [ ] 没有「官方」「授权」「可绕过付费墙/登录」等误导性表述。
