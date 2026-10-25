FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
RUN adduser --disabled-password --gecos '' investigator
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
RUN mkdir /service/data && chown -R investigator:investigator /service
USER investigator
EXPOSE 8018
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8018"]
