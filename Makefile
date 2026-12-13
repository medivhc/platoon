PYTHON ?= python3
E2E_PROFILE ?= full
E2E_REPORT ?= docs/acceptance/p58-e2e-suite.md

.PHONY: help e2e e2e-quick e2e-json e2e-list

help:
	@printf '%s\n' \
		'make e2e        # 完整套件：journey + smoke + members + release' \
		'make e2e-quick  # 快速套件：smoke + members' \
		'make e2e-json   # 完整套件，输出 JSON 摘要' \
		'make e2e-list   # 只列出将要执行的命令' \
		'' \
		'变量：PYTHON=... E2E_PROFILE=full|quick E2E_REPORT=...'

e2e:
	$(PYTHON) scripts/e2e_suite.py --profile $(E2E_PROFILE) --report $(E2E_REPORT)

e2e-quick:
	$(PYTHON) scripts/e2e_suite.py --profile quick --report $(E2E_REPORT)

e2e-json:
	$(PYTHON) scripts/e2e_suite.py --profile full --json

e2e-list:
	$(PYTHON) scripts/e2e_suite.py --profile $(E2E_PROFILE) --list
