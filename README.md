# WeChef

Turns a public TikTok recipe collection into a printable PDF cookbook. Recipes, the web UI and the book are in French.

- Imports the collection's posts: videos and photo slideshows.
- Reads each recipe without AI, from the caption and from the text in slideshow images (local OCR, RapidOCR). Nothing is guessed: every post arrives as a draft to review, with its source texts (caption, TikTok subtitles, image text).
- Gemini is an on-demand backup only: « Compléter avec Gemini » in the editor (a recipe spoken aloud, another language). Anything it proposes that the source texts do not support is dropped.
- The dish photo is taken from the post; pick another one or upload your own.
- A small web UI to review and correct recipes.
- The book (cover, table of contents, one chapter per category, one recipe per page) is built with Typst.

## Installation

Python 3.12+, Node.js 20.19+, [uv](https://docs.astral.sh/uv/) and `ffmpeg` on PATH.

```bash
uv sync --locked --extra dev
# Web UI (React): build once, then after every change to frontend/
npm --prefix frontend ci && npm --prefix frontend run build
```

Copy `.env.example` to `.env` and fill it in:

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | optional: [Google AI Studio](https://aistudio.google.com/apikey) key for the Gemini backup |
| `GEMINI_MODEL` | backup model (default `gemini-3.5-flash-lite`) |
| `DATA_DIR` | folder for recipes and photos, outside git (e.g. `./data`) |
| `BOOK_TITLE` | book title (default `Mes recettes`) |

## Usage

1. Save recipes to a TikTok collection (it must be public).
2. Register the collection: « Collections » page of the UI (add, rename, pick the book chapter for its recipes, forget, sync one by one), or `wechef sync URL`, which stores it after a first import. Without a chapter, title keywords decide (`plat` by default).
3. From then on, the « Synchroniser » button on the recipe page, or `wechef sync` without an argument, goes through every collection and imports new posts only. Posts already imported or skipped are not reprocessed; a post in two collections is processed once.
4. `wechef serve`, then [http://127.0.0.1:8000](http://127.0.0.1:8000): review, correct, pick the photo, turn on « Recette vérifiée ». « Nouvelle recette » adds a recipe by hand, step by step; the photo comes from a link or an upload. On a phone, « Photographier une page » reads a printed recipe page by page (local OCR) and fills in the steps; « Lire avec Gemini » handles a handwritten or badly read recipe (one quota request), or paste the recipe text.
5. `wechef build --out book.pdf`, or the « Télécharger le livre (PDF) » button (« Livre » tab on a phone).

```bash
wechef sync [URL]              # import new posts from every stored collection, or from one (then stored)
wechef add URL                 # import a single post
wechef build --out book.pdf    # build the book
wechef serve                   # web UI on 127.0.0.1:8000
```

## Good to know

- Sync never uses Gemini. The free quota (per day and per model) only serves the Gemini buttons; when it runs out they say so, and nothing is lost.
- OCR downloads its models (~13 MB) into `DATA_DIR/ocr-models` on first use.
- A recipe deleted in the UI is not imported again (`DATA_DIR/skipped.json`). A post that is not a recipe also arrives as a draft: delete it.
- Data is plain files: `DATA_DIR/recipes/<id>/recipe.json`, `sources.json` (source texts), `photo.jpg`, `frames/`. Backing up `DATA_DIR` is enough.
- The app has no authentication and listens on 127.0.0.1 (see [Deployment](#deployment)).
- An antivirus with HTTPS inspection makes TikTok, Gemini and OCR model downloads fail with `CERTIFICATE_VERIFY_FAILED`. Turn off HTTPS inspection for `tiktokcdn-eu.com`, `googleapis.com` and `modelscope.cn`.

## Development

Python lives in `.venv/Scripts/python` on Windows, `.venv/bin/python` elsewhere.

```bash
python -m pytest -q            # offline tests
python -m pytest -q -m live    # real TikTok, OCR and Gemini calls (needs .env)
python -m ruff check . && python -m ruff format --check .
python -m mypy
npm --prefix frontend run check && npm --prefix frontend run lint && npm --prefix frontend test
npm --prefix frontend run dev  # Vite on http://127.0.0.1:5173, API proxied to :8000
```

The front end (`frontend/`, Vite + React) is served by FastAPI once built into `src/wechef/web/dist`. During development, run `wechef serve` and `npm --prefix frontend run dev` side by side.

## Deployment

- On the server: `uv sync --locked`, then `npm --prefix frontend ci && npm --prefix frontend run build`.
- Run `wechef serve --host 127.0.0.1 --port 8000` as a service, with the variables from `.env.example` and a persistent `DATA_DIR` outside the repository.
- Put it behind a reverse proxy with HTTPS and authentication: the app has none.
- Update: `git pull`, the same install commands, restart the service.

## License

[AGPL-3.0-or-later](LICENSE). A modified version offered over a network must publish its source code.
