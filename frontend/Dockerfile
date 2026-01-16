# Dockerfile

FROM python:3.10

# Copy your Zscaler root certificate
# COPY zscalercert.cer /usr/local/share/ca-certificates/zscaler-root.crt

# Trust the Zscaler cert and patch certifi
# RUN apt-get update && apt-get install -y \
#     ca-certificates \
#     curl \
#     python3-certifi \
#     && update-ca-certificates \
#     && cp /etc/ssl/certs/ca-certificates.crt /usr/lib/python3/dist-packages/certifi/cacert.pem

# ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt

# Upgrade pip and install Python dependencies
#RUN pip install --upgrade pip
#RUN pip install --trusted-host pypi.org --trusted-host pypi.python.org --trusted-host=files.pythonhosted.org -r requirements.txt

# Copy local wheels into the container


COPY requirements.txt .
# Install everything from local files
#RUN pip install --no-index --find-links=./wheels -r requirements.txt
RUN pip install --trusted-host pypi.org --trusted-host pypi.python.org --trusted-host=files.pythonhosted.org --default-timeout=100  -r requirements.txt

# Copy and launch your Streamlit app
WORKDIR /app
COPY app.py .

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
