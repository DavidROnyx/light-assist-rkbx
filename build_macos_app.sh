#!/usr/bin/env bash

set -Eeuo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PROJECT_ROOT}/.venv/bin/python"
APP_BUNDLE="${PROJECT_ROOT}/dist/Light Assist RKBX.app"
BUILD_DIRECTORY="${PROJECT_ROOT}/build/nuitka-macos"
BUILD_FRONTEND_DIRECTORY="${BUILD_DIRECTORY}/frontend-runtime"

cd "${PROJECT_ROOT}"

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "Error: create the environment first with ./launch.sh." >&2
  exit 1
fi

if ! "${PYTHON_BIN}" -c 'import nuitka, webview' 2>/dev/null; then
  echo "Installing macOS build dependencies..."
  "${PYTHON_BIN}" -m pip install -e '.[macos-app]'
fi

for required in \
  simulator/frontend/vendor/three/three.module.js \
  "3D models/pioneer.glb" \
  images/RekordLight.icns \
  Gobos/all.svg
do
  if [[ ! -f "${required}" ]]; then
    echo "Error: required resource is missing: ${required}" >&2
    exit 1
  fi
done

APP_VERSION="$("${PYTHON_BIN}" -c \
  'import pathlib, tomllib; print(tomllib.loads(pathlib.Path("pyproject.toml").read_text())["project"]["version"])')"

rm -rf "${BUILD_DIRECTORY}" "${APP_BUNDLE}"
mkdir -p "${BUILD_DIRECTORY}"

# Only copy the Three.js addons imported by the simulator.
rsync -a --exclude='vendor/three/addons/' \
  "${PROJECT_ROOT}/simulator/frontend/" \
  "${BUILD_FRONTEND_DIRECTORY}/"
mkdir -p \
  "${BUILD_FRONTEND_DIRECTORY}/vendor/three/addons/controls" \
  "${BUILD_FRONTEND_DIRECTORY}/vendor/three/addons/lines" \
  "${BUILD_FRONTEND_DIRECTORY}/vendor/three/addons/loaders" \
  "${BUILD_FRONTEND_DIRECTORY}/vendor/three/addons/utils"
for addon in \
  controls/OrbitControls.js \
  controls/TransformControls.js \
  lines/LineMaterial.js \
  lines/LineSegments2.js \
  lines/LineSegmentsGeometry.js \
  loaders/GLTFLoader.js \
  utils/BufferGeometryUtils.js
do
  cp \
    "${PROJECT_ROOT}/simulator/frontend/vendor/three/addons/${addon}" \
    "${BUILD_FRONTEND_DIRECTORY}/vendor/three/addons/${addon}"
done

"${PYTHON_BIN}" -m nuitka \
  --mode=app \
  --assume-yes-for-downloads \
  --output-dir="${BUILD_DIRECTORY}" \
  --output-filename="Light Assist RKBX" \
  --macos-app-name="Light Assist RKBX" \
  --macos-app-version="${APP_VERSION}" \
  --macos-app-icon="images/RekordLight.icns" \
  --macos-signed-app-name="fr.davidroge.light-assist-rkbx" \
  --include-data-dir="${BUILD_FRONTEND_DIRECTORY}=simulator/frontend" \
  --include-data-dir="images=images" \
  --include-data-dir="Gobos=Gobos" \
  --include-data-dir="3D models=3D models" \
  --include-data-dir="simulator/assets=simulator/assets" \
  --nofollow-import-to=mypy \
  --python-flag=no_docstrings \
  --include-module="webview.platforms.cocoa" \
  simulator/desktop.py

BUILT_APP="$(find "${BUILD_DIRECTORY}" -maxdepth 1 -type d -name '*.app' -print -quit)"
if [[ -z "${BUILT_APP}" ]]; then
  echo "Error: Nuitka did not produce an application bundle." >&2
  exit 1
fi

mkdir -p "${PROJECT_ROOT}/dist"
mv "${BUILT_APP}" "${APP_BUNDLE}"
strip -x "${APP_BUNDLE}/Contents/MacOS/Light Assist RKBX"
codesign --force --deep --sign - "${APP_BUNDLE}"

if [[ ! -x "${APP_BUNDLE}/Contents/MacOS/Light Assist RKBX" ]]; then
  echo "Error: the application bundle contains no executable." >&2
  exit 1
fi

echo "Application created: ${APP_BUNDLE}"
