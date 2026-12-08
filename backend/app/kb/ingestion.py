"""Durable ingestion worker. All authoritative writes go through service RPCs."""

import asyncio
import base64
import json
import logging
import os
import re
import signal
import sys
import tempfile
import uuid
from pathlib import Path

from ..observability import journal, request_id, tenant_id
from .embedding import Embeddings
from .rpc import Client
from .section_chunking import contextual_text, section_chunks

log = logging.getLogger("relay.knowledge.ingestion")


def chunk_pages(pages, config):
    """Fixed or paragraph passages with overlap; the caller assigns document-level ordinals."""
    if not isinstance(pages, list) or not 1 <= len(pages) <= 200:
        raise ValueError("Document must have 1–200 pages")
    if any(not isinstance(value, str) for value in pages):
        raise ValueError("Invalid extracted text")
    if config["chunking"] == "section":
        chunks = section_chunks(pages, config["chunk_size"], config["chunk_overlap"])
        if not chunks:
            raise ValueError("Document has no readable text")
        if len(chunks) > 50000:
            raise ValueError("Document exceeds 50,000 chunks")
        return [dict(c, id=uuid.uuid4().hex, ordinal=i) for i, c in enumerate(chunks)]
    size, step = config["chunk_size"], config["chunk_size"] - config["chunk_overlap"]
    chunks = []
    for page, value in enumerate(pages, 1):
        if not isinstance(value, str):
            raise ValueError("Invalid extracted text")
        sections = re.split(r"\n\s*\n", value) if config["chunking"] == "paragraph" else [value]
        for section in sections:
            for start in range(0, len(section), step):
                passage = section[start : start + size].strip()
                if passage:
                    chunks.append({"id": uuid.uuid4().hex, "ordinal": len(chunks), "page": page, "text": passage})
                if len(chunks) > 50000:
                    raise ValueError("Document exceeds 50,000 chunks")
    if not chunks:
        raise ValueError("Document has no readable text")
    return chunks


class Ingestion:
    def __init__(self, management=None, search=None, embeddings=None):
        self.management = management or Client("management")
        self.search = search or Client("search")
        self.embeddings = embeddings or Embeddings()

    async def extract(self, filename, content):
        with tempfile.TemporaryDirectory(prefix="relay-kb-extract-") as directory:
            source = Path(directory) / ("document" + Path(filename).suffix.lower())
            output = Path(directory) / "extracted.json"
            source.write_bytes(content)
            env = dict(os.environ)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[3])
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "backend.app.vector_extract",
                str(source),
                str(output),
                env=env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                await asyncio.wait_for(process.wait(), 300)
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
            if not output.exists() or output.stat().st_size > 16 * 1024 * 1024:
                raise ValueError("Extraction failed or exceeded the 16 MB text budget")
            result = json.loads(output.read_text())
            if result.get("error"):
                raise ValueError(result["error"])
            return result["pages"]

    async def execute(self, job):
        request_token = request_id.set(job.get("request_id"))
        tenant_token = tenant_id.set(job.get("tenant_id"))
        try:
            return await self._execute(job)
        finally:
            request_id.reset(request_token)
            tenant_id.reset(tenant_token)

    async def _execute(self, job):
        tenant = job["tenant_id"]
        fence = {"job_id": job["id"], "attempt_id": job["attempt_id"]}

        async def progress(stage, **extra):
            await self.management.call("progress", tenant, {**fence, "stage": stage, **extra})

        async def process():
            config = job["config"]
            chunks = []
            vectors = []
            digest = config.get("embedding_digest", "")
            if config.get("embedding_model"):
                actual = await self.embeddings.fingerprint(config["embedding_model"], require_embedding=True)
                if digest and actual != digest:
                    raise ValueError("Embedding model changed. Rebuild using its current version.")
                digest = actual
            for number, document in enumerate(job["documents"]):
                await progress("extracting", completed=number, total=len(job["documents"]))
                artifact = await self.management.call("artifact", tenant, {**fence, "document_id": document["id"]})
                pages = await self.extract(
                    document["filename"], base64.b64decode(artifact["content_b64"], validate=True)
                )
                await progress("chunking", completed=number, total=len(job["documents"]))
                for chunk in chunk_pages(pages, config):
                    chunk["document_id"] = document["id"]
                    chunk["ordinal"] = len(chunks)
                    chunks.append(chunk)
                if len(chunks) > 50000 or sum(len(c["text"]) for c in chunks) > 16 * 1024 * 1024:
                    raise ValueError("Knowledge base exceeds its chunk/text budget")
            if config.get("embedding_model"):
                for offset in range(0, len(chunks), 32):
                    await progress("embedding", completed=offset, total=len(chunks))
                    batch = await self.embeddings.embed(
                        config["embedding_model"], [contextual_text(c) for c in chunks[offset : offset + 32]], digest
                    )
                    if len(chunks) * len(batch[0]) > 8_000_000:
                        raise ValueError(
                            "Knowledge base exceeds vector memory budget; use larger chunks or smaller embeddings"
                        )
                    vectors.extend(batch)
            await progress("indexing", completed=0, total=len(chunks))
            payload = {
                "kb_id": job["kb_id"],
                "version": job["version"],
                "segment_id": job["attempt_id"],
                "config": {**config, "embedding_digest": digest},
                "connection": job.get("connection") or {},
                "documents": job["documents"],
                "chunks": chunks,
                "vectors": vectors,
            }
            state = await self.management.call(
                "build_status", tenant, {"kb_id": job["kb_id"], "segment_id": job["attempt_id"]}
            )
            if not state.get("allowed"):
                raise ValueError("Indexing attempt was cancelled or superseded")
            result = await self.search.call("build", tenant, payload)
            await progress("verifying", completed=len(chunks), total=len(chunks))
            await self.management.call(
                "publish",
                tenant,
                {
                    **fence,
                    "segment_id": result["segment_id"],
                    "chunk_count": len(chunks),
                    "embedding_digest": digest,
                    "dimensions": len(vectors[0]) if vectors else 0,
                },
            )

        task = asyncio.create_task(process())
        try:
            while not task.done():
                done, _ = await asyncio.wait({task}, timeout=5)
                if not done:
                    result = await self.management.call("renew", tenant, fence)
                    if not result.get("ok"):
                        raise ValueError("Indexing lease expired")
            await task
        except asyncio.CancelledError:
            task.cancel()
            raise
        except Exception as exc:
            task.cancel()
            journal(event="kb.build.failure", tenant=tenant, error_type=type(exc).__name__)
            error = str(exc) if isinstance(exc, ValueError) else "Document processing failed unexpectedly"
            try:
                await self.management.call("fail", tenant, {**fence, "error": error})
            except Exception as exc:
                journal(event="kb.build.failure_record_failed", tenant=tenant, error_type=type(exc).__name__)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def cleanup(self):
        pending = await self.management.call("cleanup_list", "system", {})
        for item in pending:
            tenant = item["tenant_id"]
            result = {"segment_id": item["segment_id"], "ok": False}
            try:
                await self.search.call(
                    "cleanup",
                    tenant,
                    {
                        "kb_id": item["kb_id"],
                        "segment_id": item["segment_id"],
                        "retain_provenance": item.get("retain_provenance", False),
                    },
                )
                result["ok"] = True
            except Exception as exc:
                result["error"] = str(exc)[:500] if isinstance(exc, ValueError) else "Index cleanup unavailable"
            await self.management.call("cleanup_result", tenant, result)

    async def serve(self):
        while True:
            try:
                await self.cleanup()
                job = await self.management.call("claim", "system", {})
                if job:
                    await self.execute(job)
                else:
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                journal(event="kb.ingestion.retry", error_type=type(exc).__name__, delay_seconds=2)
                await asyncio.sleep(2)


async def main():
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    print("Relay knowledge ingestion worker started.", flush=True)
    await Ingestion().serve()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
