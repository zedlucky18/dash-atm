#!/bin/bash

if [ "$1" ]; then
    echo "📝 Showing logs for service: $1"
    docker-compose logs -f $1
else
    echo "📝 Showing logs for all services:"
    echo "Available services: frontend, backend-main, backend-user, postgres, nginx"
    echo "Usage: ./docker/scripts/logs.sh [service-name]"
    echo ""
    docker-compose logs --tail=50
fi
