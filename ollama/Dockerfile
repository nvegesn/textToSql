# Use Ollama base
FROM ollama/ollama:latest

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

# Default command
CMD ["serve"]