.PHONY: run docker test

run:
	./run.sh

docker:
	docker compose up --build

test: 
	.venv/bin/python -m pytest
