FROM python:3.14-slim

WORKDIR /app

# Dépendances système : graphviz (logigrammes), polices Liberation (métrique Arial, charte des livrables)
RUN apt-get update && apt-get install -y --no-install-recommends \
    graphviz fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Dépendances Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Navigateur sans interface des figures des spécifications (sfd/figures.py). S'il ne s'installe pas, le service
# démarre quand même : les documents gardent leurs figures de repli (Graphviz, tableaux).
RUN (python -m playwright install --with-deps --only-shell chromium && rm -rf /var/lib/apt/lists/*) \
    || echo "figures : navigateur non installé, repli Graphviz"

# Code source
COPY . .

# Port exposé (doit correspondre à PORT env var ou 8002 par défaut)
EXPOSE 8002

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8002}"]
