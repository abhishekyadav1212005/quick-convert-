# Quick Convert

A browser-based file utility website built with Streamlit.

## Included tools

- Images → multi-page PDF
- PDF → PNG/JPEG pages (ZIP download)
- Merge multiple PDFs
- PDF compression (pypdf structural compression; optional Ghostscript image recompression)
- DOCX → PDF (LibreOffice required)
- PDF → DOCX (pdf2docx; layout reconstruction is approximate)
- PNG/JPG background removal (optional rembg AI package)
- Bulk image compression to WEBP/JPEG/PNG
- Drag-and-drop file upload, responsive layout, dark theme

## Deploy online with Streamlit Community Cloud

1. Create a GitHub repository and upload this folder's contents.
2. Go to [Streamlit Community Cloud](https://share.streamlit.io/) and sign in with GitHub.
3. Click **Create app**, select the repository and branch, and use `app.py` as the entrypoint.
4. Click **Deploy**. Streamlit installs the Python packages in `requirements.txt` and the Linux packages in `packages.txt`.

The hosted app processes uploaded files on the deployment server, not on a visitor's computer. Add a privacy policy, authentication, upload limits, and abuse protection before sharing it publicly or accepting sensitive files.

## Run locally

Use Python 3.10–3.12 if possible. Some AI and PDF dependencies may lag behind the newest Python release.

### Ubuntu / Debian

```bash
sudo apt update
sudo apt install -y python3-venv libreoffice ghostscript
```

Extract the ZIP, open a terminal in the folder, then:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Open `http://localhost:8501`.

### Windows

Install Python 3.10–3.12 and LibreOffice. Optional: install Ghostscript.
In PowerShell, inside the extracted folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

## Background removal note

`rembg[cpu]` may take a while to install and may download a model the first time background removal runs. To skip this optional feature, remove the `rembg[cpu]>=2.0.57` line from requirements.txt and install the remaining packages. The rest of the app still works.

## Important limitations

- PDF compression is not guaranteed to reduce size. Without Ghostscript, pypdf mainly compresses page content streams; it does not aggressively recompress embedded images.
- Ghostscript's Balanced/Strong presets can reduce size more, but may lower image quality.
- PDF → DOCX is inherently imperfect. Complex layouts, columns, tables, equations, and scanned pages may need manual correction. Scanned PDFs require OCR for editable text; this starter does not include OCR.
- Background removal depends on an AI segmentation model and may not produce perfect edges for every image.
- Animated images are not a target workflow in this version.
- When deployed online, uploaded files are processed on the deployment server. Do not accept sensitive files without a privacy policy, authentication, upload limits, abuse protection, and a security review.

## Troubleshooting

- `libreoffice not found`: install LibreOffice and restart the terminal.
- `fitz` import error: reinstall `PyMuPDF`.
- `rembg` install failure: remove the optional rembg line and use other tools; background removal will be disabled until installed.
- For large PDFs, lower the PDF-to-image DPI to reduce memory use and output size.
