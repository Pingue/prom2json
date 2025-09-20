# Prometheus to JSON HTTP Server

A command-line tool that scrapes specified metrics from a Prometheus endpoint for a configurable time period and serves the results in JSON format via an HTTP server.

## Features

- Scrapes multiple Prometheus metrics for a configurable time period (default: last 24 hours)
- Serves data via HTTP server on configurable port
- Outputs data in the requested JSON format: `{"metric_name_1": [(<timestamp>, {<label1>: <value1>}, <value>)], "metric_name_2": ...}`
- Automatic data refresh at configurable intervals
- Health check endpoint
- CORS support for web applications
- Configurable query resolution step
- Verbose logging support
- Dry-run mode for testing

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Basic Usage

```bash
# Start server on port 8080
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics cpu_usage_seconds_total,memory_usage_bytes \
                   --port 8080
```

### Advanced Usage

```bash
# Last 2 hours of data with specific labels
python prom2json.py --prometheus-url http://prometheus:9090 \
                   --metrics node_cpu_seconds_total,node_memory_MemTotal_bytes \
                   --port 3000 \
                   --host 127.0.0.1 \
                   --refresh-interval 120 \
                   --step 30s \
                   --include-labels instance,job \
                   --minutes-back 120 \
                   --verbose

# Last 30 minutes of data only
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics player_position \
                   --port 8080 \
                   --minutes-back 30

# Last 6 hours with specific labels
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics node_cpu_seconds_total \
                   --port 8080 \
                   --include-labels instance,cpu \
                   --minutes-back 360

# No labels at all (empty labels tuple)
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics up \
                   --port 8080 \
                   --include-labels ""

# Dry run to see output without starting server
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics up,prometheus_build_info \
                   --dry-run

# Custom start time (Unix timestamp)
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics cpu_usage_seconds_total \
                   --port 8080 \
                   --start-time 1695168000
```

## Command Line Options

- `--prometheus-url`: URL of the Prometheus server (required)
- `--metrics`: Comma-separated list of metric names to scrape (required)
- `--port`: Port to serve the HTTP server on (default: 8080)
- `--host`: Host to bind the HTTP server to (default: 0.0.0.0)
- `--minutes-back`: Number of minutes to scrape back from now (default: 1440 = 24 hours)
- `--step`: Query resolution step (default: 60s)
- `--include-labels`: Comma-separated list of label names to include in output (default: all labels)
- `--refresh-interval`: Data refresh interval in seconds (default: 300)
- `--start-time`: Custom start time as Unix timestamp (defaults to N minutes ago based on --minutes-back)
- `--verbose, -v`: Enable verbose logging
- `--dry-run`: Print JSON output once and exit (no server)

## HTTP Endpoints

Once the server is running, you can access:

- `http://localhost:8080/` - Metrics data in JSON format
- `http://localhost:8080/metrics` - Metrics data in JSON format (alias)
- `http://localhost:8080/health` - Health check and server status

### Query Parameters

You can customize the response using query parameters:

- `minutes-back=N` - Override how many minutes back to scrape (e.g., `?minutes-back=60`)
- `metrics=metric1,metric2` - Override which metrics to scrape (e.g., `?metrics=up,cpu_usage`)
- `include-labels=label1,label2` - Override which labels to include (e.g., `?include-labels=instance,job`)

#### Examples:

```bash
# Get last 30 minutes of specific metric
curl "http://localhost:8080/?minutes-back=30&metrics=player_position"

# Get specific metrics with only instance label
curl "http://localhost:8080/?metrics=up,node_cpu_seconds_total&include-labels=instance"

# Get last 2 hours with no labels
curl "http://localhost:8080/?minutes-back=120&include-labels="

# Combine all parameters
curl "http://localhost:8080/?minutes-back=60&metrics=player_position&include-labels=name"
```

## Output Format

The server outputs JSON in the exact format you requested:

```json
{
  "metric_name_1": [
    [1695168000.0, {"instance": "localhost:9090", "job": "prometheus"}, 0.5],
    [1695168060.0, {"instance": "localhost:9090", "job": "prometheus"}, 0.7],
    [1695168120.0, {"instance": "localhost:9090", "job": "prometheus"}, 0.3]
  ],
  "metric_name_2": [
    [1695168000.0, {"device": "/dev/sda1", "mountpoint": "/"}, 1024.0],
    [1695168060.0, {"device": "/dev/sda1", "mountpoint": "/"}, 1056.0],
    [1695168120.0, {"device": "/dev/sda1", "mountpoint": "/"}, 1088.0]
  ]
}
```

Each metric maps to an array of `[timestamp, labels_dict, value]` tuples, where:
- `timestamp` is the Unix timestamp (seconds since epoch)
- `labels_dict` is a dictionary of label names to values
- `value` is the metric value at that timestamp

### Health Check Response

```json
{
  "status": "healthy",
  "last_update": 1695168000.0,
  "metrics_count": 2,
  "data_points": 6
}
```

## Examples

### Common Prometheus Metrics

```bash
# System metrics on port 8080
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics node_cpu_seconds_total,node_memory_MemTotal_bytes,node_filesystem_size_bytes \
                   --port 8080

# Application metrics on port 3000
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics http_requests_total,http_request_duration_seconds \
                   --port 3000

# Prometheus self-monitoring
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics prometheus_notifications_total,prometheus_config_last_reload_successful \
                   --port 9999
```

### Using the Server

```bash
# Start the server
python prom2json.py --prometheus-url http://localhost:9090 \
                   --metrics up,node_cpu_seconds_total \
                   --port 8080

# In another terminal, fetch the default data
curl http://localhost:8080/

# Get last 30 minutes of player_position metric only
curl "http://localhost:8080/?minutes-back=30&metrics=player_position"

# Get specific metrics with custom labels
curl "http://localhost:8080/?metrics=up,cpu_usage&include-labels=instance,job"

# Check server health
curl http://localhost:8080/health

# Use with jq for pretty printing
curl -s "http://localhost:8080/?minutes-back=60&metrics=player_position&include-labels=name" | jq .
```

## Data Refresh

The server automatically refreshes data from Prometheus based on the `--refresh-interval` setting (default: 5 minutes). This ensures:

- Fresh data is always available
- Minimal load on the Prometheus server
- Consistent performance for clients

## Error Handling

The program includes comprehensive error handling:
- Network timeouts and connection errors
- Invalid Prometheus responses
- JSON parsing errors
- HTTP server binding failures
- Graceful shutdown on SIGINT/SIGTERM

All errors are logged with appropriate detail levels.

## Dependencies

- Python 3.6+
- requests library (see requirements.txt)

## Notes

- The server defaults to scraping data from the last 1440 minutes (24 hours) but this is configurable
- Time values in the output are Unix timestamps (seconds since epoch)
- The program uses Prometheus's `/api/v1/query_range` endpoint
- Default step size is 60 seconds (1 minute resolution)
- Server binds to all interfaces (0.0.0.0) by default for accessibility
- CORS headers are included to allow web application access
