# AdVeto 运行入口
BATCH  ?= data/samples/batch-0801
RUN_ID ?= demo-20260814

.PHONY: demo packages deploy up clean help

help:              ## 显示本说明
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n",$1,$2}'

demo:              ## 运行确定性审查管线（零依赖，产出 out/ 运行证据）
	python3 scripts/run_pipeline.py --batch $(BATCH) --run-id $(RUN_ID)

demo-online:       ## 语义轨在线推理模式（需 .env 配置 LLM_*），产物写入 out-online/
	python3 scripts/run_pipeline.py --batch $(BATCH) --online

packages:          ## 从 skills/ 构建各 Worker 的 AgentTeams 自定义技能包（packages/*.zip）
	python3 scripts/build_packages.py

deploy: packages   ## 声明式部署到 AgentTeams（需已完成 AgentTeams 安装）
	bash install/agentteams-apply.sh -f agents/adveto-setup.yaml

up:                ## 启动本地数据栈（PG+pgvector；Nacos/Higress 见 docker-compose profile）
	docker compose up -d

clean:
	rm -rf data/samples/*/out packages
	find . -name __pycache__ -type d -exec rm -rf {} +
