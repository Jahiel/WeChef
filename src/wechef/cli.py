import argparse
import io
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from wechef.book.build import BookError, build_book
from wechef.config import Settings, get_settings
from wechef.media import extract_frames
from wechef.models import Category
from wechef.ocr import RapidOcr
from wechef.sources import PostRef, SourceError, TikTokSource, post_ref, validate_tiktok_url
from wechef.store import RecipeStore
from wechef.sync import (
    ImageReader,
    PostSource,
    SyncLock,
    SyncLocked,
    SyncSnapshot,
    collection_chapters,
    sync_videos,
    unique_refs,
)


def _run_sync(
    settings: Settings,
    refs: list[PostRef],
    source: PostSource,
    reader: ImageReader,
    chapters: dict[str, Category] | None = None,
) -> int:
    store = RecipeStore(settings.data_dir)
    with SyncLock(settings.data_dir):
        report = sync_videos(refs, store, source, reader, extract_frames, chapters=chapters)
    snapshot = report.snapshot()
    _print_summary(snapshot)
    return 1 if snapshot.counts["failed"] else 0


def _print_summary(snapshot: SyncSnapshot) -> None:
    counts = snapshot.counts
    print(
        f"{counts['imported']} importée(s) à relire, {counts['known']} déjà connue(s), "
        f"{counts['failed']} échec(s)."
    )
    for result in snapshot.results:
        if result.status == "failed":
            print(f"  échec {result.post_id or result.url} : {result.message}")


def _sync(args: argparse.Namespace, settings: Settings) -> int:
    store = RecipeStore(settings.data_dir)
    source = TikTokSource()
    refs: list[PostRef] = []
    chapters: dict[str, Category] = {}
    if args.url:
        url = validate_tiktok_url(args.url)
        refs = source.list_collection(url)
        known = [c for c in store.collections() if c.url == url]
        collection = known[0] if known else store.add_collection(url)  # listed fine: remember it
        store.mark_collection_synced(collection.id, datetime.now(UTC))
        chapters = collection_chapters(collection, refs)
        print(f"{collection.name} : {len(refs)} publication(s).")
    else:
        collections = store.collections()
        if not collections:
            raise SourceError("aucune collection enregistrée, indiquez son URL")
        for collection in collections:
            listed = source.list_collection(collection.url)
            store.mark_collection_synced(collection.id, datetime.now(UTC))
            print(f"{collection.name} : {len(listed)} publication(s).")
            refs.extend(listed)
            chapters = collection_chapters(collection, listed) | chapters  # first one wins
    reader = RapidOcr(settings.ocr_model_dir)
    return _run_sync(settings, unique_refs(refs), source, reader, chapters)


def _add(args: argparse.Namespace, settings: Settings) -> int:
    reader = RapidOcr(settings.ocr_model_dir)
    return _run_sync(settings, [post_ref(args.url)], TikTokSource(), reader)


def _build(args: argparse.Namespace, settings: Settings) -> int:
    info = build_book(RecipeStore(settings.data_dir).list(), settings, args.out, args.png)
    print(f"Livre écrit : {args.out} ({info.pages} pages, {len(info.recipe_pages)} recettes).")
    return 0


def _serve(args: argparse.Namespace, settings: Settings) -> int:
    # Imported here: the web stack is only needed by `serve`.
    import uvicorn

    from wechef.web.app import create_app

    uvicorn.run(create_app(settings), host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    # Windows consoles are cp1252: never crash on an emoji in a TikTok title.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("wechef").setLevel(logging.INFO)

    parser = argparse.ArgumentParser(prog="wechef", description="Livre de recettes TikTok.")
    commands = parser.add_subparsers(dest="command", required=True)
    sync_parser = commands.add_parser("sync", help="importer les nouvelles publications")
    sync_parser.add_argument(
        "url",
        nargs="?",
        help="URL d'une collection TikTok publique (défaut : toutes celles enregistrées)",
    )
    sync_parser.set_defaults(handler=_sync)
    add_parser = commands.add_parser("add", help="importer une seule publication")
    add_parser.add_argument("url")
    add_parser.set_defaults(handler=_add)
    build_parser = commands.add_parser("build", help="construire le livre PDF")
    build_parser.add_argument(
        "--data-dir", type=Path, help="dossier des données (défaut : DATA_DIR)"
    )
    build_parser.add_argument("--out", type=Path, default=Path("book.pdf"), help="fichier PDF")
    build_parser.add_argument(
        "--png", metavar="PATTERN", help="aussi une image par page, ex. p{p}.png"
    )
    build_parser.set_defaults(handler=_build)
    serve_parser = commands.add_parser("serve", help="interface web")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.set_defaults(handler=_serve)
    args = parser.parse_args(argv)

    data_dir = getattr(args, "data_dir", None)
    try:
        settings = get_settings(data_dir=data_dir) if data_dir else get_settings()
    except ValidationError as error:
        fields = ", ".join(str(item["loc"][0]).upper() for item in error.errors())
        print(f"Configuration invalide ou manquante : {fields}", file=sys.stderr)
        return 2
    try:
        return args.handler(args, settings)
    except (SourceError, SyncLocked, BookError) as error:
        print(f"Erreur : {error}", file=sys.stderr)
        return 1
