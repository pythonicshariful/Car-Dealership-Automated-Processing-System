# Deployment Guide for Render

This guide explains how to deploy the Car Dealership Automation app with background worker support on Render.

## Prerequisites

1. A Render account
2. Your code pushed to a Git repository (GitHub, GitLab, etc.)

## Step 1: Create a Redis Instance

1. Go to your Render dashboard
2. Click **New** → **Redis**
3. Choose the **Free** plan (or paid if needed)
4. Give it a name (e.g., `car-automation-redis`)
5. Click **Create Redis**
6. Once created, copy the **Internal Redis URL** (it will look like `redis://red-xxxxx:6379`)

## Step 2: Deploy the Web Service

1. Go to your Render dashboard
2. Click **New** → **Web Service**
3. Connect your Git repository
4. Configure the service:
   - **Name**: `car-dealership-automation` (or your preferred name)
   - **Environment**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `bash start.sh`
   
5. Add Environment Variables:
   - Click **Add Environment Variable**
   - Add `REDIS_URL` with the value from Step 1 (the Internal Redis URL)
   - Add any other required environment variables (API keys, etc.)

6. Click **Create Web Service**

## Step 3: Verify Deployment

1. Wait for the deployment to complete
2. Open your app URL
3. Upload a test PDF
4. You should see "PDF wird verarbeitet..." message
5. The page will automatically refresh when processing is complete

## How It Works

- The `start.sh` script starts both the web server (gunicorn) and the worker (RQ) in the same service
- When a PDF is uploaded, it's enqueued to Redis
- The worker picks up the job and processes it in the background
- The frontend polls the `/job_status/<job_id>` endpoint every 2 seconds
- When complete, the page redirects to show the results

## Troubleshooting

### Worker not processing jobs
- Check the logs for the worker process
- Verify `REDIS_URL` is set correctly
- Ensure Redis instance is running

### Jobs timing out
- Increase the `job_timeout` in `app.py` (currently set to 10 minutes)
- Check if the PDF processing is failing

### Redis connection errors
- Verify the `REDIS_URL` environment variable
- Ensure the Redis instance is in the same region as your web service for best performance
