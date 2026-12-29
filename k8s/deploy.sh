#!/usr/bin/env bash
# Запускає k3s у контейнері Docker і розгортає в ньому весь застосунок.
# Потрібні лише Docker і файл .env. Прибрати все: docker rm -fv fitness-k3s
set -euo pipefail
export MSYS_NO_PATHCONV=1 # щоб Git Bash у Windows не змінював шляхи
cd "$(dirname "$0")/.."
repo=$(pwd -W 2>/dev/null || pwd)

docker compose build
if ! docker inspect fitness-k3s >/dev/null 2>&1; then
  docker run -d --name fitness-k3s --privileged -v "$repo:/repo:ro" \
    -p 127.0.0.1:8081:30080 -p 127.0.0.1:3001:30300 \
    rancher/k3s:v1.36.1-k3s1 server --disable traefik
fi
kubectl() { docker exec -i fitness-k3s kubectl "$@"; }
until kubectl get nodes 2>/dev/null | grep -q ' Ready'; do sleep 2; done

for service in auth-service goals-service frontend; do
  docker save "fitness-plan-$service:latest" | docker exec -i fitness-k3s ctr images import -
done
kubectl apply -k /repo
# Теги образів не змінюються, тому нову збірку поди беруть лише після перезапуску.
kubectl -n fitness-plan rollout restart deployment auth-service goals-service frontend
for name in $(kubectl -n fitness-plan get deployment -o name); do
  kubectl -n fitness-plan rollout status "$name" --timeout=600s
done
kubectl -n fitness-plan get pods,svc
echo "Сайт: http://localhost:8081, Grafana: http://localhost:3001"
