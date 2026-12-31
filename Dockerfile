FROM python:3.12-slim
WORKDIR /app
COPY finance_copilot ./finance_copilot
COPY pyproject.toml README.md ./
# Local/demo use only: the API has no authentication and holds financial
# data. Do not publish this port on an untrusted network.
ENV FINANCE_HOST=0.0.0.0 FINANCE_PORT=8782 FINANCE_DATA=/data/finance.json
RUN mkdir -p /data && useradd --system --no-create-home appuser \
    && chown -R appuser /app /data
USER appuser
VOLUME ["/data"]
EXPOSE 8782
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8782/health', timeout=2)"
CMD ["python","-m","finance_copilot","serve","--seed-demo"]
