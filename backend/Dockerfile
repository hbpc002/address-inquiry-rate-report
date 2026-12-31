FROM python:3.11-slim@sha256:673719e071ecf27434fd2635bbd8d00f49f4fdd81f243143438a42ced8bedf60

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY start.sh ./
COPY init_db.py import_data.py seed_field_annotations.py ./
RUN chmod +x start.sh

EXPOSE 8000

CMD ["/app/start.sh"]