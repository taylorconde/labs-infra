# labs-infra, fase 1: a queda causada pela remoção de nós

Data: 2026-12-29. Situação: implementada.

## Objetivo

Reproduzir em casa um incidente comum em Kubernetes: o autoscaler remove nós para economizar, os pods vão todos para um
nó novo, esse nó fica lento, e aplicações sem relação entre si caem juntas e voltam aos poucos.

O estudante é iniciante em Kubernetes e Dagster. Ao terminar, ele deve conseguir, sem gabarito:

1. dizer se a falha é de uma aplicação ou do cluster;
2. achar o primeiro componente parado na ordem de subida;
3. ligar os pods afetados ao nó e ao evento que os moveu;
4. aplicar uma proteção e mostrar que o incidente não se repete.

## Regras do projeto

- Só nomes oficiais das ferramentas e termos padrão do mercado. Ambientes se chamam `tenant-a`, `tenant-b` e assim por
  diante. Dados inventados.
- Repositório público. Senhas são geradas localmente e nunca versionadas.
- Roda só na máquina de casa. Todas as portas ficam em `127.0.0.1`.
- Manifestos simples de ler: YAML com Kustomize, sem template Helm próprio.

## Ambiente

Xeon E5-2690 v4 (14 núcleos, 28 threads), 64 GB de RAM, Omarchy (Arch Linux) com Docker. Precisa de `docker`, `k3d`,
`kubectl`, `helm`, `uv` e `make`.

O k3d roda o k3s, a distribuição leve do Kubernetes, em contêineres. Se a máquina já tiver um k3s instalado, os dois
convivem: o k3d cria um cluster separado.

## Abordagens avaliadas

| Opção | A favor | Contra |
|---|---|---|
| **k3d (escolhida)** | nós são contêineres: criar, remover e deixar lento leva segundos | todos usam o mesmo kernel |
| k3s em máquinas virtuais | mais fiel em disco, rede e kernel | mais pesado e demorado para recriar |
| Docker Compose | simples | não tem nó, pod nem autoscaler: não reproduz o caso |

## Arquitetura

### Nós

| Nó | Quantidade | Pool | Memória | O que roda |
|---|---|---|---|---|
| servidor | 1 | `system` | 6 GB | control plane, KEDA e Headlamp |
| estável | 1 | `stable` | 6 GB | PostgreSQL de todos os tenants |
| base | 2 | `base` | 6 GB cada | os demais componentes do Dagster |
| rajada | 0 ou 1 | `burst` | 12 GB | criado pelo autoscaler simulado |

- O pool é a label `pool` do nó. Nós `base` e `burst` têm também o taint `dedicated=dagster:NoSchedule`, e só os pods dos
  tenants o toleram. Assim CoreDNS e Traefik ficam nos nós que nunca são removidos.
- Todo nó `base` ou `burst`, inclusive os primeiros, é criado pela mesma função: `k3d node create`, com sufixo aleatório no
  nome (por exemplo, `base-x7k2`), e depois label e taint pelo `kubectl`. Nome nunca é reaproveitado, porque o k3s guarda
  uma senha por nome de nó.
- Os pods do Dagster exigem `pool` igual a `base` ou `burst` e preferem `base`.
- O PostgreSQL fica em um nó que nunca é removido, porque o armazenamento padrão do k3s prende o volume ao nó. Mover banco
  entre nós é assunto da fase 3.
- As imagens ficam em um registry local do k3d. Um nó criado depois também precisa baixá-las, como na nuvem.

### Um tenant

São cinco: `tenant-a` a `tenant-d`, com carga leve, e `tenant-batch`, que gera a rajada. Cada um tem seu namespace:

| Componente | Papel | Espera antes de subir |
|---|---|---|
| PostgreSQL | armazenamento do Dagster | nada |
| PgBouncer | pool de conexões | PostgreSQL |
| Redis | broker do Celery | nada |
| code location server (gRPC) | código dos jobs | PgBouncer |
| Dagster webserver | interface e GraphQL | code location server |
| Dagster daemon | schedules, sensors e fila de runs | code location server |
| Celery worker | executa os runs | Redis e PgBouncer |

A espera é feita com `initContainers`. Fora da rajada, todos têm 1 réplica, de propósito: é o que torna o incidente
possível. O webserver tem liveness e readiness; o code location server tem startup e readiness.

**Memória pedida por tenant nos nós `base` e `burst`:** webserver, code location server e daemon 400 Mi cada, worker 512 Mi,
PgBouncer e Redis 32 Mi cada. São cerca de 1,7 GiB por tenant e 8,7 GiB no total. Essa conta sustenta o cenário: a carga
normal não cabe em um nó `base`, ocupa quase todo o espaço dos dois e cabe inteira no nó de rajada.

**Execução dos runs:**

| Item | Valor |
|---|---|
| Run launcher | `CeleryRunLauncher`, do pacote oficial `dagster-celery`: cada run vira uma tarefa no Redis |
| Runs simultâneos | `max_concurrent_runs` de 10 nos tenants leves e de 300 no `tenant-batch` |
| Worker | `--concurrency 1`, um run por vez |
| Job leve | 1 run a cada 5 min, de cerca de 10 s |
| Job da rajada | 200 runs de cerca de 20 s, disparados pelo cenário |
| Executor | `in_process_executor`, para não abrir um processo por step em um worker de 512 Mi |
| Run monitoring | `start_timeout_seconds: 1800`, porque o padrão de 180 s marcaria como falha os runs que esperam no Redis; `max_runtime_seconds: 900`, para não sobrar run preso após a queda |
| Resultado do Celery | Redis como `backend` no launcher e no worker, para o daemon conseguir ler o estado dos runs |

**Escala dos workers:** o KEDA atua só no `tenant-batch`, com o scaler oficial `redis`, de 1 a 12 réplicas e alvo de 5
itens na lista. O Celery separa a fila do Redis em uma lista por prioridade, e o KEDA lê só uma. Por isso launcher e worker
usam `priority_steps: [0]`, que mantém tudo na lista `dagster`. A janela de redução do HPA cai de 5 min para 30 s.

Cada run grava direto no PostgreSQL, então não é preciso armazenamento compartilhado.

### Autoscaler simulado

O Cluster Autoscaler oficial depende de um provedor de nuvem. Um programa Python na máquina local faz esse papel no k3d.

**Decisão.** Função pura: recebe nós, pods, configuração e hora, e devolve ações. Regras:

1. **Criar nó:** há pod `Pending` por falta de recurso há mais de 15 s e não existe nó de rajada. Evento `TriggeredScaleUp`.
2. **Esperar:** nenhuma remoção antes de 2 min da última criação ou remoção de nó, nem com pod `Pending`, nem enquanto o
   `tenant-batch` tiver mais de 1 worker.
3. **Remover nó:** remove um nó por vez se todos os pods dele cabem na memória livre dos outros nós `base` e `burst`.
   Pods de DaemonSet não entram na conta nem são retirados. Evento `ScaleDown`. A ordem é `base` primeiro e `burst` depois,
   e sempre sobra pelo menos um nó.
4. **Não remover:** nó com pod anotado com `cluster-autoscaler.kubernetes.io/safe-to-evict: "false"`.

**Execução.** Módulo separado, que aplica as ações. Remover um nó é: taint `ToBeDeletedByClusterAutoscaler`, cordon,
retirada dos pods pela Eviction API (que respeita PodDisruptionBudget), exclusão do objeto Node e `k3d node delete`. Se a
Eviction API recusar por 2 min, a remoção é desfeita.

**Diferenças do oficial**, também explicadas no gabarito:

| Tema | Cluster Autoscaler | Laboratório |
|---|---|---|
| Uso máximo para remover um nó | 50% por padrão | não há limite: basta os pods caberem nos outros |
| Ordem | nós vazios primeiro | `base` primeiro, como em uma política de custo que prefere o nó de rajada |
| Esperas | 10 min após criar e 10 min ocioso | 2 min |
| Fim da rajada | não conhece a fila | espera os workers voltarem a 1, para separar as etapas do cenário |

**Ciclo de vida.** O programa só existe durante um cenário: `make scenario-01` o inicia e o encerra. O log fica em
`logs/autoscaler.log`, citado apenas no gabarito. Ele só age no cluster `labs-infra` e se recusa a rodar em outro contexto
do `kubectl`.

### Acesso

- Cada Dagster em `http://tenant-a.localhost:8080` e equivalentes, pelo Traefik do k3s. Sem webserver pronto, o Traefik
  responde 503. A porta aponta só para o nó servidor.
- A API do Kubernetes também fica presa a `127.0.0.1`.
- Headlamp em `http://headlamp.localhost:8080`, com um ClusterRole próprio, só de leitura: pods, workloads, nós e eventos,
  sem Secrets. O papel pronto `view` não serve, porque não inclui nós.
- Os eventos do cluster duram 6 h, e não a 1 h padrão, para dar tempo de investigar. O material avisa da diferença.

## Cenário 01

`make scenario-01` só começa com os cinco tenants saudáveis, dois nós `base` e nenhum `burst`. Sem mostrar a causa:

1. inicia o autoscaler e dispara os 200 runs no `tenant-batch`;
2. a fila cresce, o KEDA pede até 12 workers, e os que não cabem ficam `Pending`;
3. o autoscaler cria o nó de rajada;
4. a fila acaba e os workers voltam a 1;
5. o autoscaler remove um nó `base`; os pods dele só cabem no nó de rajada;
6. nesse momento começa a lentidão do nó de rajada;
7. pelo menos 2 min depois, o autoscaler remove o outro nó `base`;
8. a lentidão termina 15 min depois de ter começado, e tudo volta sozinho;
9. o cenário acaba quando os dois nós `base` saíram, a lentidão terminou e os cinco tenants estão saudáveis.

Com a proteção aplicada, os passos 5 a 8 não acontecem, e o cenário acaba quando a fila está vazia e o nó de rajada saiu. Nos
dois casos há um limite de 40 min.

A regra de não remover nó com pod `Pending` não impede o passo 7: pods lentos para iniciar já têm nó e não contam como
falta de recurso.

**Lentidão do nó de rajada**, escolhida entre quatro combinações testadas. As outras deixavam menos de 4 min com três ou
mais tenants fora; esta deixa 12 min:

| Recurso | Valor |
|---|---|
| CPU do contêiner do nó (`docker update --cpus`) | 0,3 |
| Pausa do processo `containerd` | 10 s parado e 5 s ativo |

As pausas ficam bem abaixo de 30 s, a partir dos quais o kubelet considera o runtime fora e marca o nó como `NotReady`. O
nome do processo é comparado por inteiro, para não pausar também os `containerd-shim`.

O que o estudante vê é só um aviso: "vários Dagsters fora do ar". O resto ele descobre.

### Material de estudo

| Arquivo | Conteúdo |
|---|---|
| `docs/00-conceitos.md` | cada peça explicada para quem nunca viu |
| `docs/01-como-investigar.md` | roteiro de investigação, no Headlamp e no `kubectl`, com cada comando explicado |
| `docs/cenarios/01.md` | o aviso e uma ficha para preencher |
| `docs/dicas/01.md` | três dicas, da mais leve à mais direta |
| `docs/gabaritos/01.md` | causa, linha do tempo esperada, evidências e correção |

Depois do gabarito, o estudante roda `make reset` e `make protect`, repete o cenário e compara.

A proteção anota webserver, code location server, daemon, PgBouncer e Redis dos cinco tenants com `safe-to-evict: "false"`.
Os workers ficam sem anotação, porque retirá-los não derruba o tenant. Com isso os nós `base` não são removidos, só o de
rajada sai, e os tenants continuam no ar.

## Comandos

| Comando | O que faz |
|---|---|
| `make check` | confere ferramentas, portas e memória livre |
| `make up` | cria o cluster, publica as imagens e sobe tudo |
| `make status` | mostra a saúde de cada tenant pelo GraphQL |
| `make scenario-01` | inicia o incidente |
| `make protect` / `make unprotect` | aplica ou retira a proteção |
| `make reset` | encerra o cenário, retira a lentidão, recria dois nós `base`, remove o de rajada e devolve os pods aos nós `base`; mantém a proteção como estava |
| `make down` | apaga o cluster e o registry |

`make check` exige pelo menos 10 GB livres e interrompe o `make up` se não houver.

## Tratamento de erros

- Um cenário só começa no estado inicial descrito acima. Se não for o caso, diz o que falta e sugere `make reset`.
- Se um cenário for interrompido, o autoscaler para, e o limite de CPU e as pausas são retirados na saída. `make reset` faz
  o mesmo, caso o processo tenha sido morto.
- Todo passo que espera algo tem tempo limite e diz o que faltou.

## Testes

A validação acontece em dois lugares:

| Onde | O que testa |
|---|---|
| GitHub Actions | lint, validação dos manifestos com `kubeconform`, testes da decisão do autoscaler e um teste rápido com k3d e um tenant |
| GitHub Actions, sequência | a função de decisão recebe o cenário 01 inteiro, com e sem proteção, e precisa remover os nós certos na ordem certa |
| Computador de casa | cenário completo, tempos e consumo de memória |

## Critérios de aceite

1. `make up` leva do zero a cinco tenants saudáveis. Tempo e memória medidos vão para o README.
2. O cenário 01 deixa pelo menos três tenants fora, com pelo menos dois sintomas diferentes entre: 503 no webserver, code
   location inacessível e falha de conexão com o banco.
3. Tudo volta sem intervenção.
4. Com a proteção aplicada, os dois nós `base` permanecem e nenhum tenant cai.
5. `make down` não deixa contêiner, volume nem rede do laboratório.

## Riscos validados

Testados em 2026-12-29 no GitHub Actions, com Docker em ext4 e em btrfs, k3d v5.9.0 e k3s v1.35.12:

| Pergunta | Resultado |
|---|---|
| O limite de memória do k3d aparece como capacidade do nó? | sim, com o valor pedido |
| Um nó criado depois baixa imagens do registry local? | sim, em poucos segundos |
| O k3d funciona em btrfs? | sim. Não foi testado com disco criptografado; por segurança, o `make up` monta `/dev/mapper` nos nós quando o disco é btrfs |
| Pods acima do limite ficam `Pending`? | sim, com `Insufficient memory` |
| A lentidão mantém o nó `Ready`? | sim, em 3 min de pausas de 10 s a cada 15 s |

O teste também mostrou que o `k3d node create` copia as opções de um nó existente. Por isso label e taint são aplicados
depois, pelo `kubectl`.

**Consumo medido** no GitHub Actions: 5,2 GB em uso na máquina inteira com tudo no ar e 7,3 GB no pico da rajada.

## Fora da fase 1

- **Fase 2, monitoramento:** sensores simulados e Zabbix, com dependência entre alertas. O Zabbix roda fora do cluster, para continuar vendo quando o cluster falha.
- **Fase 3, outros defeitos:** só o PgBouncer fora, banco mudando de nó, imagem inexistente, disco cheio e falta de memória.

Cada fase terá a própria especificação.

## Referências

- [k3d: `node create`](https://k3d.io/stable/usage/commands/k3d_node_create/)
- [Cluster Autoscaler: FAQ](https://github.com/kubernetes/autoscaler/blob/master/cluster-autoscaler/FAQ.md)
- [KEDA: Redis Lists](https://keda.sh/docs/latest/scalers/redis-lists/)
- [Headlamp: instalação no cluster](https://headlamp.dev/docs/latest/installation/in-cluster/)
- [Dagster: Celery](https://docs.dagster.io/deployment/execution/celery)
