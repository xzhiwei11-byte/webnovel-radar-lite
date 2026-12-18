# Webnovel Radar Lite

免数据库（无 Supabase）极简版多平台网文扫榜 MCP 服务。

## 架构
GitHub Actions 定时采集 → 仓库 `data/*.json` → Google Cloud Run (`--max-instances 1`) → Gemini 网页版 `+ 自定义` MCP

## 3 步部署
1. 创建公开 GitHub 仓库，将本压缩包内的所有文件上传到仓库根目录。
2. 进入仓库 **Actions → Daily Webnovel Rank Scrape → Run workflow** 手动跑一次，生成 `data/latest.json`。
3. 打开 [Google Cloud Shell](https://console.cloud.google.com/) 执行：
   ```bash
   git clone https://github.com/<你的用户名>/<仓库名>.git
   cd <仓库名>
   gcloud run deploy webnovel-radar-mcp \
     --source . \
     --region us-central1 \
     --allow-unauthenticated \
     --max-instances 1 \
     --set-env-vars DATA_BASE_URL="https://raw.githubusercontent.com/<你的用户名>/<仓库名>/main/data",OAUTH_SIGNING_SECRET="$(openssl rand -hex 32)"
   ```
4. 复制返回的 `https://xxx.a.run.app` 地址，末尾加上 `/mcp`，填入 Gemini 网页版 **关联应用 → + 自定义**。
