#!/bin/bash
# Setup Let's Encrypt certificates with certbot
# Requires DNS to be configured and port 80/443 accessible

set -e

DOMAIN="${1:-example.com}"
EMAIL="${2:-admin@example.com}"
RENEWAL_HOOK="${3:-./renew-cert-hook.sh}"

echo "🔐 Setting up Let's Encrypt certificate..."
echo "   Domain: $DOMAIN"
echo "   Email: $EMAIL"

# Check if domain is provided
if [ "$DOMAIN" = "example.com" ]; then
    echo "❌ Error: Please provide your domain as first argument"
    echo "   Usage: $0 your-domain.com your-email@example.com"
    exit 1
fi

# Create necessary directories
mkdir -p ./certs
mkdir -p ./letsencrypt

# Run certbot
echo "📝 Requesting certificate from Let's Encrypt..."
docker run --rm \
    -v "$(pwd)/letsencrypt:/etc/letsencrypt" \
    -v "$(pwd)/certs:/certs" \
    -p 80:80 \
    certbot/certbot certonly \
        --standalone \
        --email "$EMAIL" \
        --agree-tos \
        --non-interactive \
        -d "$DOMAIN" \
        -d "www.$DOMAIN"

# Copy certificates to certs directory
LETSENCRYPT_DOMAIN_PATH="./letsencrypt/live/$DOMAIN"
if [ -d "$LETSENCRYPT_DOMAIN_PATH" ]; then
    cp "$LETSENCRYPT_DOMAIN_PATH/fullchain.pem" ./certs/cert.pem
    cp "$LETSENCRYPT_DOMAIN_PATH/privkey.pem" ./certs/key.pem
    chmod 600 ./certs/key.pem
    chmod 644 ./certs/cert.pem
    echo "✅ Certificates installed!"
else
    echo "❌ Certificate generation failed"
    exit 1
fi

# Create renewal hook script
cat > renew-cert-hook.sh <<'EOF'
#!/bin/bash
# Called after certificate renewal
# Reloads Nginx inside the container

CONTAINER_NAME="nginx"

# Copy updated certificates
DOMAIN="$1"
LETSENCRYPT_DOMAIN_PATH="./letsencrypt/live/$DOMAIN"
cp "$LETSENCRYPT_DOMAIN_PATH/fullchain.pem" ./certs/cert.pem
cp "$LETSENCRYPT_DOMAIN_PATH/privkey.pem" ./certs/key.pem

# Reload Nginx
docker-compose exec -T nginx nginx -s reload
echo "Nginx reloaded with new certificates"
EOF

chmod +x renew-cert-hook.sh

echo ""
echo "🔄 Setup auto-renewal with cron:"
echo "   Add to crontab -e:"
echo "   0 2 * * * cd /path/to/project && certbot renew --quiet --post-hook './renew-cert-hook.sh $DOMAIN'"
echo ""
echo "📋 Certificate Details:"
certbot certificates --config-dir ./letsencrypt
echo ""
echo "✅ Ready! Run: docker-compose up"
