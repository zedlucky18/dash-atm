#!/bin/bash

echo "🐳 Starting ATM Dashboard Docker Deployment..."

# Check if .env file exists
if [ ! -f .env ]; then
    echo "❌ .env file not found! Please create it with required environment variables."
    exit 1
fi

# Check if SSL certificates exist
if [ ! -f docker/nginx/ssl/fullchain.pem ] || [ ! -f docker/nginx/ssl/privkey.pem ]; then
    echo "❌ SSL certificates not found. Please run setup-ssl.sh first."
    echo "Run: ./docker/scripts/setup-ssl.sh"
    exit 1
fi

# Pull latest code
echo "📡 Pulling latest code from GitHub..."
git pull origin main

# Create logs directory
mkdir -p logs

# Stop any existing containers
echo "🛑 Stopping existing containers..."
docker-compose down

# Build and start services
echo "📦 Building and starting services..."
docker-compose up --build -d

# Wait for services to be healthy
echo "⏳ Waiting for services to be ready..."
sleep 60

# Check service status
echo "📊 Checking service status..."
docker-compose ps

# Test endpoints
echo "🧪 Testing endpoints..."
sleep 10

# Test HTTP redirect
echo "Testing HTTP redirect..."
curl -I http://dash.britimorleste.tl 2>/dev/null | head -n 1

# Test HTTPS
echo "Testing HTTPS..."
curl -I https://dash.britimorleste.tl 2>/dev/null | head -n 1

# Test API endpoints
echo "Testing API endpoints..."
curl -I https://dash.britimorleste.tl/health 2>/dev/null | head -n 1

echo ""
echo "✅ Deployment completed!"
echo ""
echo "🌐 Access your application:"
echo "   Frontend: https://dash.britimorleste.tl"
echo "   Main API Docs: https://dash.britimorleste.tl/docs"
echo "   User API Docs: https://dash.britimorleste.tl/user-docs"
echo "   Health Check: https://dash.britimorleste.tl/health"
echo ""
echo "📝 Recent logs:"
docker-compose logs --tail=20
