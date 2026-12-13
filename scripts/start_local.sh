#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

API_HOST="${RESEARCHPILOT_API_HOST:-127.0.0.1}"
API_PORT="${RESEARCHPILOT_API_PORT:-8000}"
FRONTEND_HOST="${RESEARCHPILOT_FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${RESEARCHPILOT_FRONTEND_PORT:-5173}"
IMAGE_NAME="${RESEARCHPILOT_EXECUTION_IMAGE:-researchpilot-cpu:1}"

if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "[ResearchPilot] 已从 .env.example 创建 .env，请先填写 OPENAI_API 和 API_KEY 后重新运行。"
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "[ResearchPilot] 未找到 uv，请先安装：https://docs.astral.sh/uv/"
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "[ResearchPilot] 未找到 npm，请先安装 Node.js 20+。"
  exit 1
fi

echo "[ResearchPilot] 同步 Python 依赖..."
uv sync --python /usr/bin/python3 --extra dev

if [[ ! -d "frontend/node_modules" ]]; then
  echo "[ResearchPilot] 安装前端依赖..."
  npm --prefix frontend ci
fi

if command -v docker >/dev/null 2>&1; then
  if ! docker image inspect "$IMAGE_NAME" >/dev/null 2>&1; then
    echo "[ResearchPilot] 构建受限实验执行镜像 $IMAGE_NAME ..."
    docker build -t "$IMAGE_NAME" deploy/containers
  fi
else
  echo "[ResearchPilot] 提示：未检测到 Docker，服务仍可浏览历史任务，但执行新实验需要 Docker。"
fi

cleanup() {
  echo ""
  echo "[ResearchPilot] 正在停止前后端服务..."
  [[ -n "${API_PID:-}" ]] && kill "$API_PID" 2>/dev/null || true
  [[ -n "${WEB_PID:-}" ]] && kill "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[ResearchPilot] 启动后端 API: http://${API_HOST}:${API_PORT}"
uv run researchpilot serve --host "$API_HOST" --port "$API_PORT" &
API_PID=$!

echo "[ResearchPilot] 启动前端工作台: http://${FRONTEND_HOST}:${FRONTEND_PORT}"
RESEARCHPILOT_API_ORIGIN="http://${API_HOST}:${API_PORT}" \
  npm --prefix frontend run dev -- --host "$FRONTEND_HOST" --port "$FRONTEND_PORT" &
WEB_PID=$!

echo "[ResearchPilot] 启动完成："
echo "  工作台：http://${FRONTEND_HOST}:${FRONTEND_PORT}"
echo "  API   ：http://${API_HOST}:${API_PORT}/api/health"
wait
