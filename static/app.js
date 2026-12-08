const form = document.getElementById("downloadForm");
const input = document.getElementById("postUrl");
const button = document.getElementById("downloadBtn");
const statusBox = document.getElementById("status");
const pasteBtn = document.getElementById("pasteBtn");
// On a cPanel-hosted page, set window.DOWNLOADER_API_BASE to the Render URL
// before loading this file. Leave it empty when the page itself runs on Render.
const API_BASE = (window.DOWNLOADER_API_BASE || "").replace(/\/$/, "");

function setStatus(message, kind = "info") {
  statusBox.textContent = message;
  statusBox.className = `status ${kind}`;
}

pasteBtn.addEventListener("click", async () => {
  try {
    const value = await navigator.clipboard.readText();
    if (value) input.value = value.trim();
    else setStatus("متنی در کلیپ‌بورد پیدا نشد.", "info");
  } catch {
    setStatus("اجازه دسترسی به کلیپ‌بورد داده نشد؛ لینک را دستی وارد کنید.", "error");
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const url = input.value.trim();
  if (!url) return;

  button.disabled = true;
  button.querySelector(".btn-label").textContent = "در حال دریافت...";
  setStatus("در حال بررسی لینک و دریافت ویدئو؛ لطفاً این صفحه را نبندید.", "info");

  try {
    const response = await fetch(`${API_BASE}/api/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });

    if (!response.ok) {
      let message = "دریافت ویدئو انجام نشد.";
      try {
        const data = await response.json();
        if (data.error) message = data.error;
      } catch {}
      throw new Error(message);
    }

    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : "instagram-video.mp4";
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
    setStatus("فایل آماده شد. آن را در پوشه Downloads گوشی پیدا کنید.", "success");
  } catch (error) {
    setStatus(error.message || "خطای نامشخص رخ داد.", "error");
  } finally {
    button.disabled = false;
    button.querySelector(".btn-label").textContent = "دریافت ویدئو";
  }
});
