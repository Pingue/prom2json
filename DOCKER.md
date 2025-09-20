# Docker Deployment Guide

## Building the Image

```bash
# Build the Docker image
docker build -t prom2json .

# Build with a specific tag
docker build -t prom2json:v1.0 .
```

## Running with Docker

### Basic Usage

```bash
# Run with environment variables
docker run -d \
  --name prom2json \
  -p 8080:8080 \
  -e PROMETHEUS_URL=http://192.168.12.229:9090 \
  -e METRICS=player_position \
  -e INCLUDE_LABELS=name \
  -e MINUTES_BACK=60 \
  prom2json
```

### All Environment Variables

```bash
docker run -d \
  --name prom2json \
  -p 8080:8080 \
  -e PROMETHEUS_URL=http://192.168.12.229:9090 \
  -e METRICS=player_position,up \
  -e PORT=8080 \
  -e HOST=0.0.0.0 \
  -e MINUTES_BACK=1440 \
  -e REFRESH_INTERVAL=300 \
  -e STEP=60s \
  -e INCLUDE_LABELS=name,instance \
  -e VERBOSE=true \
  prom2json
```

## Using Docker Compose

### Default Configuration

```bash
# Start with default settings
docker-compose up -d

# View logs
docker-compose logs -f prom2json

# Stop
docker-compose down
```

### Custom Configuration

```bash
# Start the custom configuration
docker-compose --profile custom up -d prom2json-custom

# Or edit docker-compose.yml and run:
docker-compose up -d
```

### Environment File

Create a `.env` file for easier configuration:

```bash
# .env file
PROMETHEUS_URL=http://192.168.12.229:9090
METRICS=player_position,up
MINUTES_BACK=120
INCLUDE_LABELS=name,job
VERBOSE=true
```

Then run:
```bash
docker-compose up -d
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PROMETHEUS_URL` | *required* | Prometheus server URL |
| `METRICS` | *required* | Comma-separated metric names |
| `PORT` | `8080` | Server port |
| `HOST` | `0.0.0.0` | Server host |
| `MINUTES_BACK` | `1440` | Minutes to scrape back (24h) |
| `REFRESH_INTERVAL` | `300` | Data refresh interval (seconds) |
| `STEP` | `60s` | Prometheus query step |
| `INCLUDE_LABELS` | `""` | Comma-separated label names |
| `VERBOSE` | `false` | Enable verbose logging |

## Accessing the Service

Once running, access the service at:
- http://localhost:8080/ - Metrics data
- http://localhost:8080/health - Health check

### Query Parameters

You can still use query parameters to override defaults:
```bash
# Get last 30 minutes
curl "http://localhost:8080/?minutes-back=30"

# Different metrics
curl "http://localhost:8080/?metrics=up&include-labels=job"
```

## Production Deployment

### With Reverse Proxy

```bash
# Run behind nginx/traefik
docker run -d \
  --name prom2json \
  --network your-network \
  -e PROMETHEUS_URL=http://prometheus:9090 \
  -e METRICS=your_metrics \
  prom2json
```

### Health Checks

The container includes health checks:
```bash
# Check container health
docker ps
docker inspect prom2json | jq '.[0].State.Health'
```

### Logging

```bash
# View logs
docker logs prom2json

# Follow logs
docker logs -f prom2json

# With timestamps
docker logs -t prom2json
```

## Troubleshooting

### Common Issues

1. **Connection refused**: Check `PROMETHEUS_URL` is accessible from container
2. **Permission denied**: Container runs as non-root user
3. **Port conflicts**: Change the external port mapping

### Debug Mode

```bash
# Run in debug mode
docker run -it --rm \
  -e PROMETHEUS_URL=http://192.168.12.229:9090 \
  -e METRICS=up \
  -e VERBOSE=true \
  prom2json
```

### Interactive Shell

```bash
# Access container shell
docker exec -it prom2json /bin/bash

# Test connectivity from inside container
docker exec -it prom2json curl http://192.168.12.229:9090/api/v1/label/__name__/values
```
