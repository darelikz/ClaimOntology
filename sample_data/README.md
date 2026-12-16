# 合成核赔 PDF 样例与批量处理

## 已生成样例

`sample_data/pdf_claims/` 包含6个合成案件，每个案件5份PDF：保单摘要、健康告知、住院病历、费用明细、核赔通知，共30份。每个案件目录另含`case_input.json`，可用于完整JSON导入。

`claimguard-pdf-samples.zip` 为打包样例，方便转存或演示。全部内容为自编合成数据，不含真实客户信息。

重新生成：

```bash
claimguard generate-pdf-samples --count 6
```

## 网页批量处理

1. 打开“新建核赔”。
2. 展开“批量处理 PDF 文件夹”。
3. 输入本机路径 `claimguard/sample_data/pdf_claims`，保留“包含子文件夹”。
4. 点击“解析文件夹”，查看每份PDF的成功、页数、OCR缺页和失败原因。

也可直接多选PDF上传。批量最多50份，每份不超过10MB。

批量功能当前是确定性文本解析与预览入库，不会把未经字段确认的文件直接自动核赔。要体验自动理算，请导入样例目录中的`case_input.json`，确认事实后运行。

## 命令行

```bash
claimguard batch-pdf \
  --input-dir sample_data/pdf_claims \
  --output build/batch-samples \
  --recursive
```

输出逐份JSON与`batch-report.json`。失败文件显式记录，不静默跳过。

## 语义资产原位预览

进入“语义追溯”，点击左侧TBOX、ABOX、SHACL或RuleSpec文件卡，右侧主工作区立即切换为对应内容，显示文件名、格式、大小和SHA-256；下载仅作为右上角次要操作。
