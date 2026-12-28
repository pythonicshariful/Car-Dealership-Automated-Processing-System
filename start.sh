#!/bin/bash
# Synchronous Flask app — no background worker / Redis required.
exec gunicorn app:app --bind "0.0.0.0:${PORT:-5000}" --workers 2 --timeout 600
