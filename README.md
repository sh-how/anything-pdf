# Anything PDF

A small terminal app with three jobs: merge PDFs and images into one PDF, convert each image into a PDF of its own, or compress PDFs to make them smaller. Drag your files into the window and press a key.

![The file list with three PDFs and a photo ready to merge](screenshots/2-list.png)

- **Drag and drop** files straight from Finder or File Explorer
- **Merge**: PDFs, photos, scans and screenshots become one PDF, in the order you choose
- **Convert**: every image gets its own PDF, saved next to the image
- **Compress**: make large PDFs smaller, for email and upload limits
- **Keyboard or mouse**: every action has a key and a button
- **Safe**: your original files are never changed, and existing files are never overwritten
- **One file, no setup**: it installs what it needs the first time you run it

## Install

You need [Python](https://www.python.org/downloads/) 3.9 or newer. On Windows, tick "Add Python to PATH" in the installer.

Download [`anything_pdf.py`](anything_pdf.py), or clone the repo:

```
git clone https://github.com/sh-how/anything-pdf.git
cd anything-pdf
```

## Run

| macOS / Linux | Windows |
| --- | --- |
| `python3 anything_pdf.py` | `python anything_pdf.py` |

The first run takes a few seconds while it installs its three dependencies ([pypdf](https://pypi.org/project/pypdf/), [Textual](https://textual.textualize.io/) and [Pillow](https://pypi.org/project/pillow/)). If you would rather install them yourself, run `pip install -r requirements.txt` first. Compress needs pypdf 5 or newer.

If you use [uv](https://docs.astral.sh/uv/), `uv run anything_pdf.py` works with no setup at all.

## Merge files into one PDF

### 1. Drag your files into the window

Drop one file at a time or several together. PDFs and images (PNG, JPEG, TIFF, BMP, GIF, WebP) can be mixed.

![Empty window asking for PDFs or images](screenshots/1-drop.png)

### 2. Put them in order

Files are merged from top to bottom. Select a file with the arrow keys or a click, then move it up or down.

![Three PDFs and a photo in the list](screenshots/2-list.png)

### 3. Press Enter and name the file

The suggested name is `output.pdf`. Type your own, or press Enter again to keep it.

![Dialog asking for the name of the new PDF](screenshots/3-name.png)

### 4. Done

The new PDF is saved in the same folder as the first file in the list. Press `o` to open that folder.

![Confirmation showing where the new PDF was saved](screenshots/4-done.png)

## Convert images to PDFs

Use this when you want one PDF per image instead of one combined file.

### 1. Drag your images into the window

![Three images in the list](screenshots/5-images.png)

### 2. Press `i` or click Convert

Each image is saved as a PDF with the same name, in the same folder as the image: `taxi-receipt.jpg` becomes `taxi-receipt.pdf`. There is nothing to name and nothing to reorder.

![Confirmation that three images were converted](screenshots/6-converted.png)

Any PDFs in the list are left where they are, so you can still merge them afterwards.

## Compress PDFs

Use this when a PDF is too big to email or upload. It works best on scans and PDFs full of photos.

### 1. Drag your PDFs into the window, then press `z` or click Compress

Drop one PDF or several. Each one is compressed on its own; they are not merged.

### 2. Choose how small

| Level | Good for | Pictures are kept at |
| --- | --- | --- |
| Smallest | Email and reading on screen | 100 dots per inch |
| Balanced | Most uses; this is the default | 150 dots per inch |
| Best quality | Printing | 220 dots per inch |

![Dialog asking how small to make the PDF](screenshots/7-compress.png)

### 3. Done

Each PDF is saved as a new file beside the original, with `(compressed)` added to the name. The app shows how much smaller it got.

![Confirmation showing the size before and after](screenshots/8-compressed.png)

What to expect:

- Compressing lowers the quality of the pictures inside the PDF. Text and drawings are not touched and stay sharp.
- Your original file is never changed, so you can try another level if the result is not what you wanted.
- A PDF that is mostly text has little to gain. If the result would not be smaller, nothing is saved and the app says so.
- Pictures with transparency or print colours (CMYK), and black-and-white scans, are left exactly as they are.
- Bookmarks and the document title are kept.
- Images in the list are ignored; convert or merge them first.
- Large scans can take a while. The window shows which page it is on, and the other actions wait until it finishes.

## Controls

| Action | Key | Button |
| --- | --- | --- |
| Add files | Drag them into the window | |
| Select a file | `↑` `↓` | Click a row |
| Move file up | `u` or `Shift+↑` | ↑ Up |
| Move file down | `d` or `Shift+↓` | ↓ Down |
| Remove file | `Delete` or `x` | Remove |
| Clear the list | `c` | Clear all |
| Merge into one PDF | `Enter` or `m` | Merge |
| Convert each image to its own PDF | `i` | Convert |
| Compress each PDF | `z` | Compress |
| Open the output folder | `o` | |
| Quit | `q` or `Esc` | |

## Images

- Each image becomes one page. A multi-page TIFF becomes one page per image inside it.
- Merge and Convert treat images the same way; the only difference is one PDF for everything or one PDF per image.
- A single image can also go through Merge if you want to choose the name of its PDF.
- Images are not recompressed. A JPEG is placed in the PDF exactly as it is, and other formats are stored losslessly. The one exception is a CMYK JPEG, which is converted to RGB at high quality.
- Photos taken with the phone held sideways come out the right way up.
- Transparent areas become white.
- The page takes the shape of the image, with no margins. A scan keeps its paper size (A4 or Letter); larger images such as photos and screenshots are scaled down to fit a sheet of paper.
- HEIC photos from an iPhone are not supported. Export them as JPEG first.

## Good to know

- If `output.pdf` already exists, the new file is saved as `output (2).pdf`. Convert and Compress follow the same rule: `photo.pdf`, then `photo (2).pdf`.
- Merge and Convert copy pages as they are, so text and image quality are unchanged. Only Compress lowers picture quality.
- You can also pass files when starting the app: `python3 anything_pdf.py a.pdf photo.jpg`
- Drag and drop relies on your terminal pasting the path of a dropped file, which most terminals do (Terminal and iTerm2 on macOS, Windows Terminal, GNOME Terminal). If yours does not, paste or type the file paths instead.
- `Shift+↑` and `Shift+↓` also move a file, but some terminals do not pass them on. `u` and `d` always work.

## License

[MIT](LICENSE)
