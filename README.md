# Anything PDF

A small terminal app that combines PDFs and images into one PDF. Drag your files into the window, put them in order, press Enter.

![The file list with three PDFs and a photo ready to merge](screenshots/2-list.png)

- **Drag and drop** files straight from Finder or File Explorer
- **Images too**: photos, scans and screenshots become pages, on their own or mixed in with PDFs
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

The first run takes a few seconds while it installs its three dependencies ([pypdf](https://pypi.org/project/pypdf/), [Textual](https://textual.textualize.io/) and [Pillow](https://pypi.org/project/pillow/)). If you would rather install them yourself, run `pip install -r requirements.txt` first.

If you use [uv](https://docs.astral.sh/uv/), `uv run anything_pdf.py` works with no setup at all.

## How to use it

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

## Controls

| Action | Key | Button |
| --- | --- | --- |
| Add files | Drag them into the window | |
| Select a file | `↑` `↓` | Click a row |
| Move file up | `Shift+↑` or `u` | ↑ Up |
| Move file down | `Shift+↓` or `d` | ↓ Down |
| Remove file | `Delete` or `x` | Remove |
| Clear the list | `c` | Clear all |
| Merge | `Enter` or `m` | Merge |
| Open the output folder | `o` | |
| Quit | `q` or `Esc` | |

## Images

- Each image becomes one page. A multi-page TIFF becomes one page per image inside it.
- To turn a single image into a PDF, drop it in and press Enter. The PDF is named after the image.
- Images are not recompressed. A JPEG is placed in the PDF exactly as it is, and other formats are stored losslessly. The one exception is a CMYK JPEG, which is converted to RGB at high quality.
- Photos taken with the phone held sideways come out the right way up.
- Transparent areas become white.
- The page takes the shape of the image, with no margins. A scan keeps its paper size (A4 or Letter); larger images such as photos and screenshots are scaled down to fit a sheet of paper.
- HEIC photos from an iPhone are not supported. Export them as JPEG first.

## Good to know

- If `output.pdf` already exists, the new file is saved as `output (2).pdf`.
- Pages are copied as they are, so text and image quality are unchanged.
- You can also pass files when starting the app: `python3 anything_pdf.py a.pdf photo.jpg`
- Drag and drop relies on your terminal pasting the path of a dropped file, which most terminals do (Terminal and iTerm2 on macOS, Windows Terminal, GNOME Terminal). If yours does not, paste or type the file paths instead.
- If `Shift+↑` does nothing in your terminal, use `u` and `d`.

## License

[MIT](LICENSE)
