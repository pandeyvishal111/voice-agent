#!/bin/bash
# Generate self-signed SSL certificates for local testing
# For production, use Let's Encrypt certificates instead

set -e

SSL_DIR="./certs"
CERT_FILE="$SSL_DIR/cert.pem"
KEY_FILE="$SSL_DIR/key.pem"
DOMAIN="${1:-localhost}"
DAYS="${2:-365}"

echo "🔐 Generating self-signed SSL certificate..."
echo "   Domain: $DOMAIN"
echo "   Valid for: $DAYS days"

# Create SSL directory if it doesn't exist
mkdir -p "$SSL_DIR"

# Generate self-signed certificate
openssl req -x509 \
    -newkey rsa:4096 \
    -keyout "$KEY_FILE" \
    -out "$CERT_FILE" \
    -days "$DAYS" \
    -nodes \
    -subj "/CN=$DOMAIN/O=Ultravox/C=US"

# Set restrictive permissions
chmod 600 "$KEY_FILE"
chmod 644 "$CERT_FILE"

echo "✅ Certificate generated successfully!"
echo ""
echo "📁 Files created:"
echo "   Certificate: $CERT_FILE"
echo "   Private Key: $KEY_FILE"
echo ""
echo "⚠️  IMPORTANT NOTES:"
echo "   - This is a self-signed certificate for TESTING ONLY"
echo "   - Browsers will show security warnings"
echo "   - For production, use Let's Encrypt (see TLS_SETUP.md)"
echo ""
echo "🚀 To use with Docker:"
echo "   1. Build: docker-compose build"
echo "   2. Run:   docker-compose up"
echo "   3. Access: https://localhost (accept cert warning)"
