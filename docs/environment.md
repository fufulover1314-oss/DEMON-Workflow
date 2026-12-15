# 03 · 环境安装与硬件路线选择

## 一、基础本地环境（所有电脑通用，无需独立显卡）

本仓库的全部 Python 工具（预处理、PSD 修复、角色包打包、SHA-256 校验、本地预览运行时）**完全运行在 CPU 上**，对显卡无任何要求。

1. 安装 **Python 3.10+**（推荐 Python 3.11–3.13，Windows 安装时务必勾选 `Add python.exe to PATH`）。
2. 在仓库根目录执行：
   ```bash
   pip install -r requirements.txt
   ```
3. 验证安装是否成功：
   ```bash
   python -B -m unittest discover -s tests -v
   python -B tools/audit_public_repo.py . --verify-provenance
   ```
   看到全部自动化测试 `OK` 与合规扫描 `"ok": true` 即代表本地管线完全就绪。

## 二、See-through 自动拆层的两种硬件路线

| 你的电脑配置 | 推荐路线 | 说明 |
|---|---|---|
| **核显 / Intel Arc / AMD 显卡 / Mac / 显存 < 16 GB** | **在线演示站（推荐）** | 避免在非 CUDA 环境下浪费数小时移植 PyTorch。登录 ModelScope (`https://www.modelscope.cn/studios/ljsabc/See-Through`) 或 HuggingFace (`https://huggingface.co/spaces/24yearsold/see-through-demo`) 免费运行，2–3 分钟下载 PSD 后回本地执行后续全部自动步骤。 |
| **NVIDIA 独立显卡（>= 16 GB 显存，支持 CUDA）** | **本地推理** | 单独克隆 `https://github.com/shitagaki-lab/see-through`，按其官方 README 安装 PyTorch CUDA 与依赖，之后可通过 `python tools/demon_workflow.py auto-layer --mode local --seethrough-dir <路径>` 一键调用。 |

## 三、浏览器要求（Anime2.5DRig 与本地 V2.5 WebGL2 `runtime/`）

- 推荐使用最新版支持 **WebGL2** 的 **Chrome / Edge / Firefox**。
- `Anime2.5DRig` 与本仓库 `runtime/` 均在本地运行（`runtime/server.py` 监听 `127.0.0.1`，离线 `--mock` 模式下零外部网络调用）。
