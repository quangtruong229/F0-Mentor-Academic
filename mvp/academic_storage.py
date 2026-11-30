"""Server-only hydration of a pinned private release asset."""
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path
from shutil import copyfileobj
import json
import os
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

import requests

ARCHIVE_ROOT="F0-Mentor-Academic-Full-Data"
DB="academic_full.sqlite3"
MANIFEST="manifest.json"
REDIRECT_HOSTS={"release-assets.githubusercontent.com","objects.githubusercontent.com"}
ZIP_LIMIT=500*1024**2
DB_LIMIT=768*1024**2


def ready_release(root, expected_sha):
    if not re.fullmatch(r"[0-9a-f]{64}",expected_sha):
        return None
    path=Path(root)/expected_sha
    return path if (path/DB).is_file() and (path/MANIFEST).is_file() else None


def hydrate(root, owner, repo, asset_id, token, expected_sha):
    """Caller serializes downloads. Commit only a fully verified immutable directory."""
    if (not re.fullmatch(r"[A-Za-z0-9_.-]+",owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+",repo)
            or type(asset_id) is not int or asset_id<=0 or not token
            or not re.fullmatch(r"[0-9a-f]{64}",expected_sha)):
        raise ValueError("Invalid Academic asset configuration")
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    if ready:=ready_release(root,expected_sha):
        return ready
    with tempfile.TemporaryDirectory(dir=root) as scratch, requests.Session() as session:
        scratch=Path(scratch)
        archive=scratch/"verified.zip"
        stage=scratch/"snapshot"
        stage.mkdir()
        api=f"https://api.github.com/repos/{owner}/{repo}/releases/assets/{asset_id}"
        response=session.get(api,headers={"Authorization":f"Bearer {token}","Accept":"application/octet-stream",
                             "X-GitHub-Api-Version":"2022-11-28"},timeout=(8,30),stream=True,allow_redirects=False)
        if response.status_code==302:
            location=response.headers.get("Location","")
            response.close()
            parsed=urlsplit(location)
            if (parsed.scheme!="https" or parsed.hostname not in REDIRECT_HOSTS or parsed.username or parsed.password
                    or parsed.port not in (None,443)):
                raise ValueError("Unexpected release storage endpoint")
            response=session.get(location,timeout=(8,30),stream=True,allow_redirects=False)
        total=0
        digest=sha256()
        with response, archive.open("wb") as stream:
            if response.status_code!=200:
                raise ValueError("Private release asset is unavailable")
            for block in response.iter_content(1024**2):
                total+=len(block)
                if total>ZIP_LIMIT:
                    raise ValueError("Academic asset exceeds its limit")
                digest.update(block)
                stream.write(block)
        if digest.hexdigest()!=expected_sha:
            raise ValueError("Archive digest mismatch")
        with ZipFile(archive) as sealed:
            allowed={f"{ARCHIVE_ROOT}/{name}":name for name in (DB,MANIFEST)}
            if len(sealed.namelist())!=2 or set(sealed.namelist())!=set(allowed):
                raise ValueError("Unexpected archive members")
            for member,name in allowed.items():
                bound=1024**2 if name==MANIFEST else DB_LIMIT
                if sealed.getinfo(member).file_size>bound:
                    raise ValueError("Academic snapshot exceeds its limit")
                with sealed.open(member) as inp,(stage/name).open("xb") as dest:
                    copyfileobj(inp,dest,1024**2)
        manifest=json.loads((stage/MANIFEST).read_bytes())
        with (stage/DB).open("rb") as stream:
            actual=file_digest(stream,"sha256").hexdigest()
        if manifest.get("schema")!=1 or manifest.get("db_sha256")!=actual or manifest.get("source")!="ACADEMIC_SSI_PUBLISHED":
            raise ValueError("Academic snapshot seal mismatch")
        with closing(sqlite3.connect((stage/DB).as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
            version=db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()
            count=db.execute("SELECT count(*) FROM symbols").fetchone()
            max_day=db.execute("SELECT max(date) FROM market_records WHERE parent_version=?",version).fetchone()[0]
            if (version!=(manifest["version"],) or count!=(manifest["symbols"],)
                    or (max_day or manifest["end"])!=manifest["published_cutoff"]
                    or db.execute("PRAGMA integrity_check").fetchone()!=("ok",)):
                raise ValueError("Academic snapshot publication failed validation")
        dest=root/expected_sha
        os.replace(stage,dest)
    return dest
