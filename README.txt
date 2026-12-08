# Instagram Video Downloader (starter)

## What it does
- Persian RTL mobile-friendly page.
- Accepts public Instagram post/reel URLs.
- Uses yt-dlp on a separate Docker web service.
- Does not ask for Instagram credentials.

## Important limitations
- Instagram frequently changes access controls; public links may still fail or require login.
- Render Free services sleep after 15 minutes without traffic and can take about a minute to wake.
- Free hosting is not recommended for production and may have bandwidth limits.
- Browser downloads normally go to Downloads/Files. A website cannot silently force a file into a phone's Gallery; the user may need to move/save it to Movies or the gallery app.
- Use only content you own or have permission to download. Do not use this to bypass private-account access or other restrictions.

## Deploy
1. Upload this folder to a GitHub repository using the GitHub website (no terminal required).
2. In Render, choose New > Web Service and connect the repository.
3. Render should detect the Dockerfile. Select the Free plan.
4. After deployment, open the Render URL and test with a public post you are authorized to save.
5. The `/health` endpoint should return `{"status":"ok"}`.

## Put the page on your cPanel website
1. Upload `templates/index.html` content as a page on your cPanel site, and upload `static/style.css` and `static/app.js` into a folder such as `/instagram/`.
2. In the HTML, change the CSS/JS paths to `/instagram/style.css` and `/instagram/app.js`.
3. Immediately before loading `app.js`, add:
   `<script>window.DOWNLOADER_API_BASE = "https://YOUR-SERVICE.onrender.com";</script>`
4. In Render > Environment, set `ALLOWED_ORIGIN` to the exact origin of your website, for example `https://example.com` (no path and no trailing slash).
5. Replace the example Render URL and domain with your actual values. Do not use an unrestricted CORS wildcard.

You can also initially test the whole page directly on the Render URL before moving the frontend to cPanel.
