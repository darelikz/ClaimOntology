# Security Policy

## 支持范围

ClaimOntology 是本地研究/演示项目，当前版本不提供生产级 SLA。

## 报告漏洞

请**不要**在公开 Issue 中粘贴密钥、真实个人数据或可被利用的细节。请通过 GitHub 的私密漏洞报告（Security → Report a vulnerability）联系维护者，或发送邮件至仓库维护者邮箱（在 GitHub 个人主页可见）。

## 密钥与隐私

- 所有密钥仅通过本地 `.env` 或环境变量提供，仓库不包含真实密钥；
- `.env.example` 只含占位符；
- 请勿在 Issue/PR/截图中粘贴 `CLAIMGUARD_LLM_API_KEY` 或任何真实保单/病历信息；
- 如果密钥曾出现在聊天、日志或提交中，请立即吊销并重新生成。
