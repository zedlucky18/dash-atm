#!/bin/bash

SERVICE=$1

if [ "$SERVICE" ]; then
    echo "🔄 Restarting service: $SERVICE"
    docker-compose restart $SERVICE
    docker-compose logs --tail=20 $SERVICE
else
    echo "🔄 Restarting all services..."
    docker-compose restart
    docker-compose ps
fi
