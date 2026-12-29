# Como investigar

Cinco perguntas, nesta ordem. Anote a resposta e a evidência antes de passar para a próxima.

Você pode fazer tudo no Headlamp (<http://headlamp.localhost:8080>, com o token de `make token`) ou no terminal. Treine os
dois.

## 1. É um só ou são vários?

```bash
make status
kubectl get pods -A
```

- `get pods`: lista pods.
- `-A`: de todos os namespaces. É a forma curta de `--all-namespaces`.

No Headlamp: **Workloads > Pods**, com todos os namespaces.

Um tenant fora aponta para a aplicação. Vários sem relação entre si, na mesma hora, apontam para algo que eles dividem.

## 2. Quem parou primeiro?

```bash
kubectl get pods -n tenant-a -o wide
```

- `-n tenant-a`: só este namespace.
- `-o wide`: mostra colunas a mais, como o nó (`NODE`).

Leia `READY`, `STATUS`, `RESTARTS`, `AGE` e `NODE`. Compare com a ordem de subida em [conceitos](00-conceitos.md) e ache a
primeira peça parada.

`AGE` conta uma história: se a aplicação existe há horas e o pod tem 3 minutos, ele foi recriado há 3 minutos. Por quê?

## 3. Por que está parado?

```bash
kubectl describe pod NOME -n tenant-a
kubectl logs NOME -n tenant-a --all-containers
kubectl logs NOME -n tenant-a --previous
```

- `describe`: mostra tudo sobre o pod. Os eventos ficam no fim.
- `logs`: mostra o que o programa escreveu.
- `--all-containers`: inclui os init containers.
- `--previous`: log da execução anterior, útil quando o contêiner reiniciou.

No Headlamp: abra o pod e veja **Events** e o botão de logs.

Sem log nenhum, o programa ainda nem começou. O problema está antes dele: imagem, nó ou espera por outra peça.

## 4. O que os afetados têm em comum?

```bash
kubectl get pods -A -o wide --sort-by=.spec.nodeName
kubectl get nodes -L pool
kubectl describe node NOME_DO_NO
```

- `--sort-by=.spec.nodeName`: agrupa os pods por nó.
- `-L pool`: mostra a label `pool` como coluna.
- `describe node`: traz condições, memória reservada, pods e eventos do nó.

Olhe também a idade (`AGE`) de cada nó.

## 5. O que mudou na hora em que começou?

```bash
kubectl get events -A --sort-by=.lastTimestamp
kubectl get events -A --field-selector reason=ScaleDown
```

- `get events`: o diário do cluster.
- `--sort-by=.lastTimestamp`: do mais antigo para o mais novo.
- `--field-selector`: filtra por um campo. Aqui, pelo motivo do evento.

Aqui os eventos duram 6 h. O padrão do Kubernetes é **1 h**: em um caso real, guarde-os logo no começo.

## Antes de concluir

- O horário da causa vem **antes** do horário do sintoma?
- A causa explica **todos** os afetados? E explica por que os outros não foram afetados?
- O que você viu e o que você deduziu? Escreva separado.

## Tabela rápida de sintomas

| O que aparece | O que quer dizer |
|---|---|
| HTTP 503 `no available server` | o Traefik respondeu, mas nenhum webserver está pronto |
| `DagsterUserCodeUnreachableError` ou gRPC `UNAVAILABLE` | o code location server não respondeu |
| `psycopg2.OperationalError` | falha ao conectar no banco; pode ser o PgBouncer |
| `Readiness probe failed` | o programa está vivo, mas não respondeu a tempo |
| `FailedScheduling` | nenhum nó tem espaço reservado suficiente |
