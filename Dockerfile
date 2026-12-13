# Flask page + ML scripts (Flask sayfası + ML betikleri)
FROM python:3.12-slim
WORKDIR /srv
COPY ml/requirements.txt ml/requirements.txt
RUN pip install --no-cache-dir -r ml/requirements.txt
COPY ml ml
COPY app app
ENV HOST=0.0.0.0 PORT=5050
EXPOSE 5050
CMD ["python", "app/app.py"]
