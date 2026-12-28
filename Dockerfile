# Start from a small image that already has Python
FROM python:3.13-slim
WORKDIR /app

# Install the libraries first, so rebuilds are faster
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# AWS certificate used to encrypt the database connection
ADD https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem /app/rds-ca.pem
ENV DB_SSL_CA=/app/rds-ca.pem

COPY application.py index.html logs.html ./
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--threads", "4", "application:application"]
