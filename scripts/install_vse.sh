#!/usr/bin/env bash
set -euo pipefail

target="${1:-data/tools/video-subtitle-extractor}"
repo="https://github.com/YaoFANGUK/video-subtitle-extractor.git"
cache_dir="${UV_CACHE_DIR:-$(pwd)/.uv-cache}"
paddle_accelerator="${VSE_PADDLE_ACCELERATOR:-gpu}"
paddle_version="${VSE_PADDLE_VERSION:-3.3.1}"
paddle_cuda="${VSE_PADDLE_CUDA:-cu126}"

mkdir -p "$(dirname "$target")"
if [ -d "$target/.git" ]; then
  git -C "$target" pull --ff-only
else
  git clone "$repo" "$target"
fi

if [ -x ".venv/bin/python" ] && command -v uv >/dev/null 2>&1; then
  if [ "$paddle_accelerator" = "gpu" ]; then
    req_file="$(mktemp)"
    trap 'rm -f "$req_file"' EXIT
    grep -vE '^paddlepaddle([<>=~! ].*)?$' "$target/requirements.txt" > "$req_file"
    UV_CACHE_DIR="$cache_dir" uv pip install -r "$req_file"
    UV_CACHE_DIR="$cache_dir" uv pip uninstall -y paddlepaddle >/dev/null 2>&1 || true
    UV_CACHE_DIR="$cache_dir" uv pip install "paddlepaddle-gpu==$paddle_version" -i "https://www.paddlepaddle.org.cn/packages/stable/$paddle_cuda/"
    if UV_CACHE_DIR="$cache_dir" uv pip show nvidia-nccl-cu13 >/dev/null 2>&1; then
      UV_CACHE_DIR="$cache_dir" uv pip install --force-reinstall nvidia-nccl-cu13
    fi
    .venv/bin/python -c "import paddle; assert paddle.is_compiled_with_cuda(), 'paddlepaddle-gpu installed but CUDA is not available'; print('Paddle CUDA OK:', paddle.__version__, paddle.device.get_device())"
  else
    UV_CACHE_DIR="$cache_dir" uv pip install -r "$target/requirements.txt"
  fi
else
  printf 'Skipped VSE Python dependencies: create .venv and install uv first.\n'
fi

printf 'Installed video-subtitle-extractor at %s\n' "$target"
printf 'Set VSE_INSTALL_DIR=%s or configure the same path in the web settings.\n' "$target"
printf 'VSE Paddle accelerator: %s\n' "$paddle_accelerator"
