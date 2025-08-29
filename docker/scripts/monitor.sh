#!/bin/bash

echo "📊 ATM Dashboard System Status"
echo "=============================="

# Check container status
echo "🐳 Container Status:"
docker-compose ps

echo ""
echo "💾 Disk Usage:"
df -h /

echo ""
echo "📈 Memory Usage:"
free -h

echo ""
echo "🔄 Recent Container Logs (last 10 lines):"
docker-compose logs --tail=10

echo ""
echo "🌐 SSL Certificate Status:"
if [ -f docker/nginx/ssl/fullchain.pem ]; then
    openssl x509 -in docker/nginx/ssl/fullchain.pem -text -noout | grep "Not After"
else
    echo "SSL certificate not found"
fi

echo ""
echo "📡 Network Test:"
curl -s -o /dev/null -w "HTTPS Status: %{http_code}\n" https://dash.britimorleste.tl/health 2>/dev/null || echo "Connection failed"

