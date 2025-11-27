# 🚀 Quick Setup: Upstash Redis (Free Alternative)

Since Render doesn't have Redis in your plan, use **Upstash** - it's free and takes 2 minutes to set up!

## Step 1: Create Upstash Account

1. Go to https://upstash.com/
2. Click **"Get Started"** or **"Sign Up"**
3. Sign up with GitHub, Google, or email (it's free!)

## Step 2: Create Redis Database

1. After login, click **"Create Database"**
2. Configure:
   - **Name:** `car-automation`
   - **Type:** Choose **Regional** (free tier)
   - **Region:** Choose closest to your Render region (e.g., US East if your Render is in Oregon/Ohio)
   - **TLS:** Keep enabled
3. Click **"Create"**

## Step 3: Get Connection URL

1. Your database will be created instantly
2. On the database page, find **"REST API"** section
3. Look for **"UPSTASH_REDIS_REST_URL"** - this is what you need
4. **IMPORTANT:** You need the **Redis URL**, not the REST URL
5. Scroll down to find **"Redis URL"** or click **"Details"** tab
6. Copy the URL that starts with `rediss://` (note the double 's' for secure)

## Step 4: Add to Render

1. Go to your Render dashboard
2. Click on your web service
3. Go to **Environment** tab
4. Click **"Add Environment Variable"**
5. Add:
   - **Key:** `REDIS_URL`
   - **Value:** Paste the `rediss://...` URL from Upstash
6. Click **"Save Changes"**

Render will auto-redeploy!

## Step 5: Verify

After deployment:
1. Check logs for: `✓ Redis connected successfully`
2. Upload a PDF
3. Should work without timeout!

---

## Free Tier Limits

- **10,000 commands/day** (plenty for your use case)
- **256 MB storage** (more than enough for job queue)
- **No credit card required**

---

## Alternative: Redis Cloud

If you prefer Redis Labs:
1. Go to https://redis.com/try-free/
2. Sign up (30MB free)
3. Create database
4. Get connection string
5. Add to Render as `REDIS_URL`

---

**Current Status:**
- ✅ Procfile fixed (worker will now start)
- ⏳ Waiting for Redis URL from Upstash
- Once you add `REDIS_URL`, everything will work!
