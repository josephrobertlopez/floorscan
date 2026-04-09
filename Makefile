.PHONY: install test test-smoke test-adversarial test-gpu lint clean download-testdata download-model

install:
	pip install -e ".[dev]"

download-testdata:
	huggingface-cli download manycore-research/SpatialLM-Testset \
		--repo-type dataset --local-dir data/SpatialLM-Testset

download-model:
	huggingface-cli download manycore-research/SpatialLM1.1-Qwen-0.5B \
		--local-dir models/SpatialLM1.1-Qwen-0.5B

test:
	behave features/

test-smoke:
	behave features/ --tags=@smoke

test-unit:
	behave features/ --tags=@unit

test-adversarial:
	behave features/ --tags=@adversarial

test-gpu:
	behave features/ --tags=@gpu

test-accuracy:
	behave features/ --tags=@accuracy

test-integration:
	behave features/ --tags=@integration

lint:
	ruff check src/ features/

env-check:
	python -c "import torch; assert torch.cuda.is_available(), 'No CUDA'; print(f'GPU: {torch.cuda.get_device_name(0)}'); print(f'VRAM: {torch.cuda.get_device_properties(0).total_memory/1e9:.1f}GB')"
	python -c "import open3d; print(f'Open3D: {open3d.__version__}')"
	nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

clean:
	rm -rf output/ build/ dist/ *.egg-info
	find . -name __pycache__ -exec rm -rf {} +
