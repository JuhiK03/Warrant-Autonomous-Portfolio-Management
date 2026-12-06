PY ?= python
.PHONY: run test serve stress docker clean

run:            ## end-to-end on sample data (standard library only, nothing to install)
	$(PY) run.py run

serve:          ## dashboard and live gate on http://127.0.0.1:8000
	$(PY) run.py serve

test:           ## unit, edge-case, adversarial and invariant tests
	$(PY) run.py test

stress:         ## 20 unseen markets
	$(PY) run.py stress --runs 20

docker:
	docker build -t warrant .
	docker run --rm -p 8000:8000 -v warrant-data:/app/out warrant python run.py serve

clean:
	rm -rf out .venv .pytest_cache
