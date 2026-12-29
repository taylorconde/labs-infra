# Conceitos

Leia uma vez por inteiro, sem decorar. Volte aqui quando um nome aparecer na investigação.

## Kubernetes

Pense em uma empresa que aluga salas para equipes trabalharem.

| Termo | O que é | Na comparação |
|---|---|---|
| Contêiner | um programa empacotado com tudo de que precisa | uma pessoa com a própria mala de ferramentas |
| Pod | a menor unidade que o Kubernetes cria; tem um ou mais contêineres | uma mesa de trabalho |
| Nó (node) | a máquina onde os pods rodam | uma sala com espaço limitado |
| Cluster | o conjunto de nós | o prédio |
| Namespace | separação lógica dentro do cluster | a placa com o nome da equipe |
| Deployment | a ordem "mantenha N cópias deste pod no ar" | o contrato da equipe |
| ReplicaSet | quem cumpre essa ordem, criado pelo Deployment | o encarregado |
| StatefulSet | como o Deployment, para quem guarda dados, como bancos | a equipe com arquivo próprio |
| Service | endereço fixo que leva até os pods certos | o ramal da equipe |
| Ingress | regra que liga um endereço web a um Service | a recepção |
| Scheduler | escolhe em qual nó o pod vai rodar | quem distribui as salas |
| kubelet | o agente em cada nó, que inicia os contêineres | o zelador da sala |
| containerd | o programa que o kubelet usa para baixar imagens e criar contêineres | as mãos do zelador |

### Request e limit

- **Request** é a reserva. O scheduler só põe o pod em um nó com essa quantidade livre.
- **Limit** é o teto. Passar do limit de memória faz o contêiner ser encerrado (`OOMKilled`).

Um nó pode estar com 20% de uso real e mesmo assim cheio, porque a conta do scheduler usa os requests.

### Pool, label, taint e toleration

- **Label:** etiqueta. Aqui, `pool=base` diz a que grupo o nó pertence.
- **Taint:** aviso de "não entre" em um nó.
- **Toleration:** permissão do pod para ignorar esse aviso.

### Estados de um pod

| Estado | Significa | Onde olhar |
|---|---|---|
| `Pending` sem nó | não coube em nenhum nó | eventos do pod: `FailedScheduling` |
| `Init:0/1` | o contêiner de preparação ainda não terminou | log do init container |
| `ContainerCreating` | já tem nó, mas o contêiner não foi criado | eventos do pod e situação do nó |
| `Running` com `0/1` | o programa iniciou, mas ainda não responde | readiness e log |
| `Running` com `1/1` | tudo certo | |
| `CrashLoopBackOff` | inicia, cai e o Kubernetes espera cada vez mais para tentar de novo | log anterior do contêiner |
| `Terminating` | está sendo encerrado | |

### Probes

- **Startup:** já terminou de iniciar? Enquanto não, as outras esperam.
- **Readiness:** pode receber acesso? Se não, sai do Service, mas continua vivo.
- **Liveness:** está travado? Se sim, o Kubernetes reinicia o contêiner.

### Autoscaling

- **HPA:** muda o número de cópias de um pod.
- **KEDA:** alimenta o HPA com medidas de fora, como o tamanho de uma fila.
- **Cluster Autoscaler:** muda o número de nós. Cria quando há pod sem lugar e remove quando sobra espaço.

## Dagster

O Dagster organiza e executa rotinas de dados. Ele é formado por peças que rodam em pods separados.

| Peça | Papel | Se parar |
|---|---|---|
| Webserver | a tela e a API GraphQL | a tela não abre |
| Code location server | guarda o código dos jobs e responde por gRPC | a tela abre, mas o código aparece com erro |
| Daemon | dispara schedules e tira runs da fila | nada novo começa |
| PostgreSQL | guarda runs, eventos e schedules | quase tudo falha |
| PgBouncer | porteiro do banco: poucas conexões servem muita gente | o mesmo efeito do banco fora, com o banco saudável |

Palavras da tela: **job** é a rotina, **op** é um passo dela, **run** é uma execução, **schedule** é a agenda.

## Fila de trabalho

| Peça | Papel |
|---|---|
| Redis | guarda a fila de tarefas na memória |
| Celery worker | pega uma tarefa da fila e executa |

O caminho de um run neste laboratório:

```text
schedule -> daemon -> fila de runs -> Redis -> Celery worker -> PostgreSQL
```

## Ordem de subida

```text
PostgreSQL -> PgBouncer -> code location server -> webserver e daemon
Redis e PgBouncer -> Celery worker
```

Quem está à direita espera quem está à esquerda. Por isso, quando tudo está fora, procure **o primeiro parado**. Os outros
costumam ser consequência.
