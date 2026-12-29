# labs-infra

Laboratório pessoal para estudar Kubernetes, Dagster, filas e autoscaling: ele quebra de propósito, e você investiga a
causa.

Todos os nomes e dados são fictícios. Tudo roda na sua máquina, em Docker, e só responde em `127.0.0.1`.

## O que sobe

Cinco Dagsters independentes (`tenant-a` a `tenant-d` e `tenant-batch`), cada um com PostgreSQL, PgBouncer, Redis e Celery,
em um cluster [k3d](https://k3d.io) de quatro nós. O [KEDA](https://keda.sh) escala os workers, o
[Headlamp](https://headlamp.dev) mostra o cluster, e um autoscaler simulado cria e remove nós.

```mermaid
flowchart LR
  U[navegador] --> T[Traefik] --> W[webserver]
  W --> C[code location server]
  D[daemon] --> C
  D --> R[(Redis)] --> E[Celery worker]
  K[KEDA] -.mede a fila.-> R
  K -.escala.-> E
  W & D & C & E --> P[PgBouncer] --> B[(PostgreSQL)]
```

## Requisitos

- Linux com Docker e pelo menos 10 GB de memória livre
- `k3d`, `kubectl`, `helm`, `uv` e `make`

No Arch Linux:

```bash
sudo pacman -S --needed kubectl helm uv make
curl -s https://raw.githubusercontent.com/k3d-io/k3d/main/install.sh | TAG=v5.9.0 bash
```

## Primeiro uso

```bash
make check         # diz o que falta
make up            # cria tudo
make status        # saúde de cada Dagster
make token         # token do Headlamp
```

| Endereço | O que é |
|---|---|
| <http://tenant-a.localhost:8080> | Dagster do `tenant-a`; os outros seguem o mesmo padrão |
| <http://headlamp.localhost:8080> | Headlamp, com acesso só de leitura |

O k3d acrescenta o cluster ao seu `~/.kube/config` e passa a usá-lo como padrão. Os comandos do laboratório sempre indicam o
contexto `k3d-labs-infra`, então não tocam em outro cluster.

## Estudar

1. [Conceitos](docs/00-conceitos.md)
2. [Como investigar](docs/01-como-investigar.md)
3. [Cenário 01](docs/cenarios/01.md): `make scenario-01`
4. Compare com o gabarito, rode `make reset` e `make protect`, e repita o cenário

## Comandos

| Comando | O que faz |
|---|---|
| `make check` | confere ferramentas, portas e memória livre |
| `make up` | cria o cluster e sobe tudo |
| `make status` | mostra a saúde de cada Dagster |
| `make token` | gera o token do Headlamp, válido por 12 h |
| `make scenario-01` | inicia o incidente |
| `make protect` e `make unprotect` | aplica ou retira a proteção contra remoção de nós |
| `make reset` | volta ao estado inicial |
| `make down` | apaga o cluster e o registry |
| `make test` | testes que não precisam de cluster |

## Ajustes

As medidas do laboratório foram feitas no GitHub Actions, com 4 CPUs: `make up` em cerca de 5 minutos, cenário em 24 minutos
e pico de 7,3 GB de memória em uso na máquina inteira. Se no seu computador a queda ficar curta ou longa demais, mude a
intensidade:

```bash
LABS_SLOW_CPUS=0.5 LABS_SLOW_SECONDS=600 make scenario-01
```

- `LABS_SLOW_CPUS`: quanta CPU o nó lento recebe. O padrão é `0.3`; quanto menor, mais longa a queda.
- `LABS_SLOW_SECONDS`: por quantos segundos o nó fica lento. O padrão é `900`.

## Como o projeto é organizado

| Pasta | Conteúdo |
|---|---|
| `src/labs/` | comandos, autoscaler simulado e cenário |
| `images/dagster/` | imagem do Dagster e os jobs |
| `k8s/` | manifestos, com Kustomize |
| `docs/` | material de estudo e [especificação](docs/superpowers/specs/2026-12-29-labs-infra-fase-1-design.md) |
| `ci/` | verificações usadas no GitHub Actions |

## Limites

- Os nós são contêineres e dividem o mesmo kernel. Disco, rede e kernel não se comportam como em máquinas separadas.
- O autoscaler é simulado e mais apressado que o oficial. As diferenças estão na especificação.
- As senhas são geradas na sua máquina e ficam só no cluster. Não exponha o laboratório na rede.
