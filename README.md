# NSYC Interpreter

本机单机 GPU MVP：输入 Bilibili 链接，把带中文硬字幕的生肉视频生成中文普通话配音版熟肉。

流水线：

```text
download -> demucs -> subtitle_ocr -> speaker_cluster -> reference_audio -> tts -> align -> mix -> remux
```

第一版不做翻译、不做去字幕、不做多用户部署。默认全自动运行；创建任务时选择“暂停校对”后，后端会在 `subtitle_ocr` 后等待人工确认字幕，再继续生成配音。

## 依赖

- Linux + NVIDIA GPU / 可用 CUDA 驱动。
- `uv`
- Python 3.12，固定使用项目内 `.venv`
- Node.js 20+
- FFmpeg / ffprobe
- yt-dlp
- Demucs 子模块
- VoxCPM2
- YaoFANGUK/video-subtitle-extractor。VideoSubFinder 为 GPL-2.0 工具，本仓库不提交其二进制；把工具安装到本机目录后在设置页填写路径，或设置 `VSE_COMMAND`。

## 安装

```bash
uv venv --python 3.12 .venv
.venv/bin/python -m pip install -U pip
uv pip install -r requirements.txt
npm --prefix apps/web install
cp env.txt.example .env
```

如需安装 VSE，建议克隆到 `data/tools/video-subtitle-extractor` 或其他本机目录，然后在 UI 设置页填写安装目录：

```bash
scripts/install_vse.sh
```

该脚本会把 VSE 克隆到本机工具目录，并把 PaddleOCR、PaddlePaddle、OpenCV、PySide6 等 OCR 依赖安装进当前 `.venv`。

## 启动

后端：

```bash
.venv/bin/uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

前端：

```bash
npm --prefix apps/web run dev -- --hostname 0.0.0.0 --port 3000
```

打开 `http://127.0.0.1:3000`。首页会显示工具健康检查；当前缺失 `yt-dlp`、VSE、VoxCPM2 或 CUDA 驱动不可用时，创建任务会被后端阻塞。

## VSE 命令

默认适配器会在设置页的 VSE 安装目录下寻找：

- `video-subtitle-extractor`
- `vse`
- `backend/main.py`
- `main.py`

如果你的安装方式不同，设置：

```bash
VSE_COMMAND='python /path/to/main.py --input {video} --output {output} --mode {mode}'
```

`{video}`、`{output}`、`{mode}` 会由后端替换。

## API

- `POST /api/tasks`：`{ "url": "...", "review_mode": "auto" | "manual" }`
- `GET /api/tasks/{id}/subtitles`
- `PATCH /api/tasks/{id}/subtitles`
- `POST /api/tasks/{id}/continue`
- `GET /api/health/tools`
- `GET/POST /api/settings/vse`
- `GET/POST /api/settings/ytdlp`
- `GET/POST /api/settings/ffmpeg`

## 测试

```bash
.venv/bin/python -m pytest backend/tests
npm --prefix apps/web run build
```
