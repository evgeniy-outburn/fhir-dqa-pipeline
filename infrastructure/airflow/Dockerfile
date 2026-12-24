FROM apache/airflow:3.1.5-python3.12
COPY infrastructure/airflow/requirements.txt /tmp/pipeline-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==3.1.5" -r /tmp/pipeline-requirements.txt --constraint "${HOME}/constraints.txt"
