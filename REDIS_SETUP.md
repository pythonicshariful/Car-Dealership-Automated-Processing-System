# 🚀 Redis Setup - Required for Production

## Why Redis is Required

Your app processes large PDFs which can take several minutes. Without Redis:
- ❌ Web requests timeout after 30 seconds on Render
- ❌ High CPU/memory usage blocks other requests
- ❌ Poor user experience

With Redis + Background Worker:
- ✅ Requests return immediately
- ✅ Processing happens in background (up to 10 minutes)
- ✅ Low memory footprint on web server
- ✅ Can handle multiple PDFs simultaneously

---

## Setup Steps (5 minutes)

### 1️⃣ Create Redis Instance

1. Go to https://dashboard.render.com
2. Click **"New +"** (top right corner)
3. Select **"Redis"**
4. Configure:
   ```
   Name: car-automation-redis
   Plan: Free (or Starter if you need more)
   Region: Same as your web service (check your web service settings)
   ```
5. Click **"Create Redis"**
6. Wait ~1 minute for deployment

### 2️⃣ Get Redis URL

1. Click on your newly created Redis instance
2. Find **"Internal Redis URL"** in the info section
3. It looks like: `redis://red-xxxxxxxxxxxx:6379`
4. Click the **copy icon** 📋

### 3️⃣ Configure Web Service

1. Go back to Render dashboard
2. Click on your **web service** (`car-dealership-automated-processing`)
3. Click **"Environment"** in left sidebar
4. Click **"Add Environment Variable"**
5. Enter:
   - **Key:** `REDIS_URL`
   - **Value:** (paste the URL you copied)
6. Click **"Save Changes"**

**Important:** Your service will automatically redeploy. Wait for it to complete (~2-3 minutes).

### 4️⃣ Verify

1. Wait for deployment to finish
2. Check logs - you should see: `✓ Redis connected successfully`
3. Upload a test PDF
4. Should see "PDF wird verarbeitet..." and auto-refresh when done

---

## Troubleshooting

### "Connection refused" error
- Make sure you copied the **Internal Redis URL** (not External)
- Verify the `REDIS_URL` environment variable is set correctly
- Ensure Redis instance is in the same region as web service

### Worker not processing jobs
- Check that `start.sh` is being used as the start command
- Look for worker logs in the service logs
- Verify Redis instance is running (green status on dashboard)

### Still timing out
- Check the logs for the actual error
- Increase `job_timeout` in `app.py` if needed (currently 10 minutes)
- Consider upgrading to a paid Render plan for more resources

---

## Cost

- **Redis Free Tier:** 25 MB storage, perfect for job queue
- **Upgrade if needed:** $7/month for 256 MB

The free tier is sufficient for most use cases since we're only storing job metadata, not the actual PDFs.
