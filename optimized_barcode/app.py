from flask import Flask, render_template, request
import csv
import io
import base64
from barcode import get_barcode_class
from barcode.writer import ImageWriter
from PIL import Image, ImageDraw, ImageFont
import gc


app = Flask(__name__)

CODE128 = get_barcode_class("code128")

try:
    SKU_FONT = ImageFont.truetype("font/DejaVuSans-Bold.ttf", 28)
    TITLE_FONT = ImageFont.truetype("font/DejaVuSans-Bold.ttf", 20)
except:
    SKU_FONT = ImageFont.load_default()
    TITLE_FONT = ImageFont.load_default()


def split_lines(text, max_chars=40):

    words = text.split(" ")

    lines = []
    current = ""

    for word in words:

        if len(current) + len(word) + 1 > max_chars:
            lines.append(current)
            current = word
        else:
            if current:
                current += " "
            current += word

    if current:
        lines.append(current)

    return lines

def generate_barcode_image(sku, title):

    barcode = CODE128(sku, writer=ImageWriter())

    buffer = io.BytesIO()

    barcode.write(buffer, {
        "module_width": 0.9,
        "module_height": 30,
        "font_size": 0,
        "quiet_zone": 8,
        "dpi": 150
    })

    buffer.seek(0)

    barcode_img = Image.open(buffer).convert("RGB")

    padding = 40

    lines = split_lines(title)

    line_height = TITLE_FONT.getbbox("A")[3]

    title_height = (line_height + 10) * len(lines)

    new_height = barcode_img.height + padding + 60 + title_height + 40

    new_img = Image.new("RGB", (barcode_img.width, new_height), (255,255,255))

    new_img.paste(barcode_img, (0, padding))

    draw = ImageDraw.Draw(new_img)

    # SKU text
    bbox = SKU_FONT.getbbox(sku)
    sku_width = bbox[2] - bbox[0]

    sku_x = (new_img.width - sku_width) / 2
    sku_y = barcode_img.height + padding + 5

    draw.text((sku_x, sku_y), sku, font=SKU_FONT, fill="black")

    text_y = sku_y + 50

    for line in lines:

        bbox = TITLE_FONT.getbbox(line)

        text_width = bbox[2] - bbox[0]

        text_x = (new_img.width - text_width) / 2

        draw.text((text_x, text_y), line, font=TITLE_FONT, fill="black")

        text_y += (bbox[3] - bbox[1]) + 10

    final_buffer = io.BytesIO()

    new_img.save(final_buffer, format="PNG")

    final_buffer.seek(0)
    barcode_img.close()
    del barcode_img

    return final_buffer

def generate_pdf_barcode(sku, title, index):

    img_buffer = generate_barcode_image(sku, title)

    img = Image.open(img_buffer).convert("RGB")

    pdf_buffer = io.BytesIO()

    img.save(pdf_buffer, "PDF", resolution=150.0)

    pdf_buffer.seek(0)

    safe_name = "".join(c if c.isalnum() else "_" for c in sku)

    filename = f"{safe_name}_{index}.pdf"

    pdf_data = pdf_buffer.read()

    # MEMORY CLEANUP
    img.close()
    del img
    del img_buffer
    del pdf_buffer

    return filename, pdf_data
def read_csv(file_bytes):

    text = file_bytes.decode("utf-8-sig", errors="replace")

    stream = io.StringIO(text)

    reader = csv.reader(stream)

    next(reader, None)

    rows = []

    for row in reader:

        if not row or len(row) < 2:
            continue

        sku = row[0].strip()
        title = row[1].strip() if row[1] else ""

        if not sku or sku.lower() == "none":
            continue

        rows.append((sku, title))

    return rows

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():

    uploaded = request.files.get("file")

    if not uploaded:
        return "Upload file first"

    file_bytes = uploaded.read()

    rows = read_csv(file_bytes)

    if not rows:
        return "No data found"

    sku, title = rows[0]

    img_buffer = generate_barcode_image(sku, title)

    img_base64 = base64.b64encode(img_buffer.getvalue()).decode()

    return render_template(
        "index.html",
        preview="data:image/png;base64," + img_base64,
        sku=sku,
        title=title
    )


import zipfile
from flask import send_file

@app.route("/download", methods=["POST"])
def download():

    uploaded = request.files.get("file")

    if not uploaded:
        return "Upload file first"

    file_bytes = uploaded.read()

    rows = read_csv(file_bytes)

    zip_buffer = io.BytesIO()

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_STORED) as zip_file:

        for index, (sku, title) in enumerate(rows):

            filename, pdf_data = generate_pdf_barcode(sku, title, index)

            zip_file.writestr(filename, pdf_data)

            del pdf_data

            if index % 50 == 0 and index != 0:
                gc.collect()
                print("Generated:", index)

    zip_buffer.seek(0)

    gc.collect()

    return send_file(
        zip_buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name="barcodes.zip"
    )


if __name__ == "__main__":
    app.run(debug=True)