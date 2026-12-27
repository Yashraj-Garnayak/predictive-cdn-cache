# One command per job, so the Jenkinsfile stays short: each stage just calls `make <target>`.
# Run `make help` to see them all.

PY      ?= .venv/bin/python
# From inside the Jenkins container use HOST=host.docker.internal
HOST    ?= localhost
REGION  ?= CDN-edge-eag
TF      := terraform -chdir=infra
VM_RG    = $(shell $(TF) output -raw resource_group 2>/dev/null)
VM_NAME  = $(shell $(TF) output -raw vm_name 2>/dev/null)
VM_IP    = $(shell $(TF) output -raw public_ip 2>/dev/null)

.PHONY: help install lint test cdn-local replay smoke infra-init infra-plan infra-up infra-down infra-stop infra-start infra-ssh infra-copy-data

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

# ---------- build and test (what CI runs on every push) ----------
install:  ## create .venv and install the project with dev tools
	python3 -m venv .venv
	$(PY) -m pip install -q -e ".[dev]"

lint:  ## static checks (ruff)
	$(PY) -m ruff check .

test:  ## all unit tests, JUnit report in reports/junit.xml for Jenkins
	$(PY) -m pytest -q --junitxml=reports/junit.xml

# ---------- the CDN replica ----------
cdn-local:  ## run origin (8090) + LRU edge (8081) + Predictive edge (8082) without Docker; Ctrl-C stops
	trap 'kill 0' EXIT; \
	$(PY) -m uvicorn pcache.cdn.origin:app --port 8090 & \
	ORIGIN_URL=http://localhost:8090 CACHE_POLICY=LRU $(PY) -m uvicorn pcache.cdn.edge:app --port 8081 & \
	ORIGIN_URL=http://localhost:8090 CACHE_POLICY=Predictive $(PY) -m uvicorn pcache.cdn.edge:app --port 8082 & \
	wait

replay:  ## replay real traffic against the edges on HOST (fails if an edge disagrees with the in-memory policy)
	$(PY) -m pcache.cdn.replay --region $(REGION) --edge http://$(HOST):8081 --edge http://$(HOST):8082 \
	  --sample 0.01 --max-hours 4 --warmup-hours 2

smoke:  ## quick health check of the running services on HOST (use after a deploy)
	@for port in 8081 8082; do \
	  curl -fsS --max-time 5 http://$(HOST):$$port/health && echo "  <- :$$port ok" || exit 1; \
	done

# ---------- Azure (needs: az login, infra/terraform.tfvars) ----------
infra-init:  ## download the Terraform provider
	$(TF) init

infra-plan: infra-init  ## show what Terraform would create or change
	$(TF) plan -out=tfplan

infra-up: infra-plan  ## create or update the VM (asks before applying)
	@read -p "Apply this plan? [y/N] " ok && [ "$$ok" = y ]
	$(TF) apply tfplan
	@$(TF) output

infra-down:  ## delete everything Terraform created
	$(TF) destroy

infra-stop:  ## switch the VM off and stop paying for it (disk stays)
	az vm deallocate -g $(VM_RG) -n $(VM_NAME)

infra-start:  ## switch the VM on again
	az vm start -g $(VM_RG) -n $(VM_NAME)

infra-ssh:  ## log in to the VM
	ssh azureuser@$(VM_IP)

infra-copy-data:  ## copy the request data to the VM (data/ is not in git)
	ssh azureuser@$(VM_IP) mkdir -p predictive-cdn-cache/data
	scp data/requests_hourly.csv data/cachemon_titles.csv azureuser@$(VM_IP):predictive-cdn-cache/data/
