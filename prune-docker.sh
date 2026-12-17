#!/usr/bin/env bash
# Libera disco removendo só imagens/caches não usados por container nenhum
# (deploy manual via tarball gera camadas antigas que se acumulam na VM).
# Seguro para rodar antes/depois de deploy: nunca remove imagem em uso.
set -Eeuo pipefail

docker image prune -f
docker builder prune -f || true
df -h / | tail -1
