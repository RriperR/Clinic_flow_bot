import hashlib
import json
from typing import Protocol

from app.application import errors
from app.application.store import Transaction

formats = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "application/pdf": b"%PDF-",
    "video/mp4": b"ftyp",
    "video/quicktime": b"ftyp",
    "video/webm": b"\x1aE\xdf\xa3",
}


class KnowledgeStore(Transaction, Protocol):
    async def article(self, article_id, lock=False): ...
    async def section(self, section_id, lock=False): ...
    async def search(self, query): ...
    async def file(self, key): ...
    async def new_section(self, title): ...
    async def new_article(self, title, section_id): ...
    def new_item(self, article_id): ...
    def add_file(self, key, article_id, name, mime, pdf_text): ...
    async def items(self, article_id): ...
    async def sections(self): ...
    async def articles(self): ...
    async def files(self, article_id): ...
    async def archived(self): ...


async def get_article(store: KnowledgeStore, actor, article_id, lock=False):
    article = await store.article(article_id, lock)
    if article and article.is_active:
        section = await store.section(article.section_id)
        if section and section.is_active:
            return article
    raise errors.MissingError()


async def contents(store: KnowledgeStore, actor, article):
    items = await store.items(article.id)
    blocks = [
        {field: getattr(item, field) for field in ("id", "title", "item_number", "text", "extra")} for item in items
    ]
    for item, block in zip(items, blocks, strict=True):
        if item.markdown:
            block["markdown"] = True
    version = hashlib.sha256(json.dumps([article.title, blocks]).encode()).hexdigest()
    return items, blocks, version


async def index(
    store: KnowledgeStore,
    actor,
):
    sections = await store.sections()
    result = {s.id: {"id": s.id, "title": s.title, "articles": []} for s in sections}
    articles = await store.articles()
    for article in articles:
        if article.section_id in result:
            result[article.section_id]["articles"].append({"id": article.id, "title": article.title})
    return list(result.values())


async def create_section(store: KnowledgeStore, actor, data):
    if not data.title.strip():
        raise errors.InvalidInputError()
    section = await store.new_section(data.title.strip())
    store.audit(actor.id, "section.create", section.id)
    await store.commit()
    return {"ok": True}


async def rename_section(store: KnowledgeStore, actor, section_id, data):
    section = await store.section(section_id, lock=True)
    if not section or not section.is_active:
        raise errors.MissingError()
    if section.title != data.previous:
        raise errors.ConflictError()
    if not data.title.strip():
        raise errors.InvalidInputError()
    section.title = data.title.strip()
    store.audit(actor.id, "section.rename", section_id)
    await store.commit()
    return {"ok": True}


async def search(store: KnowledgeStore, query):
    return await store.search(query.strip()) if query.strip() else []


async def read_article(store: KnowledgeStore, actor, article_id):
    article = await get_article(store, actor, article_id)
    _, blocks, version = await contents(store, actor, article)
    files = await store.files(article.id)
    return {
        "id": article.id,
        "section_id": article.section_id,
        "title": article.title,
        "items": blocks,
        "version": version,
        "files": [{"id": f.id, "mime": f.mime, "name": f.name, "indexed": indexed} for f, indexed in files],
    }


async def save_article(store: KnowledgeStore, actor, data):
    section = await store.section(data.section_id)
    if not section or not section.is_active or not data.title.strip():
        raise errors.InvalidInputError()
    existing = []
    if data.id is None:
        article = await store.new_article(data.title.strip(), section.id)
    else:
        article = await get_article(store, actor, data.id, lock=True)
        existing, _, version = await contents(store, actor, article)
        if version != data.version or section.id != article.section_id:
            raise errors.ConflictError()
        article.title = data.title.strip()
    if [block.id for block in data.items if block.id is not None] != [item.id for item in existing]:
        raise errors.ConflictError()
    by_id = {item.id: item for item in existing}
    for pos, block in enumerate(data.items):
        item = by_id.get(block.id) or store.new_item(article.id)
        if block.markdown is not None:
            item.markdown = block.markdown
        item.position = pos
        item.title, item.item_number, item.text, item.extra = block.title, block.item_number, block.text, block.extra
    store.audit(actor.id, "article.create" if data.id is None else "article.update", article.id)
    result = {"id": article.id}
    await store.commit()
    return result


async def upload(store: KnowledgeStore, actor, article_id, name, mime, stream, stage, index_pdf):
    await get_article(store, actor, article_id)
    if mime not in formats or not name or len(name) > 255 or not name.isprintable():
        raise errors.UnsupportedMediaError()
    actor_id = actor.id
    await store.release()
    async with stage(checked_chunks(stream, formats[mime])) as key:
        pdf_text = await index_pdf(key) if mime == "application/pdf" else None
        await get_article(store, actor, article_id, lock=True)
        store.audit(actor_id, "article.upload", article_id)
        store.add_file(key, article_id, name, mime, pdf_text)
        await store.commit()
    return {"ok": True}


async def download(store: KnowledgeStore, actor, key):
    file = await store.file(key)
    if not file:
        raise errors.MissingError()
    await get_article(store, actor, file.article_id)
    mime, name = file.mime, file.name
    await store.release()
    return mime, name


async def archived(
    store: KnowledgeStore,
    actor,
):
    articles = await store.archived()
    return [dict(id=a.id, title=a.title) for a in articles]


async def visibility(store: KnowledgeStore, actor, article_id, data):
    article = await store.article(article_id, True)
    if not article:
        raise errors.MissingError()
    if article.is_active == data.active or (
        not data.active and (await contents(store, actor, article))[2] != data.version
    ):
        raise errors.ConflictError()
    store.audit(actor.id, "article.restore" if data.active else "article.archive", article_id)
    article.is_active = data.active
    await store.commit()
    return {"ok": True}


async def remove_file(store: KnowledgeStore, actor, article_id, key, delete_file):
    await get_article(store, actor, article_id, lock=True)
    file = await store.file(key)
    if not file or file.article_id != article_id:
        raise errors.MissingError()
    store.audit(actor.id, "article.remove_file", article_id)
    await store.remove(file)
    await store.commit()
    await delete_file(key)
    return {"ok": True}


async def checked_chunks(stream, signature: bytes):
    size = 0
    prefix = b""
    async for chunk in stream:
        size += len(chunk)
        if size > 100 * 1024 * 1024:
            raise errors.TooLargeError()
        prefix += chunk[: 12 - len(prefix)]
        yield chunk
    if not prefix.startswith(signature, 4 if signature == b"ftyp" else 0):
        raise errors.UnsupportedMediaError()
