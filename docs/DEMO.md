# 演示视频（DEMO）

两段中文演示视频位于 [docs/media](media/README.md)，均带中文口播与逐字一致的中文字幕，字幕文件提供 `.srt` 下载。全部画面使用合成数据，不含真实客户信息。

## 1. 产品与链路概览（2:09）

- 视频：![claimguard-overview.zh-CN.mp4](media/claimguard-overview.zh-CN.mp4)
- 字幕：[claimguard-overview.zh-CN.srt](media/claimguard-overview.zh-CN.srt)

10 个分镜：

1. ClaimOntology：证据优先的健康险核赔核验底座
2. 完整链路：条款 PDF → 证据锚点 → 人工基线 → 认证发布 → 确定性理算 → 追溯底稿
3. 某安 e生保 6 类认证规则（等待期、医院范围、免赔额、赔付比例、年度限额、责任免除）
4. 认证发布 `real-terms-3a7c3845e2b1`：6 条规则、4 类产物、逐条原文 SHA-256
5. 逐案核验 `CG_535132E80EF3`：APPROVED_PARTIAL，24,795 → 21,054 → 11,054 的四步理算
6. 底稿可追溯：`rule_refs` 页码 + SHA-256，SHACL 73 三元组
7. 本体与医学数据：ICD-10 34,708 / 医保目录 3,929 / 特药 58 / 知识库 38,855
8. 22 案认证口径内部回归：状态 22/22、金额 22/22、误报 0
9. FastAPI 只读面与 MCP 5 个只读工具
10. 收尾：证据优先 · 可追溯 · 可复算

## 2. 审核员操作演示（2:20）

- 视频：![claimguard-auditor.zh-CN.mp4](media/claimguard-auditor.zh-CN.mp4)
- 字幕：[claimguard-auditor.zh-CN.srt](media/claimguard-auditor.zh-CN.srt)

真实浏览器录屏（无头 Chromium 操作本地 Web 工作台，`CLAIMGUARD_RULE_SOURCE=certified`），13 段：

1. 开场
2. 切换「风控」角色并查看运营看板
3. 打开人工审计队列：待复核案件 `CG_8714152B1A62`（投保前糖尿病相关，ICD 共同类目 E11.900）
4. 点开核验底稿：复核原因、逐步理算、规则版本
5. 填写审计人「审核员1」、选择「退回补充材料」、填写审计说明
6. 保存审计决定：追加审计历史，不覆盖系统核验结果
7. 打开已赔付案件 `CG_535132E80EF3`：四步确定性理算
8. 查看规则引用：认证发布编号、原文页码、PDF 哈希
9. 查看 6 条真实条款人工基线
10. 打开任意一条基线：原文、坐标、审核说明
11. 知识库查询「戈谢病」：命中 ICD-10、商保创新药、医保目录
12. 语义追溯：案件 → 规则/发布包 → 案件 ABOX 血缘图
13. 运行与评测：人工基线完成度与内部合成回归指标

## 如何复现

按 [QUICKSTART](QUICKSTART.md) 安装并启动：

```bash
claimguard serve --port 8000
# 若要复现认证口径的案件与底稿：
CLAIMGUARD_RULE_SOURCE=certified claimguard serve --port 8000
```

演示数据为 `data/pingan_demo`（22 案）与 `data/real-releases/real-terms-3a7c3845e2b1`；审计记录仅保存在本地数据目录。录屏用临时数据目录复现，不需要任何真实凭证。

## 媒体来源与制作说明

见 [docs/media/README.md](media/README.md)：视频为合成数据演示，口播使用 edge-tts 合成中文语音（`zh-CN-XiaoxiaoNeural`，非真人克隆），画面中的光标是录屏用的可视化覆盖层，节奏为可读性做了停顿。
