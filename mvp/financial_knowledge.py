"""Versioned, local education corpus with bounded concept retrieval."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from threading import RLock
import unicodedata

ASSET=Path(__file__).with_name("financial_knowledge_v1.json")
PERSONAL=Path(__file__).resolve().parents[1]/"reference_materials"/"financial_knowledge"/"knowledge_personal_v1.json"
VALID_MODULES={f"KB{i:02d}" for i in range(1,13)}
PUBLIC="PROJECT_ORIGINAL_DISTRIBUTABLE"
LOCAL="PERSONAL_REFERENCE_ONLY"
LIMIT=5


def norm(value):
    text=unicodedata.normalize("NFD",value.casefold().replace("đ","d"))
    return " ".join(re.findall(r"[a-z0-9]+","".join(ch for ch in text if not unicodedata.combining(ch))))


@dataclass(frozen=True)
class Retrieval:
    direct: tuple
    related: tuple
    relationships: tuple


class KnowledgeIndex:
    def __init__(self, document, *, personal=False, full_text=True):
        self.revision=document["revision"]
        self.records={}
        self.aliases={}
        self.sources=document["sources"]
        for record in document["records"]:
            concept=record["concept_id"]
            if concept in self.records or record["module_id"] not in VALID_MODULES:
                raise ValueError("Duplicate concept or invalid module")
            if record["distribution_status"] not in ({PUBLIC,LOCAL} if personal else {PUBLIC}):
                raise ValueError("Knowledge record rights have not been admitted")
            if record["knowledge_id"]!="KBV1:"+concept or not record["source_references"]:
                raise ValueError("Knowledge record identity or source reference is missing")
            for ref in record["source_references"]:
                src=self.sources.get(ref["source_id"])
                if not src or ("page" in ref and not 1<=ref["page"]<=src["pages"]):
                    raise ValueError("Knowledge reference is outside its source")
            self.records[concept]=record
            for alias in (concept,record["title_vi"],record["title_en"],*record["aliases"]):
                key=norm(alias)
                if key:
                    self.aliases.setdefault(key,set()).add(concept)
        self.edges=[]
        for edge in document["relationships"]:
            keys=edge["concepts"]
            if len(keys)!=2 or len(set(keys))!=2 or not set(keys)<=self.records.keys():
                raise ValueError("Relationship refers to unknown or duplicate concepts")
            self.edges.append(edge)
        self.lock=RLock()
        self.db=None
        if full_text:
            db=sqlite3.connect(":memory:",check_same_thread=False)
            try:
                db.execute("CREATE VIRTUAL TABLE kb USING fts5(concept UNINDEXED, aliases, title, definition)")
            except sqlite3.OperationalError as exc:
                db.close()
                if "no such module" not in str(exc).lower():
                    raise
            else:
                db.executemany("INSERT INTO kb VALUES (?,?,?,?)",
                    [(key,norm(" ".join(item["aliases"])),norm(item["title_vi"]+" "+item["title_en"]),
                      norm(item["definition"])) for key,item in self.records.items()])
                self.db=db

    def search(self, question):
        normalized=norm(question)
        padded=f" {normalized} "
        # Longest phrases mask overlapping generic aliases, for example OBV inside normalized OBV.
        hits=[]
        ranges=[]
        for alias in sorted(self.aliases,key=lambda key:(-len(key),key)):
            offset=padded.find(" "+alias+" ")
            if offset<0:
                continue
            end=offset+len(alias)+1
            if any(offset<right and end>left for left,right in ranges):
                continue
            ranges.append((offset,end))
            for key in sorted(self.aliases[alias]):
                hits.append((offset,key))
        keys=list(dict.fromkeys(key for _,key in sorted(hits)))[:LIMIT]
        if not keys:
            tokens=set(normalized.split())
            named=tuple(key for key in self.records if key.casefold() in tokens)
            if named:
                return self.expand(named)
            words=tuple(dict.fromkeys(word for word in normalized.split() if len(word)>2))[:18]
            if self.db is not None and words:
                query=" OR ".join('"'+word+'"' for word in words)
                with self.lock:
                    ranked=self.db.execute("SELECT concept FROM kb WHERE kb MATCH ? ORDER BY bm25(kb,0,5,3,1),concept LIMIT 12",(query,)).fetchall()
                candidates=[key for key, in ranked]
            else:
                candidates=sorted(self.records)
            # A corroborated title/alias match is required before moving from search to an answer.
            for key in candidates:
                record=self.records[key]
                terms=set(norm(" ".join([record["title_vi"],record["title_en"],*record["aliases"]])).split())
                if len(terms & set(words))>=3:
                    keys.append(key)
                if len(keys)>=LIMIT:
                    break
        return self.expand(keys)

    def expand(self, keys):
        direct=tuple(key for key in keys if key in self.records)[:LIMIT]
        related=[]
        edges=[]
        selected=set(direct)
        for edge in self.edges:
            concepts=set(edge["concepts"])
            if concepts<=selected:
                edges.append(edge)
            elif concepts & selected:
                for key in sorted(concepts-selected):
                    if key not in related:
                        related.append(key)
        return Retrieval(direct,tuple(related[:2]),tuple(edges[:3]))

    def citations(self, refs):
        out=[]
        for identifier in refs:
            record=self.records.get(identifier.removeprefix("KBV1:"))
            if record is None:
                continue
            for source in record["source_references"]:
                meta=self.sources[source["source_id"]]
                out.append(dict(knowledge_id=identifier,title=meta["title"],
                                page=source.get("page"),section=source.get("section")))
        return out


@lru_cache(maxsize=4)
def _cached(base, overlay):
    doc=json.loads(base)
    if overlay:
        patch=json.loads(overlay)
        doc["sources"].update(patch["sources"])
        records={row["concept_id"]:row for row in doc["records"]}
        for review in patch["records"]:
            concept=review["concept_id"]
            if concept not in records or review["distribution_status"]!=LOCAL:
                raise ValueError("Invalid Personal review record")
            records[concept]={**records[concept],**review}
        doc["records"]=list(records.values())
    doc["revision"]=doc["revision"]+"+"+sha256(base+(overlay or b"")).hexdigest()[:16]
    return KnowledgeIndex(doc,personal=bool(overlay))


def load(academic=False):
    return _cached(ASSET.read_bytes(),PERSONAL.read_bytes() if not academic and PERSONAL.is_file() else None)
