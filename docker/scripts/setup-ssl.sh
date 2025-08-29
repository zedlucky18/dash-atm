#!/bin/bash

DOMAIN="dash.britimorleste.tl"
EMAIL="admin@britimorleste.tl"

echo "🔒 Setting up SSL certificate for $DOMAIN..."

# Create certbot directory
sudo mkdir -p /var/www/certbot

# Stop any running nginx services
sudo systemctl stop nginx 2>/dev/null || true
sudo pkill nginx 2>/dev/null || true

# Stop any Docker containers using port 80/443
docker-compose down 2>/dev/null || true

# Generate SSL certificate
sudo certbot certonly \
    --standalone \
    --email $EMAIL \
    --agree-tos \
    --no-eff-email \
    --domains $DOMAIN

# Copy certificates to Docker nginx directory
sudo mkdir -p /home/luckymifta/dash-atm/docker/nginx/ssl

sudo cp /etc/letsencrypt/live/$DOMAIN/fullchain.pem /home/luckymifta/dash-atm/docker/nginx/ssl/
sudo cp /etc/letsencrypt/live/$DOMAIN/privkey.pem /home/luckymifta/dash-atm/docker/nginx/ssl/

# Set proper permissions
sudo chown -R $USER:$USER /home/luckymifta/dash-atm/docker/nginx/ssl/
chmod 644 /home/luckymifta/dash-atm/docker/nginx/ssl/fullchain.pem
chmod 600 /home/luckymifta/dash-atm/docker/nginx/ssl/privkey.pem

echo "✅ SSL certificate setup completed!"

# Setup auto-renewal
echo "📅 Setting up SSL certificate auto-renewal..."
(sudo crontab -l 2>/dev/null; echo "0 12 * * * /usr/bin/certbot renew --quiet && docker-compose -f /home/luckymifta/dash-atm/docker-compose.yml restart nginx") | sudo crontab -

echo "✅ SSL auto-renewal configured!"
echo ""
echo "🔍 Certificate files created:"
ls -la /home/luckymifta/dash-atm/docker/nginx/ssl/
