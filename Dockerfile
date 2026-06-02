FROM python:3.11-slim-bookworm

# Paquetes necesarios para sshuttle (iptables + iproute2) y SSH
RUN apt-get update && apt-get install -y --no-install-recommends \
    locales \
    openssh-client \
    ca-certificates \
    iptables \
    iproute2 \
    procps \
    python3 && \
    sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && \
    locale-gen && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

ENV LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8 \
    TERM=xterm-256color \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG BUILD_DATE
COPY . .
RUN if [ -z "$BUILD_DATE" ]; then BUILD_DATE="$(date -u +'%Y-%m-%d %H:%M UTC')"; fi && \
    printf '%s\n\nVERSION = "1.0.0"\nBUILD_DATE = "%s"\n' \
        '"""Metadatos de compilación (generados al construir la imagen Docker)."""' \
        "$BUILD_DATE" > /app/src/build_info.py

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
