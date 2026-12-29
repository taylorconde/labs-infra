.DEFAULT_GOAL := help
COMMANDS := check up status scenario-01 protect unprotect reset down token
.PHONY: help test $(COMMANDS)

help:
	@echo "check         confere ferramentas, portas e memória livre"
	@echo "up            cria o cluster e sobe tudo"
	@echo "status        mostra a saúde de cada Dagster"
	@echo "token         gera o token de acesso ao Headlamp, válido por 12 h"
	@echo "scenario-01   inicia o incidente"
	@echo "protect       aplica a proteção contra remoção de nós"
	@echo "unprotect     retira a proteção"
	@echo "reset         volta ao estado inicial"
	@echo "down          apaga o cluster e o registry"
	@echo "test          roda os testes que não precisam de cluster"

$(COMMANDS):
	@uv run --quiet labs $@

test:
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest -q
