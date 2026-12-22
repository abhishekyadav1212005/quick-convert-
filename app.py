from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps

try:
    import fitz  # PyMuPDF
    FITZ_OK = True
except Exception:
    FITZ_OK = False

try:
    from pypdf import PdfReader, PdfWriter
    PYPDF_OK = True
except Exception:
    PYPDF_OK = False

st.set_page_config(
    page_title="Quick Convert",
    page_icon="🧰",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Theme is controlled by Streamlit's built-in theme config in .streamlit/config.toml.
st.markdown("""
<style>
    .block-container {max-width: 1180px; padding-top: 1.6rem; padding-bottom: 3rem;}
    [data-testid="stFileUploader"] section {border: 1.5px dashed var(--primary-color); border-radius: 14px;}
    .hero {padding: 1.3rem 1.4rem; border: 1px solid var(--secondary-background-color);
           border-radius: 18px; margin-bottom: 1rem;}
    .muted {color: var(--text-color); opacity: .72; font-size: .92rem;}
    div[data-testid="stMetric"] {border: 1px solid var(--secondary-background-color);
           border-radius: 12px; padding: 12px;}
    @media (max-width: 700px) {
      .block-container {padding-left: 1rem; padding-right: 1rem;}
      h1 {font-size: 1.8rem !important;}
    }
</style>
""", unsafe_allow_html=True)

def size_text(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{n/1024:.1f} KB"
    return f"{n/1024**2:.2f} MB"

def safe_stem(filename: str) -> str:
    return Path(filename).stem.replace("/", "_").replace("\\", "_") or "converted"

def download(data: bytes, filename: str, label: str = "Download file", mime: str = "application/octet-stream"):
    st.download_button(label, data=data, file_name=filename, mime=mime, use_container_width=True)

def make_zip(items: list[tuple[str, bytes]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in items:
            zf.writestr(name, data)
    return out.getvalue()

def image_to_pdf(uploaded_files, page_size: str, fit: str) -> bytes:
    pages = []
    for f in uploaded_files:
        f.seek(0)
        im = Image.open(f)
        im = ImageOps.exif_transpose(im)
        if getattr(im, "is_animated", False):
            im.seek(0)
        im = im.convert("RGB")
        if page_size == "Original image dimensions":
            pages.append(im.copy())
        else:
            if page_size == "A4":
                target = (1240, 1754)
            else:
                target = (1275, 1650)
            canvas = Image.new("RGB", target, "white")
            if fit == "Contain":
                im.thumbnail(target, Image.Resampling.LANCZOS)
                x, y = (target[0]-im.width)//2, (target[1]-im.height)//2
                canvas.paste(im, (x, y))
            else:
                ratio = max(target[0]/im.width, target[1]/im.height)
                resized = im.resize((round(im.width*ratio), round(im.height*ratio)), Image.Resampling.LANCZOS)
                x, y = (resized.width-target[0])//2, (resized.height-target[1])//2
                canvas = resized.crop((x, y, x+target[0], y+target[1]))
            pages.append(canvas)
    if not pages:
        raise ValueError("Upload at least one image.")
    out = io.BytesIO()
    pages[0].save(out, format="PDF", save_all=True, append_images=pages[1:], resolution=150)
    return out.getvalue()

def pdf_to_images(pdf_bytes: bytes, fmt: str, dpi: int) -> list[tuple[str, bytes]]:
    if not FITZ_OK:
        raise RuntimeError("PyMuPDF is not installed. Install requirements first.")
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    results = []
    matrix = fitz.Matrix(dpi/72, dpi/72)
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=matrix, alpha=(fmt == "PNG"))
        data = pix.tobytes("png" if fmt == "PNG" else "jpeg")
        results.append((f"page_{i+1}.{fmt.lower() if fmt != 'JPEG' else 'jpg'}", data))
    doc.close()
    return results

def merge_pdfs(files) -> bytes:
    if not PYPDF_OK:
        raise RuntimeError("pypdf is not installed.")
    writer = PdfWriter()
    for f in files:
        reader = PdfReader(io.BytesIO(f.getvalue()))
        for page in reader.pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()

def compress_pdf(pdf_bytes: bytes, level: str) -> bytes:
    # pypdf can remove some redundant structures and compress content streams.
    if not PYPDF_OK:
        raise RuntimeError("pypdf is not installed.")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        try:
            page.compress_content_streams()
        except Exception:
            pass
        writer.add_page(page)
    writer.add_metadata(reader.metadata or {})
    out = io.BytesIO()
    writer.write(out)
    result = out.getvalue()

    # Optional Ghostscript pass can recompress embedded images and usually yields better savings.
    gs = shutil.which("gs")
    if gs and level in ("Balanced", "Strong"):
        preset = "/ebook" if level == "Balanced" else "/screen"
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td)/"in.pdf", Path(td)/"out.pdf"
            src.write_bytes(result)
            cmd = [gs, "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5", "-dNOPAUSE",
                   "-dBATCH", "-dQUIET", f"-dPDFSETTINGS={preset}",
                   f"-sOutputFile={dst}", str(src)]
            run = subprocess.run(cmd, capture_output=True, text=True)
            if run.returncode == 0 and dst.exists() and dst.stat().st_size:
                result = dst.read_bytes()
    return result

def docx_to_pdf(docx_bytes: bytes, filename: str) -> bytes:
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office:
        raise RuntimeError("LibreOffice was not found. Install it (see README) for DOCX → PDF.")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / (safe_stem(filename) + ".docx")
        src.write_bytes(docx_bytes)
        outdir = Path(td) / "out"
        outdir.mkdir()
        proc = subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(src)],
                              capture_output=True, text=True, timeout=120)
        target = outdir / (src.stem + ".pdf")
        if proc.returncode != 0 or not target.exists():
            raise RuntimeError((proc.stderr or proc.stdout or "LibreOffice conversion failed.").strip())
        return target.read_bytes()

def pdf_to_docx(pdf_bytes: bytes, filename: str) -> bytes:
    try:
        from pdf2docx import Converter
    except Exception as e:
        raise RuntimeError("pdf2docx is unavailable. Install requirements and retry.") from e
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "source.pdf"
        dst = Path(td) / (safe_stem(filename) + ".docx")
        src.write_bytes(pdf_bytes)
        cv = Converter(str(src))
        try:
            cv.convert(str(dst), start=0, end=None)
        finally:
            cv.close()
        if not dst.exists():
            raise RuntimeError("PDF → DOCX conversion did not produce an output file.")
        return dst.read_bytes()

def remove_background(image_bytes: bytes) -> bytes:
    try:
        from rembg import remove
    except Exception as e:
        raise RuntimeError("Background removal package is unavailable. Install the optional rembg dependencies from README.") from e
    result = remove(image_bytes)
    if isinstance(result, bytes):
        return result
    out = io.BytesIO()
    result.save(out, format="PNG")
    return out.getvalue()

st.title("🧰 Quick Convert")
st.markdown('<div class="hero"><h3 style="margin:0 0 .35rem 0">Everyday file tools, in one place.</h3><div class="muted">Convert · Compress · Merge · Export — right from your browser.</div></div>', unsafe_allow_html=True)

with st.sidebar:
    st.header("Quick Convert")
    st.caption("Online file tools")
    st.info("Files are uploaded to this hosted app for processing. Avoid uploading sensitive files until this service has a privacy policy and security controls in place.")
    st.markdown("**Optional system tools**")
    st.caption("LibreOffice enables DOCX → PDF. Ghostscript improves PDF compression.")

tabs = st.tabs([
    "Image → PDF", "PDF → Images", "PDF tools", "DOCX ↔ PDF",
    "Background removal", "Bulk image compression"
])

with tabs[0]:
    st.subheader("Convert images into one PDF")
    files = st.file_uploader("Drop images here or browse", type=["png","jpg","jpeg","webp","bmp","tif","tiff"], accept_multiple_files=True, key="img_pdf")
    c1, c2 = st.columns(2)
    page_size = c1.selectbox("PDF page size", ["A4", "Letter", "Original image dimensions"])
    fit = c2.selectbox("Image placement", ["Contain", "Fill page"])
    if files and st.button("Create PDF", type="primary", key="create_pdf"):
        try:
            data = image_to_pdf(files, page_size, fit)
            st.success(f"Created PDF · {size_text(len(data))}")
            download(data, "images_to_pdf.pdf", "⬇️ Download PDF", "application/pdf")
        except Exception as e:
            st.error(str(e))

with tabs[1]:
    st.subheader("Export each PDF page as an image")
    pdf = st.file_uploader("Drop a PDF here", type=["pdf"], key="pdf_images")
    c1, c2 = st.columns(2)
    img_fmt = c1.selectbox("Image format", ["PNG", "JPEG"])
    dpi = c2.select_slider("Resolution", options=[96, 120, 150, 200, 250, 300], value=150)
    if pdf and st.button("Convert PDF to images", type="primary"):
        try:
            items = pdf_to_images(pdf.getvalue(), img_fmt, dpi)
            st.success(f"Exported {len(items)} page(s).")
            download(make_zip(items), "pdf_pages.zip", "⬇️ Download pages as ZIP", "application/zip")
        except Exception as e:
            st.error(str(e))

with tabs[2]:
    st.subheader("Merge PDFs")
    merge_files = st.file_uploader("Add PDFs in the order you want them merged", type=["pdf"], accept_multiple_files=True, key="merge")
    if merge_files:
        st.caption("Merge order follows the upload list. Re-upload if you need a different order.")
        if st.button("Merge PDFs", type="primary"):
            try:
                merged = merge_pdfs(merge_files)
                st.success(f"Merged {len(merge_files)} files · {size_text(len(merged))}")
                download(merged, "merged.pdf", "⬇️ Download merged PDF", "application/pdf")
            except Exception as e:
                st.error(str(e))
    st.divider()
    st.subheader("Compress a PDF")
    pdf_compress = st.file_uploader("Choose a PDF to compress", type=["pdf"], key="compress")
    level = st.selectbox("Compression level", ["Light", "Balanced", "Strong"],
                         help="Balanced/Strong use Ghostscript if installed. Without it, only structural stream compression is applied.")
    if pdf_compress and st.button("Compress PDF", type="primary"):
        try:
            before = pdf_compress.getvalue()
            after = compress_pdf(before, level)
            saved = (1 - len(after)/len(before))*100 if before else 0
            st.metric("Size change", f"{saved:.1f}%", f"{size_text(len(before))} → {size_text(len(after))}")
            if len(after) >= len(before):
                st.warning("This PDF did not get smaller. Some PDFs are already optimized; compression can occasionally increase file size.")
            download(after, "compressed.pdf", "⬇️ Download compressed PDF", "application/pdf")
        except Exception as e:
            st.error(str(e))

with tabs[3]:
    st.subheader("DOCX → PDF")
    docx = st.file_uploader("Choose a Word document", type=["docx"], key="docx_pdf")
    if docx and st.button("Convert DOCX to PDF", type="primary"):
        try:
            data = docx_to_pdf(docx.getvalue(), docx.name)
            download(data, f"{safe_stem(docx.name)}.pdf", "⬇️ Download PDF", "application/pdf")
        except Exception as e:
            st.error(str(e))
    st.divider()
    st.subheader("PDF → DOCX")
    pdfdoc = st.file_uploader("Choose a PDF", type=["pdf"], key="pdf_docx")
    st.caption("PDF → DOCX is an approximate layout reconstruction. Scanned PDFs need OCR and may not convert cleanly.")
    if pdfdoc and st.button("Convert PDF to DOCX", type="primary"):
        try:
            data = pdf_to_docx(pdfdoc.getvalue(), pdfdoc.name)
            download(data, f"{safe_stem(pdfdoc.name)}.docx", "⬇️ Download DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        except Exception as e:
            st.error(str(e))

with tabs[4]:
    st.subheader("Remove image background")
    st.caption("Exports a transparent PNG. First run may download an AI model, depending on the rembg setup.")
    bg_files = st.file_uploader("Drop PNG/JPG images here", type=["png","jpg","jpeg"], accept_multiple_files=True, key="bg")
    if bg_files and st.button("Remove backgrounds", type="primary"):
        outputs = []
        progress = st.progress(0)
        for i, f in enumerate(bg_files):
            try:
                data = remove_background(f.getvalue())
                outputs.append((f"{safe_stem(f.name)}_no_bg.png", data))
            except Exception as e:
                st.error(f"{f.name}: {e}")
            progress.progress((i+1)/len(bg_files))
        if outputs:
            st.success(f"Processed {len(outputs)} image(s).")
            if len(outputs) == 1:
                download(outputs[0][1], outputs[0][0], "⬇️ Download transparent PNG", "image/png")
            else:
                download(make_zip(outputs), "background_removed.zip", "⬇️ Download all as ZIP", "application/zip")

with tabs[5]:
    st.subheader("Compress images in bulk")
    st.caption("Drag multiple images into the uploader. All files are processed with the same settings.")
    bulk = st.file_uploader("Drop images here", type=["png","jpg","jpeg","webp","bmp","tif","tiff"], accept_multiple_files=True, key="bulk")
    c1, c2, c3 = st.columns(3)
    out_fmt = c1.selectbox("Output format", ["WEBP", "JPEG", "PNG"], index=0)
    quality = c2.slider("Quality", 10, 100, 82)
    max_width = c3.number_input("Max width (px; 0 = original)", min_value=0, value=0, step=100)
    if bulk and st.button("Compress images", type="primary"):
        results = []
        rows = []
        for f in bulk:
            try:
                im = Image.open(io.BytesIO(f.getvalue()))
                im = ImageOps.exif_transpose(im)
                if max_width and im.width > max_width:
                    h = round(im.height * max_width / im.width)
                    im = im.resize((int(max_width), h), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                if out_fmt == "JPEG":
                    if im.mode in ("RGBA", "LA"):
                        rgba = im.convert("RGBA")
                        bg = Image.new("RGB", rgba.size, "white")
                        bg.paste(rgba, mask=rgba.getchannel("A"))
                        im = bg
                    else:
                        im = im.convert("RGB")
                    im.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
                    ext = "jpg"
                elif out_fmt == "WEBP":
                    im.save(out, "WEBP", quality=quality, method=6)
                    ext = "webp"
                else:
                    im.save(out, "PNG", optimize=True)
                    ext = "png"
                data = out.getvalue()
                name = f"{safe_stem(f.name)}.{ext}"
                results.append((name, data))
                rows.append({"File": f.name, "Original": size_text(len(f.getvalue())), "Output": size_text(len(data)),
                             "Change": f"{(1-len(data)/len(f.getvalue()))*100:+.1f}%"})
            except Exception as e:
                st.error(f"{f.name}: {e}")
        if results:
            st.dataframe(rows, use_container_width=True, hide_index=True)
            download(make_zip(results), "compressed_images.zip", "⬇️ Download all compressed images", "application/zip")

st.divider()
st.caption("Quick Convert · Online file tools · Conversion quality and fidelity depend on the source file and output format.")
