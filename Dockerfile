FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server server
COPY scripts/live_sources.json scripts/live_sources.json
COPY web web
COPY store store
# the home page and every bathing water's default page, answered from the store now, for the seconds a waking machine
# spends opening it
RUN python server/precache.py
# the image's filesystem is thrown away on every restart, so the server can write to the store in place
ENV PORT=8080 PYTHONUNBUFFERED=1 STORE_RW=/app/store/upstream.rl
EXPOSE 8080
CMD ["python", "server/app.py"]
