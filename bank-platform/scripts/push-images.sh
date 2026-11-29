#!/usr/bin/env bash
# Build multi-arch (linux/amd64 + linux/arm64) images for every service and push
# them to Docker Hub. Works the same on Linux x86_64 and Apple Silicon Macs,
# because nothing is emulated:
#   - Go services: binaries are cross-compiled on the host (make build-linux-all)
#     and copied into distroless images (deploy/docker/Dockerfile.prebuilt).
#   - Web portal: npm ci / next build run on the build machine's own platform
#     (web/Dockerfile); only the final node:22-alpine layer is per-arch.
#
# Usage:  REGISTRY=docker.io/<user> TAG=1.0.0 ./scripts/push-images.sh [service ...]
# Needs:  docker login, and a buildx builder with the docker-container driver
#         (created automatically as "dso202-multiarch" if missing).
set -euo pipefail
cd "$(dirname "$0")/.."

REGISTRY=${REGISTRY:-docker.io/pomegranatei}
TAG=${TAG:-1.0.0}
PLATFORMS=${PLATFORMS:-linux/amd64,linux/arm64}
BUILDER=${BUILDER:-dso202-multiarch}
GO_SERVICES=(api-gateway auth-service customer-service kyc-service account-service ledger-service
  transaction-service transfer-service payment-service card-service loan-service
  fraud-service audit-service notification-service statement-service)

docker buildx inspect "$BUILDER" >/dev/null 2>&1 ||
  docker buildx create --name "$BUILDER" --driver docker-container --bootstrap >/dev/null

targets=("$@")
[[ ${#targets[@]} -eq 0 ]] && targets=("${GO_SERVICES[@]}" web-portal)

needs_go=false
for t in "${targets[@]}"; do [[ $t != web-portal ]] && needs_go=true; done
if $needs_go; then make --no-print-directory build-linux-all; fi

for svc in "${targets[@]}"; do
  image="$REGISTRY/cbmp-$svc:$TAG"
  echo "==> $image ($PLATFORMS)"
  if [[ $svc == web-portal ]]; then
    docker buildx build --builder "$BUILDER" --platform "$PLATFORMS" -t "$image" --push web
  else
    docker buildx build --builder "$BUILDER" --platform "$PLATFORMS" \
      -f deploy/docker/Dockerfile.prebuilt --build-arg SERVICE="$svc" -t "$image" --push .
  fi
done
echo "pushed ${#targets[@]} image(s) with tag $TAG"
