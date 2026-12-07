#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pypdf>=5", "textual>=0.60", "pillow"]
# ///
"""Anything PDF - a full-screen terminal app. Drag PDFs and images in, then merge them into one PDF,
convert each image to a PDF of its own, or compress PDFs to make them smaller.

Run:  python anything_pdf.py      (installs what it needs on first run)
"""
import io
import os
import shlex
import struct
import subprocess
import sys
from urllib.parse import unquote, urlparse

try:
    from PIL import Image, ImageOps
    from pypdf import PdfReader, PdfWriter
    from textual import events
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal, Vertical
    from textual.screen import ModalScreen
    from textual.widgets import Button, DataTable, Footer, Input, Label, OptionList, Static
    from textual.widgets.option_list import Option
    from textual.worker import get_current_worker
except ImportError:
    if os.environ.get("ANYTHING_PDF_SETUP"):
        sys.exit("Setup failed. Run:  pip install pypdf textual pillow")
    print("First run: setting up (this takes a few seconds)...")
    base = [sys.executable, "-m", "pip", "install", "--quiet", "pypdf", "textual", "pillow"]
    if subprocess.call(base) != 0 and subprocess.call(base + ["--user", "--break-system-packages"]) != 0:
        sys.exit("Setup failed. Run:  pip install pypdf textual pillow")
    os.environ["ANYTHING_PDF_SETUP"] = "1"
    sys.exit(subprocess.call([sys.executable] + sys.argv))


def parse_dropped(text):
    """Turn whatever the terminal pasted on drag-and-drop into a list of paths."""
    paths = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("& "):  # PowerShell prefixes dropped paths with "& "
            line = line[2:].strip()
        if not line:
            continue
        whole = os.path.expanduser(line.strip("'\""))
        if os.path.isfile(whole):  # one path, possibly with unescaped spaces
            paths.append(whole)
            continue
        try:
            parts = shlex.split(line, posix=(os.name != "nt"))
        except ValueError:
            parts = [line]
        for p in parts:
            p = p.strip("'\"")
            if p.startswith("file://"):
                p = unquote(urlparse(p).path)
                if os.name == "nt":
                    p = p.lstrip("/")
            paths.append(os.path.expanduser(p))
    return paths


def free_name(path):
    """Never overwrite: output.pdf -> output (2).pdf -> output (3).pdf ..."""
    stem, ext = os.path.splitext(path)
    n, out = 2, path
    while os.path.exists(out):
        out = f"{stem} ({n}){ext}"
        n += 1
    return out


IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")
# How to draw a JPEG for each EXIF orientation (a camera held sideways, a mirrored selfie...) so it shows upright.
# Each row is a PDF drawing matrix; the first, third and fifth numbers are in page widths, the others in page heights.
UPRIGHT = {1: (1, 0, 0, 1, 0, 0), 2: (-1, 0, 0, 1, 1, 0), 3: (-1, 0, 0, -1, 1, 1), 4: (1, 0, 0, -1, 0, 1),
           5: (0, -1, -1, 0, 1, 1), 6: (0, -1, 1, 0, 0, 1), 7: (0, 1, 1, 0, 0, 0), 8: (0, 1, -1, 0, 1, 0)}
LARGEST_PAGE = (612.0, 842.0)  # points; images bigger than this are scaled down to fit (holds Letter and A4)


def is_image(path):
    return path.lower().endswith(IMAGE_TYPES)


def frame_count(image):
    """Multi-page TIFFs give one page per frame; anything else is a single page."""
    return getattr(image, "n_frames", 1) if image.format == "TIFF" else 1


def count_pages(path):
    if is_image(path):
        try:
            with Image.open(path) as image:
                return frame_count(image)
        except Exception:
            raise ValueError("not a readable image") from None
    try:
        return len(PdfReader(path).pages)
    except Exception:
        if path.lower().endswith(".pdf"):
            raise
        raise ValueError("not a PDF or a supported image") from None


def open_pdf(path):
    """A reader for a PDF, or for an image converted to a PDF in memory."""
    return PdfReader(io.BytesIO(image_to_pdf(path)) if is_image(path) else path)


def write_pdf(paths, out):
    """Write every page of the given PDFs and images to one new PDF. Returns its page count."""
    writer = PdfWriter()
    for path in paths:
        try:
            for page in open_pdf(path).pages:
                writer.add_page(page)
        except Exception as error:
            raise ValueError(f"{os.path.basename(path)}: {error}") from None
    with open(out, "wb") as handle:
        writer.write(handle)
    return len(writer.pages)


# Compression levels: name, who it is for, sharpest picture kept (dots per inch on the page), JPEG quality.
LEVELS = {
    "small": ("Smallest", "for email and reading on screen", 100, 50),
    "balanced": ("Balanced", "a good default", 150, 70),
    "best": ("Best quality", "for printing", 220, 85),
}
PLAIN_COLORS = ("/DeviceRGB", "/DeviceGray", "/CalRGB", "/CalGray", "/ICCBased")


def shrink_picture(picture, longest, quality):
    """Scale one picture inside a PDF down to at most `longest` pixels and re-save it as a JPEG, if that is smaller.

    Pictures that could come out looking different are left exactly as they are: ones with transparency,
    unusual colours (CMYK, spot colours, palettes) or only black and white.
    """
    stored = picture.indirect_reference.get_object()
    colors = stored["/ColorSpace"] if "/ColorSpace" in stored else None
    colors = colors[0].get_object() if isinstance(colors, list) else colors
    if any(key in stored for key in ("/SMask", "/Mask", "/Decode")) or stored.get("/ImageMask") or colors not in PLAIN_COLORS:
        return
    image = picture.image
    if image is None or image.mode not in ("RGB", "L") or max(image.size) < 32:
        return
    scale = min(1.0, longest / max(image.size))
    if scale < 1:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    trial = io.BytesIO()
    image.save(trial, "JPEG", quality=quality)
    if trial.tell() < len(getattr(stored, "_data", b"")):
        picture.replace(image, quality=quality)


def compress_pdf(path, out, level, progress=lambda page, pages: None):
    """Write a smaller copy of a PDF. Text and drawings are untouched; pictures are scaled down and re-saved.

    Returns False, and writes nothing, when the copy would not be smaller than the original.
    """
    _, _, dpi, quality = LEVELS[level]
    writer = PdfWriter(clone_from=path)
    seen = set()
    for number, page in enumerate(writer.pages, 1):
        progress(number, len(writer.pages))
        longest = max(float(page.mediabox.width), float(page.mediabox.height)) / 72 * dpi
        for picture in page.images:
            reference = picture.indirect_reference
            if reference is None or reference.idnum in seen:  # drawn inline, or shared with an earlier page
                continue
            seen.add(reference.idnum)
            try:
                shrink_picture(picture, longest, quality)
            except Exception:
                pass  # a picture that cannot be read stays as it is
        page.compress_content_streams()
    writer.compress_identical_objects()
    buffer = io.BytesIO()
    writer.write(buffer)
    if buffer.tell() >= os.path.getsize(path):
        return False
    with open(out, "wb") as handle:
        handle.write(buffer.getvalue())
    return True


def file_size(count):
    for unit in ("bytes", "KB", "MB"):
        if count < 1024 or unit == "MB":
            return f"{count:.0f} {unit}" if unit == "bytes" else f"{count:.1f} {unit}"
        count /= 1024


def page_size(width, height, dpi):
    """Page size in points: the image at its own resolution, scaled down if it would not fit on paper."""
    try:
        dpi_x, dpi_y = (float(d) if 50 <= float(d) <= 5000 else 96.0 for d in dpi)
    except (TypeError, ValueError, ZeroDivisionError):
        dpi_x = dpi_y = 96.0
    width, height = width * 72 / dpi_x, height * 72 / dpi_y
    short, long = LARGEST_PAGE
    scale = min(1.0, long / max(width, height), short / min(width, height))
    return width * scale, height * scale


def jpeg_stream(image, path):
    """A JPEG goes into the PDF byte for byte when possible, so it is not compressed a second time."""
    orientation = image.getexif().get(0x0112, 1)
    if image.format == "JPEG" and image.mode in ("L", "RGB"):
        with open(path, "rb") as handle:
            data = handle.read()
    else:  # CMYK or multi-picture JPEGs: redraw upright and save again at high quality
        image, orientation = ImageOps.exif_transpose(image).convert("RGB"), 1
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=95, subsampling=0)
        data = buffer.getvalue()
    space = "/DeviceGray" if image.mode == "L" else "/DeviceRGB"
    header = f"/Width {image.width} /Height {image.height} /ColorSpace {space} /BitsPerComponent 8 /Filter /DCTDecode"
    return image.size, orientation, header, data


def png_stream(image):
    """Any other image is stored the way a PNG stores it, which is lossless."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "PA", "RGBa", "La") or "transparency" in image.info:
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image).convert("RGB")
    elif image.mode not in ("1", "L", "P", "RGB", "I;16"):
        image = image.convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    png, pos, data, palette = buffer.getvalue(), 8, b"", b""
    while pos < len(png):  # a PNG is a signature followed by chunks: length, type, data, checksum
        length, kind = struct.unpack(">I4s", png[pos:pos + 8])
        chunk = png[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, bits, color_type = struct.unpack(">IIBB", chunk[:10])
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"IDAT":
            data += chunk
        pos += 12 + length
    colors = 3 if color_type == 2 else 1
    space = {0: "/DeviceGray", 2: "/DeviceRGB"}.get(color_type) or \
        f"[/Indexed /DeviceRGB {len(palette) // 3 - 1} <{palette.hex()}>]"
    header = (f"/Width {width} /Height {height} /ColorSpace {space} /BitsPerComponent {bits} /Filter /FlateDecode "
              f"/DecodeParms << /Predictor 15 /Colors {colors} /BitsPerComponent {bits} /Columns {width} >>")
    return image.size, 1, header, data


def image_to_pdf(path):
    """Convert an image file to a PDF (as bytes) with one page per frame, keeping every pixel as it is."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]  # PDF objects, numbered from 1
    kids = []
    with Image.open(path) as image:
        for frame in range(frame_count(image)):
            image.seek(frame)
            dpi = image.info.get("dpi")
            if image.format in ("JPEG", "MPO"):
                (width, height), orientation, header, data = jpeg_stream(image, path)
            else:
                (width, height), orientation, header, data = png_stream(image)
            if orientation in (5, 6, 7, 8):  # stored on its side: size the page for the way it will be seen
                width, height, dpi = height, width, dpi[::-1] if dpi else None
            size = page_size(width, height, dpi)
            matrix = " ".join(f"{unit * size[i % 2]:.2f}" for i, unit in enumerate(UPRIGHT.get(orientation, UPRIGHT[1])))
            number = len(objects) + 1
            kids.append(f"{number} 0 R")
            draw = f"q {matrix} cm /Im Do Q".encode()
            objects += [
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size[0]:.2f} {size[1]:.2f}] "
                f"/Resources << /XObject << /Im {number + 2} 0 R >> >> /Contents {number + 1} 0 R >>".encode(),
                b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw),
                f"<< /Type /XObject /Subtype /Image {header} /Length {len(data)} >>\nstream\n".encode()
                + data + b"\nendstream",
            ]
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


class NameScreen(ModalScreen):
    """Asks what to call the merged file."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, folder, suggested="output.pdf"):
        super().__init__()
        self.folder = folder
        self.suggested = suggested

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Name the new PDF", id="dialog-title")
            yield Input(value=self.suggested, id="name")
            yield Label(f"Saves to {self.folder}", id="dialog-hint")
            with Horizontal(id="dialog-buttons"):
                yield Button("Merge", variant="success", id="ok")
                yield Button("Cancel", id="cancel")

    def on_mount(self):
        box = self.query_one(Input)
        box.focus()
        box.action_select_all() if hasattr(box, "action_select_all") else None

    def on_input_submitted(self, event):
        self.dismiss(event.value)

    def on_button_pressed(self, event):
        self.dismiss(self.query_one(Input).value if event.button.id == "ok" else None)

    def action_cancel(self):
        self.dismiss(None)


class CompressScreen(ModalScreen):
    """Asks how small to make the PDFs."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("How small?", id="dialog-title")
            yield OptionList(*(Option(f"{name:<14}{who}", id=key) for key, (name, who, _, _) in LEVELS.items()),
                             id="levels")
            yield Label("Pictures are scaled down and re-saved; text stays sharp.\n"
                        "Saved as new files; your originals are not changed.", id="dialog-hint")
            with Horizontal(id="dialog-buttons"):
                yield Button("Compress", variant="warning", id="ok")
                yield Button("Cancel", id="cancel")

    def on_mount(self):
        levels = self.query_one(OptionList)
        levels.highlighted = list(LEVELS).index("balanced")
        levels.focus()

    def on_option_list_option_selected(self, event):
        self.dismiss(event.option.id)

    def on_button_pressed(self, event):
        levels = self.query_one(OptionList)
        self.dismiss(list(LEVELS)[levels.highlighted or 0] if event.button.id == "ok" else None)

    def action_cancel(self):
        self.dismiss(None)


class AnythingPdf(App):
    TITLE = "Anything PDF"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { align: center top; }
    #main { width: 100%; max-width: 96; height: 100%; padding: 1 2; }
    #title { text-style: bold; color: $accent; }
    #subtitle { color: $text-muted; margin-bottom: 1; }
    #drop { height: 1fr; border: dashed $accent; content-align: center middle;
            text-align: center; color: $text-muted; }
    #table { height: 1fr; border: round $accent; }
    #status { height: auto; min-height: 1; margin-top: 1; }
    #buttons { height: 3; margin-top: 1; }
    #buttons Button { margin-right: 1; min-width: 9; }
    #gap { width: 1fr; }
    #merge { margin-right: 0; }
    NameScreen, CompressScreen { align: center middle; background: $background 60%; }
    #dialog { width: 64; height: auto; padding: 1 2; border: round $accent; background: $surface; }
    #dialog-title { text-style: bold; margin-bottom: 1; }
    #dialog-hint { color: $text-muted; margin: 1 0; }
    #dialog-buttons { height: 3; }
    #dialog-buttons Button { margin-right: 1; }
    #levels { height: auto; border: round $accent 50%; }
    """
    BINDINGS = [
        Binding("enter,m", "merge", "Merge", key_display="enter"),
        Binding("i", "convert", "Convert"),
        Binding("z", "compress", "Compress"),
        Binding("u,shift+up", "move(-1)", "Up", key_display="u"),
        Binding("d,shift+down", "move(1)", "Down", key_display="d"),
        Binding("delete,backspace,x", "remove", "Remove", key_display="del"),
        Binding("c", "clear", "Clear"),
        Binding("o", "open_folder", "Open folder", show=False),
        Binding("q,escape", "quit", "Quit", key_display="q"),
    ]

    def __init__(self, initial=()):
        super().__init__()
        self.files = []  # (path, page count)
        self.initial = list(initial)
        self.last_saved = None
        self.busy = False  # True while PDFs are being compressed in the background

    def compose(self) -> ComposeResult:
        with Vertical(id="main"):
            yield Static("Anything PDF", id="title")
            yield Static("Merge files into one PDF, turn images into PDFs, or make PDFs smaller.", id="subtitle")
            yield Static(
                "[b]Drag PDFs or images into this window[/b]\n\n"
                "Merge combines everything into one PDF, in the order shown.\n"
                "Convert turns each image into its own PDF.\n"
                "Compress makes each PDF smaller.",
                id="drop",
            )
            yield DataTable(id="table", cursor_type="row", zebra_stripes=True)
            yield Static("", id="status")
            with Horizontal(id="buttons"):
                yield Button("↑ Up", id="up")
                yield Button("↓ Down", id="down")
                yield Button("Remove", id="remove", variant="error")
                yield Button("Clear all", id="clear")
                yield Static(id="gap")
                yield Button("Convert", id="convert", variant="primary")
                yield Button("Compress", id="compress", variant="warning")
                yield Button("Merge", id="merge", variant="success")
        yield Footer()

    def on_mount(self):
        self.query_one(DataTable).add_columns("#", "File", "Pages", "Folder")
        for button in self.query("#buttons Button"):
            button.can_focus = False  # keep arrow keys on the list after a click
        self.show(self.add(self.initial) if self.initial else "")

    # ---- drag and drop: terminals deliver dropped files as pasted paths ----
    def on_paste(self, event: events.Paste):
        if self.busy or isinstance(self.screen, ModalScreen):
            return
        self.last_saved = None
        self.show(self.add(parse_dropped(event.text)), cursor=len(self.files) - 1)

    def add(self, paths):
        added, skipped = 0, []
        for path in paths:
            try:
                if not os.path.isfile(path):
                    raise ValueError("file not found")
                self.files.append((os.path.abspath(path), count_pages(path)))
                added += 1
            except Exception as error:
                skipped.append(f"{os.path.basename(path) or path} ({error})")
        notes = []
        if added:
            notes.append(f"[green]Added {added} file{'s' if added != 1 else ''}.[/]")
        if skipped:
            notes.append("[red]Skipped: " + ", ".join(skipped) + "[/]")
        return " ".join(notes)

    def show(self, message="", cursor=None):
        table = self.query_one(DataTable)
        keep = table.cursor_row if cursor is None else cursor
        table.clear()
        for i, (path, pages) in enumerate(self.files, 1):
            table.add_row(str(i), os.path.basename(path), str(pages), self.short(os.path.dirname(path)))
        has = bool(self.files)
        table.display = has
        self.query_one("#drop").display = not has
        if has:
            table.move_cursor(row=max(0, min(keep, len(self.files) - 1)))
            table.focus()
        total = sum(p for _, p in self.files)
        summary = (f"[dim]{len(self.files)} file{'s' if len(self.files) != 1 else ''}, "
                   f"{total} page{'s' if total != 1 else ''}. Drag in more any time.[/]") if has else ""
        self.query_one("#status").update(message or summary)
        for name in ("up", "down", "remove", "clear"):
            self.query_one(f"#{name}").disabled = self.busy or not has
        self.query_one("#convert").disabled = self.busy or not self.images()
        self.query_one("#compress").disabled = self.busy or not self.pdfs()
        self.query_one("#merge").disabled = self.busy or not self.ready()

    def ready(self):
        """Two or more files can be merged; a single image can be saved as a PDF on its own."""
        return len(self.files) > 1 or len(self.images()) == 1

    def images(self):
        return [path for path, _ in self.files if is_image(path)]

    def pdfs(self):
        return [path for path, _ in self.files if not is_image(path)]

    @staticmethod
    def short(folder):
        home = os.path.expanduser("~")
        return "~" + folder[len(home):] if folder.startswith(home) else folder

    # ---- actions ----
    def on_button_pressed(self, event):
        actions = {"up": lambda: self.action_move(-1), "down": lambda: self.action_move(1),
                   "remove": self.action_remove, "clear": self.action_clear,
                   "convert": self.action_convert, "compress": self.action_compress, "merge": self.action_merge}
        if event.button.id in actions:
            actions[event.button.id]()

    def on_data_table_row_selected(self, event):
        self.action_merge()

    def action_move(self, step):
        if self.busy:
            return
        row = self.query_one(DataTable).cursor_row
        target = row + step
        if self.files and 0 <= target < len(self.files):
            self.files[row], self.files[target] = self.files[target], self.files[row]
            self.show(cursor=target)

    def action_remove(self):
        if self.busy:
            return
        if self.files:
            row = self.query_one(DataTable).cursor_row
            name = os.path.basename(self.files.pop(row)[0])
            self.show(f"Removed {name}.", cursor=row)

    def action_clear(self):
        if self.busy:
            return
        self.files = []
        self.show()

    def action_merge(self):
        if self.busy:
            return
        if not self.ready():
            self.show("[yellow]Add at least two files to merge.[/]")
            return
        first = self.files[0][0]
        folder = os.path.dirname(first)
        suggested = "output.pdf" if len(self.files) > 1 else os.path.splitext(os.path.basename(first))[0] + ".pdf"
        self.push_screen(NameScreen(folder, suggested), lambda name: self.finish(folder, name))

    def finish(self, folder, name):
        if name is None:
            return
        name = os.path.basename(name.strip().strip("'\"")) or "output.pdf"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        out = free_name(os.path.join(folder, name))
        try:
            pages = write_pdf([path for path, _ in self.files], out)
        except Exception as error:
            self.show(f"[red]Merge failed: {error}[/]")
            return
        self.files, self.last_saved = [], out
        self.show(f"[green]✓ Saved {pages} page{'s' if pages != 1 else ''} to {self.short(out)}[/]\n[dim]Press o to open its folder, or drag in more files.[/]")

    def action_convert(self):
        """Give every image in the list a PDF of its own, saved beside the image. PDFs in the list are left alone."""
        if self.busy:
            return
        if not self.images():
            self.show("[yellow]Add an image to convert.[/]")
            return
        saved, failed = [], []
        for path in self.images():
            out = free_name(os.path.splitext(path)[0] + ".pdf")
            try:
                write_pdf([path], out)
                saved.append((path, out))
            except Exception as error:
                failed.append(str(error))
        done = {path for path, _ in saved}
        self.files = [(path, pages) for path, pages in self.files if path not in done]
        notes = []
        if len(saved) == 1:
            notes.append(f"[green]✓ Saved {self.short(saved[0][1])}[/]")
        elif saved:
            folders = {os.path.dirname(out) for _, out in saved}
            where = f" in {self.short(folders.pop())}" if len(folders) == 1 else ", each saved beside its image"
            notes.append(f"[green]✓ Converted {len(saved)} images to PDFs{where}[/]")
        if failed:
            notes.append("[red]Not converted: " + ", ".join(failed) + "[/]")
        if saved:
            self.last_saved = saved[0][1]
            notes.append("[dim]Press o to open the folder, or drag in more files.[/]")
        self.show("\n".join(notes))

    def action_compress(self):
        """Save a smaller copy of every PDF in the list, beside the original. Images in the list are left alone."""
        if self.busy:
            return
        if not self.pdfs():
            self.show("[yellow]Add a PDF to compress.[/]")
            return
        self.push_screen(CompressScreen(), self.start_compressing)

    def start_compressing(self, level):
        if level is None:
            return
        self.busy = True
        self.show("[dim]Compressing...[/]")
        paths = self.pdfs()
        self.run_worker(lambda: self.compress_all(paths, level), thread=True)

    def compress_all(self, paths, level):
        """Runs in the background so the window stays responsive; big scans can take a while."""
        worker = get_current_worker()
        saved, unchanged, failed = [], [], []
        for path in paths:
            name = os.path.basename(path)

            def progress(page, pages, name=name):
                if worker.is_cancelled:
                    raise InterruptedError
                self.call_from_thread(self.query_one("#status").update, f"[dim]Compressing {name}: page {page} of {pages}...[/]")

            out = free_name(os.path.splitext(path)[0] + " (compressed).pdf")
            try:
                if compress_pdf(path, out, level, progress):
                    saved.append((path, out))
                else:
                    unchanged.append(path)
            except InterruptedError:
                return
            except Exception as error:
                failed.append(f"{name} ({error})")
        self.call_from_thread(self.compressed, saved, unchanged, failed)

    def compressed(self, saved, unchanged, failed):
        self.busy = False
        done = {path for path, _ in saved} | set(unchanged)
        self.files = [(path, pages) for path, pages in self.files if path not in done]
        notes = []
        if saved:
            before = sum(os.path.getsize(path) for path, _ in saved)
            after = sum(os.path.getsize(out) for _, out in saved)
            what = os.path.basename(saved[0][0]) if len(saved) == 1 else f"{len(saved)} PDFs"
            notes.append(f"[green]✓ {what}: {file_size(before)} to {file_size(after)}, "
                         f"{round(100 * (1 - after / before))}% smaller[/]")
            notes.append(f"[green]Saved as {self.short(saved[0][1])}[/]" if len(saved) == 1 else
                         "[green]Each saved beside its original, with (compressed) in the name[/]")
            self.last_saved = saved[0][1]
        if unchanged:
            notes.append("[yellow]Already as small as this setting gets: "
                         + ", ".join(os.path.basename(path) for path in unchanged) + "[/]")
        if failed:
            notes.append("[red]Not compressed: " + ", ".join(failed) + "[/]")
        if saved:
            notes.append("[dim]Press o to open the folder, or drag in more files.[/]")
        self.show("\n".join(notes))

    def action_open_folder(self):
        if not self.last_saved:
            return
        folder = os.path.dirname(self.last_saved)
        try:
            if os.name == "nt":
                os.startfile(folder)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            self.show(f"Folder: {folder}")


if __name__ == "__main__":
    AnythingPdf(sys.argv[1:]).run()
