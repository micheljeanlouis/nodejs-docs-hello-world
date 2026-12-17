FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY workload-picker/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY workload-picker/app.py ./
COPY workload-picker/aws_picker.py ./
COPY workload-picker/validation.py ./
COPY workload-picker/templates/ ./templates/
COPY workload-picker/static/ ./static/
COPY workload-picker/workload_templates/ ./workload_templates/

USER 10001:10001
EXPOSE 8080
CMD ["waitress-serve", "--listen=0.0.0.0:8080", "app:app"]
