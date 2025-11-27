#!/bin/bash

# Start the RQ worker in the background
python worker.py &

# Start the Flask app with gunicorn
gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120
