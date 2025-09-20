#!/usr/bin/env python3
"""
Prometheus to JSON HTTP server

This program scrapes specified metrics from a Prometheus endpoint for the last 24 hours
and serves the results in JSON format via an HTTP server on a specified port.

Usage:
    python prom2json.py --prometheus-url <url> --metrics <metric1,metric2,...> --port <port> [options]
"""

import argparse
import json
import logging
import signal
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import List, Dict, Tuple
from urllib.parse import urlparse, parse_qs

import requests


def setup_logging(verbose: bool = False) -> None:
    """Setup logging configuration"""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )


def get_minutes_ago_timestamp(minutes: int) -> float:
    """Get the timestamp for N minutes ago"""
    now = datetime.now()
    minutes_ago = now - timedelta(minutes=minutes)
    return minutes_ago.timestamp()


def get_24_hours_ago_timestamp() -> float:
    """Get the timestamp for 24 hours ago (deprecated - use get_minutes_ago_timestamp)"""
    return get_minutes_ago_timestamp(24 * 60)


def scrape_prometheus_metric(prometheus_url: str, metric_name: str, 
                           start_time: float, end_time: float = None,
                           step: str = "60s", include_labels: List[str] = None) -> List[Tuple[float, Dict, float]]:
    """
    Scrape a specific metric from Prometheus for a time range
    
    Args:
        prometheus_url: Base URL of Prometheus server
        metric_name: Name of the metric to scrape
        start_time: Start timestamp
        end_time: End timestamp (defaults to now)
        step: Query resolution step
        include_labels: List of label names to include (if None, includes all labels)
        
    Returns:
        List of (timestamp, labels_dict, value) tuples
    """
    if end_time is None:
        end_time = time.time()
    
    # Construct the query URL
    query_url = f"{prometheus_url.rstrip('/')}/api/v1/query_range"
    
    params = {
        'query': metric_name,
        'start': start_time,
        'end': end_time,
        'step': step
    }
    
    try:
        logging.debug(f"Querying Prometheus: {query_url} with params: {params}")
        response = requests.get(query_url, params=params, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        
        if data['status'] != 'success':
            logging.error(f"Prometheus query failed: {data}")
            return []
        
        # Extract time series data
        result_data = []
        for result in data['data']['result']:
            metric_labels = result.get('metric', {})
            values = result.get('values', [])
            
            # Filter labels based on include_labels parameter
            if include_labels is not None:
                filtered_labels = {k: v for k, v in metric_labels.items() if k in include_labels}
            else:
                filtered_labels = metric_labels
            
            # Convert values to (timestamp, labels_dict, value) tuples
            for timestamp_str, value_str in values:
                try:
                    timestamp = float(timestamp_str)
                    value = float(value_str)
                    result_data.append((timestamp, filtered_labels, value))
                except ValueError as e:
                    logging.warning(f"Failed to parse value for {metric_name}: {e}")
                    continue
        
        logging.info(f"Retrieved {len(result_data)} data points for metric '{metric_name}'")
        return result_data
        
    except requests.RequestException as e:
        logging.error(f"Failed to query Prometheus for metric '{metric_name}': {e}")
        return []
    except json.JSONDecodeError as e:
        logging.error(f"Failed to parse Prometheus response for metric '{metric_name}': {e}")
        return []


def scrape_metrics(prometheus_url: str, metrics: List[str], 
                  start_time: float, step: str = "60s", include_labels: List[str] = None) -> Dict[str, List[Tuple[float, Dict, float]]]:
    """
    Scrape multiple metrics from Prometheus
    
    Args:
        prometheus_url: Base URL of Prometheus server
        metrics: List of metric names to scrape
        start_time: Start timestamp for scraping
        step: Query resolution step
        include_labels: List of label names to include (if None, includes all labels)
        
    Returns:
        Dictionary mapping metric names to lists of (timestamp, labels_dict, value) tuples
    """
    results = {}
    
    for metric in metrics:
        logging.info(f"Scraping metric: {metric}")
        metric_data = scrape_prometheus_metric(prometheus_url, metric, start_time, step=step, include_labels=include_labels)
        results[metric] = metric_data
    
    return results


class MetricsServer:
    """HTTP server that serves Prometheus metrics data in JSON format"""
    
    def __init__(self, prometheus_url: str, metrics: List[str], step: str = "60s", 
                 refresh_interval: int = 300, include_labels: List[str] = None, minutes_back: int = 1440):
        self.prometheus_url = prometheus_url
        self.metrics = metrics
        self.step = step
        self.refresh_interval = refresh_interval
        self.include_labels = include_labels
        self.minutes_back = minutes_back
        self.data = {}
        self.last_update = 0
        self.lock = threading.Lock()
        
    def update_data(self):
        """Update the metrics data from Prometheus"""
        try:
            start_time = get_minutes_ago_timestamp(self.minutes_back)
            new_data = scrape_metrics(self.prometheus_url, self.metrics, start_time, self.step, self.include_labels)
            
            with self.lock:
                self.data = new_data
                self.last_update = time.time()
                
            logging.info(f"Updated metrics data at {datetime.now()}")
            
        except Exception as e:
            logging.error(f"Failed to update metrics data: {e}")
    
    def get_data(self) -> Dict[str, List[Tuple[float, Dict, float]]]:
        """Get the current metrics data, updating if necessary"""
        current_time = time.time()
        
        # Update data if it's stale or doesn't exist
        if (current_time - self.last_update > self.refresh_interval) or not self.data:
            self.update_data()
        
        with self.lock:
            return self.data.copy()


class MetricsHTTPHandler(BaseHTTPRequestHandler):
    """HTTP request handler for serving metrics data"""
    
    def do_GET(self):
        """Handle GET requests"""
        # Parse URL and query parameters
        parsed_url = urlparse(self.path)
        query_params = parse_qs(parsed_url.query)
        
        if parsed_url.path == '/':
            self.serve_metrics(query_params)
        elif parsed_url.path == '/health':
            self.serve_health()
        elif parsed_url.path == '/metrics':
            self.serve_metrics(query_params)
        else:
            self.send_error(404, "Not Found")
    
    def serve_metrics(self, query_params: Dict[str, List[str]] = None):
        """Serve the metrics data as JSON with optional query parameters"""
        try:
            # Extract query parameters
            minutes_back = None
            metrics = None
            include_labels = None
            
            if query_params:
                # Get minutes-back parameter
                if 'minutes-back' in query_params:
                    try:
                        minutes_back = int(query_params['minutes-back'][0])
                    except (ValueError, IndexError):
                        self.send_error(400, "Invalid minutes-back parameter")
                        return
                
                # Get metrics parameter
                if 'metrics' in query_params:
                    try:
                        metrics = [m.strip() for m in query_params['metrics'][0].split(',')]
                    except IndexError:
                        self.send_error(400, "Invalid metrics parameter")
                        return
                
                # Get include-labels parameter
                if 'include-labels' in query_params:
                    try:
                        label_string = query_params['include-labels'][0]
                        if label_string:
                            include_labels = [l.strip() for l in label_string.split(',')]
                        else:
                            include_labels = []  # Empty list means no labels
                    except IndexError:
                        self.send_error(400, "Invalid include-labels parameter")
                        return
            
            # Use query parameters or fall back to server defaults
            if minutes_back is not None or metrics is not None or include_labels is not None:
                # Custom request - scrape fresh data
                actual_minutes_back = minutes_back if minutes_back is not None else self.server.metrics_server.minutes_back
                actual_metrics = metrics if metrics is not None else self.server.metrics_server.metrics
                actual_include_labels = include_labels if include_labels is not None else self.server.metrics_server.include_labels
                
                # Scrape fresh data with custom parameters
                start_time = get_minutes_ago_timestamp(actual_minutes_back)
                data = scrape_metrics(
                    self.server.metrics_server.prometheus_url,
                    actual_metrics,
                    start_time,
                    self.server.metrics_server.step,
                    actual_include_labels
                )
                
                logging.info(f"Served custom metrics request: {actual_metrics}, {actual_minutes_back}min back, labels: {actual_include_labels}")
            else:
                # Use cached data from server
                data = self.server.metrics_server.get_data()
                logging.info(f"Served cached metrics data to {self.client_address[0]}")
            
            # Convert to JSON
            json_data = json.dumps(data)
            
            # Send response
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(json_data)))
            self.send_header('Access-Control-Allow-Origin', '*')  # Allow CORS
            self.end_headers()
            self.wfile.write(json_data.encode('utf-8'))
            
        except Exception as e:
            logging.error(f"Error serving metrics: {e}")
            self.send_error(500, "Internal Server Error")
    
    def serve_health(self):
        """Serve health check endpoint"""
        try:
            health_data = {
                "status": "healthy",
                "last_update": self.server.metrics_server.last_update,
                "metrics_count": len(self.server.metrics_server.metrics),
                "data_points": sum(len(data) for data in self.server.metrics_server.get_data().values())
            }
            
            json_data = json.dumps(health_data, indent=2)
            
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(json_data)))
            self.end_headers()
            self.wfile.write(json_data.encode('utf-8'))
            
        except Exception as e:
            logging.error(f"Error serving health check: {e}")
            self.send_error(500, "Internal Server Error")
    
    def log_message(self, format, *args):
        """Override to use our logging system"""
        logging.info(f"{self.client_address[0]} - {format % args}")


class MetricsHTTPServer(HTTPServer):
    """Custom HTTP server that holds reference to metrics server"""
    
    def __init__(self, server_address, handler_class, metrics_server):
        super().__init__(server_address, handler_class)
        self.metrics_server = metrics_server


def main():
    parser = argparse.ArgumentParser(
        description='Scrape Prometheus metrics for the last 24 hours and serve via HTTP server',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Serve CPU and memory metrics from local Prometheus on port 8080 (last 24 hours)
    python prom2json.py --prometheus-url http://localhost:9090 \\
                       --metrics cpu_usage_seconds_total,memory_usage_bytes \\
                       --port 8080
    
    # Last 2 hours of data with specific labels
    python prom2json.py --prometheus-url http://prometheus:9090 \\
                       --metrics node_cpu_seconds_total \\
                       --port 3000 \\
                       --include-labels instance,job \\
                       --minutes-back 120
    
    # Last 30 minutes of data
    python prom2json.py --prometheus-url http://localhost:9090 \\
                       --metrics up \\
                       --port 8080 \\
                       --minutes-back 30
                       
    # Access the metrics at:
    #   http://localhost:8080/          (metrics data)
    #   http://localhost:8080/metrics   (metrics data)  
    #   http://localhost:8080/health    (health check)
        """
    )
    
    parser.add_argument(
        '--prometheus-url',
        required=True,
        help='URL of the Prometheus server (e.g., http://localhost:9090)'
    )
    
    parser.add_argument(
        '--metrics',
        required=True,
        help='Comma-separated list of metric names to scrape'
    )
    
    parser.add_argument(
        '--port',
        type=int,
        default=8080,
        help='Port to serve the HTTP server on (default: 8080)'
    )
    
    parser.add_argument(
        '--host',
        default='0.0.0.0',
        help='Host to bind the HTTP server to (default: 0.0.0.0)'
    )
    
    parser.add_argument(
        '--step',
        default='60s',
        help='Query resolution step (default: 60s)'
    )
    
    parser.add_argument(
        '--refresh-interval',
        type=int,
        default=300,
        help='Data refresh interval in seconds (default: 300)'
    )
    
    parser.add_argument(
        '--minutes-back',
        type=int,
        default=1440,
        help='Number of minutes to scrape back from now (default: 1440 = 24 hours)'
    )
    
    parser.add_argument(
        '--include-labels',
        help='Comma-separated list of label names to include in output (default: all labels)'
    )
    
    parser.add_argument(
        '--start-time',
        help='Custom start time (Unix timestamp). Defaults to 24 hours ago'
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose logging'
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Print JSON output once and exit (no server)'
    )
    
    args = parser.parse_args()
    
    setup_logging(args.verbose)
    
    # Parse metrics list
    metrics = [metric.strip() for metric in args.metrics.split(',')]
    logging.info(f"Will scrape {len(metrics)} metrics: {metrics}")
    
    # Parse include_labels list
    include_labels = None
    if args.include_labels:
        include_labels = [label.strip() for label in args.include_labels.split(',')]
        logging.info(f"Will include labels: {include_labels}")
    else:
        logging.info("Will include all labels")
    
    # Determine start time
    if args.start_time:
        try:
            start_time = float(args.start_time)
        except ValueError:
            logging.error("Invalid start time. Must be a Unix timestamp.")
            sys.exit(1)
    else:
        start_time = get_minutes_ago_timestamp(args.minutes_back)
    
    start_datetime = datetime.fromtimestamp(start_time)
    logging.info(f"Scraping data from: {start_datetime} ({args.minutes_back} minutes ago)")
    
    # Handle dry run mode
    if args.dry_run:
        try:
            metric_data = scrape_metrics(args.prometheus_url, metrics, start_time, args.step, include_labels)
            print(json.dumps(metric_data, indent=2))
            return
        except Exception as e:
            logging.error(f"Failed to scrape metrics: {e}")
            sys.exit(1)
    
    # Create metrics server
    metrics_server = MetricsServer(
        prometheus_url=args.prometheus_url,
        metrics=metrics,
        step=args.step,
        refresh_interval=args.refresh_interval,
        include_labels=include_labels,
        minutes_back=args.minutes_back
    )
    
    # Initial data load
    logging.info("Loading initial metrics data...")
    metrics_server.update_data()
    
    # Create HTTP server
    try:
        server = MetricsHTTPServer(
            (args.host, args.port),
            MetricsHTTPHandler,
            metrics_server
        )
        
        logging.info(f"Starting HTTP server on {args.host}:{args.port}")
        logging.info(f"Metrics available at:")
        logging.info(f"  http://{args.host}:{args.port}/")
        logging.info(f"  http://{args.host}:{args.port}/metrics")
        logging.info(f"Health check at:")
        logging.info(f"  http://{args.host}:{args.port}/health")
        logging.info(f"Data refresh interval: {args.refresh_interval} seconds")
        logging.info("Press Ctrl+C to stop the server")
        
        # Handle graceful shutdown
        def signal_handler(signum, frame):
            logging.info("Received shutdown signal, stopping server...")
            # Use a thread to shutdown the server to avoid blocking
            shutdown_thread = threading.Thread(target=server.shutdown)
            shutdown_thread.daemon = True
            shutdown_thread.start()
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        # Start server
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            logging.info("KeyboardInterrupt received, stopping server...")
        finally:
            server.server_close()
            logging.info("Server stopped")
        
    except OSError as e:
        if e.errno == 48:  # Address already in use
            logging.error(f"Port {args.port} is already in use")
        else:
            logging.error(f"Failed to start server: {e}")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Server error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()