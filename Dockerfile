FROM python:3.12-slim
WORKDIR /code
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY agent ./agent
COPY benchmarks ./benchmarks
COPY docs/example_guidelines.pdf ./docs/example_guidelines.pdf
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
