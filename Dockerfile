# Railway / Render / Fly.io kabi bulut xizmatlari uchun.
# Ular https manzilni o'zi beradi — uni WEBAPP_URL o'zgaruvchisiga yozing.
# Bazani saqlash uchun doimiy diskni /data ga ulang.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 DATA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "bot.py"]
