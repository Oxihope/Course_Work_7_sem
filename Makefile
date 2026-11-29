.PHONY: install install-dev run-api run-ui ingest test docker-up docker-down

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements-dev.txt

run-api:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run-ui:
	streamlit run ui/streamlit_app.py

ingest:
	python -m scripts.ingest_docs knowledge/reference_docs

test:
	pytest -q

docker-up:
	docker compose up --build

docker-down:
	docker compose down
