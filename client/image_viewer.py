# web_image_viewer.py 
import sys
import os

from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout
from PySide6.QtCore import QUrl, Qt, QEvent
from PySide6.QtWebEngineWidgets import QWebEngineView


class ImageViewer:
    """
    Web-based image gallery viewer that displays image contents from a directory URL.
    
    Usage:
        viewer = ImageViewer("http://127.0.0.1:8080/images/")
        viewer.run()
    """
    def __init__(self, url: str):
        """
        :param url: URL to a directory that supports directory listing (e.g., http://.../images/)
                    Must return either:
                    - HTML with <a href="..."> links (http.server style), OR
                    - JSON list of filenames (e.g., from a custom API).
        """
        if not isinstance(url, str) or not url.strip():
            raise ValueError("URL must be a non-empty string")
        self.url = url.rstrip('/') + '/'  # Ensure trailing slash

        # Create QApplication if needed
        self._app_initialized = False
        if QApplication.instance() is None:
            self._app = QApplication(sys.argv)
            self._app_initialized = True
        else:
            self._app = QApplication.instance()

        self.window = None

    def _create_html_gallery(self) -> str:
        """
        Returns an HTML page that automatically:
        1. Fetches the directory listing (via fetch)
        2. Parses <a> links (assuming server returns HTML)
        3. Filters for image files
        4. Renders them in a responsive grid
        """
        html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🖼️ Image Gallery</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background:#f5f5f5; margin:0; padding:20px; }}
  h1 {{ text-align:center; color:#333; margin-bottom:20px; }}
  .gallery {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:15px; }}
  .card {{ background:#fff; border-radius:12px; overflow:hidden; box-shadow:0 4px 12px rgba(0,0,0,0.1); transition:transform 0.2s; }}
  .card:hover {{ transform:scale(1.03); }}
  .card img {{ width:100%; height:200px; object-fit:cover; display:block; }}
  .card .name {{ padding:10px; font-size:14px; text-align:center; color:#555; word-break:break-all; }}
  .loading {{ text-align:center; font-size:18px; color:#666; margin-top:50px; }}
</style>
</head>
<body>
<h1>🖼️ Image Gallery</h1>
<div id="gallery" class="gallery"></div>
<div id="loading" class="loading">Loading images...</div>

<script>
(async () => {{
  const gallery = document.getElementById('gallery');
  const loading = document.getElementById('loading');
  const serverUrl = "{self.url}";
  
  try {{
    // Try fetch the directory listing as HTML (standard http.server format)
    let response = await fetch(serverUrl);
    if (!response.ok) throw new Error('Failed to fetch directory listing');
    let text = await response.text();
    
    // Parse HTML: extract all <a> hrefs (skip 'Parent Directory', files with no extension)
    const parser = new DOMParser();
    const doc = parser.parseFromString(text, 'text/html');
    const links = Array.from(doc.querySelectorAll('a[href]'));
    
    // Filter for image files (case-insensitive)
    const imageExtensions = ['jpg','jpeg','png','gif','webp','svg','bmp'];
    const imageLinks = links.filter(link => {{
      const href = link.getAttribute('href');
      return href && 
             href !== 'Parent Directory' && 
             href !== '/' &&
             !href.includes('?') &&
             imageExtensions.some(ext => href.toLowerCase().endsWith('.' + ext));
    }});

    if (imageLinks.length === 0) {{
      loading.innerText = 'No images found. Make sure server returns HTML directory listing.';
      return;
    }}

    // Render cards
    gallery.innerHTML = '';
    imageLinks.forEach(link => {{
      const href = new URL(link.getAttribute('href'), serverUrl).href;
      const name = link.textContent.trim();
      const card = document.createElement('div');
      card.className = 'card';
      card.innerHTML = `
        <a href="${{href}}" target="_blank">
          <img src="${{href}}" alt="${{name}}" loading="lazy">
        </a>
        <div class="name">${{name}}</div>
      `;
      gallery.appendChild(card);
    }});
    
    loading.style.display = 'none';
  }} catch (e) {{
    console.error('Error:', e);
    loading.innerText = 'Failed to load gallery: ' + e.message + 
                        '\\n\\n💡 Tip: Your server must return HTML directory listing (not JSON).';
  }}
}})();
</script>
</body>
</html>"""
        return html

    def run(self):
        """Run the viewer."""
        if self.window is None:
            self.window = QMainWindow()
            self.window.setWindowTitle("🖼️ Web Image Gallery")
            self.window.resize(1200, 800)

            central = QWidget()
            self.window.setCentralWidget(central)
            layout = QVBoxLayout(central)

            self.web_view = QWebEngineView()
            self.web_view.loadFinished.connect(lambda ok: self._handle_load_finished(ok))
            self.web_view.loadProgress.connect(lambda p: self._update_status(p))

            # Set initial HTML (gallery generator) instead of loading the raw URL
            self.web_view.setHtml(self._create_html_gallery(), QUrl(self.url))
            layout.addWidget(self.web_view)

        self.window.show()
        if self._app_initialized:
            return self._app.exec()
        else:
            return 0

    def _update_status(self, progress: int):
        """Optional: show loading progress"""
        if progress == 100:
            self.window.setWindowTitle("🖼️ Image Gallery (100%)")
        else:
            self.window.setWindowTitle(f"🖼️ Image Gallery ({progress}%)")

    def _handle_load_finished(self, ok: bool):
        """Handle load completion (if needed for error reporting)"""
        if not ok:
            print("❌ Failed to load HTML gallery", file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python web_image_viewer.py <url>")
        print("Example: python web_image_viewer.py http://localhost:8080/images/")
        sys.exit(1)

    viewer = ImageViewer(sys.argv[1])
    viewer.run()
