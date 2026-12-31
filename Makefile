.PHONY: demo test
demo:
	python3 -m lab.routing
	python3 -m lab.demo
test:
	python3 -m unittest discover -v
