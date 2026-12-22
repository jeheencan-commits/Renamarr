"""Book name lookups: Google Books and Open Library. Both free; no key needed.

Only titles, authors, series and years are read, through each service's public API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from renamarr.providers.base import Http, year_of

GOOGLE = "https://www.googleapis.com/books/v1/volumes"
OPENLIBRARY = "https://openlibrary.org/search.json"


@dataclass
class BookHit:
    title: str
    author: str
    year: str = ""
    series: str = ""
    sequence: str = ""
    language: str = ""
    source: str = ""
    link: str = ""

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class GoogleBooks:
    name = "Google Books"

    def __init__(self, key: str = "") -> None:
        self.key = key.strip()
        self.http = Http("Google Books")

    def search(self, title: str, author: str = "", language: str = "") -> list[BookHit]:
        q = f"intitle:{title}" + (f" inauthor:{author}" if author else "")
        data = self.http.get(GOOGLE, {"q": q, "maxResults": 10, "printType": "books",
                                      "langRestrict": language, "key": self.key}) or {}
        hits = []
        for item in data.get("items") or []:
            info = item.get("volumeInfo") or {}
            name = info.get("title") or ""
            if info.get("subtitle") and re.search(r"(?i)\b(book|vol|volume|series)\b", info["subtitle"]):
                series_text = info["subtitle"]
            else:
                series_text = ""
            hits.append(BookHit(name, ", ".join(info.get("authors") or []),
                                str(year_of(info.get("publishedDate")) or ""), series_text, "",
                                info.get("language") or "", "Google Books", info.get("infoLink") or ""))
        return hits


class OpenLibrary:
    name = "Open Library"

    def __init__(self) -> None:
        self.http = Http("Open Library")

    def search(self, title: str, author: str = "", language: str = "") -> list[BookHit]:
        params = {"title": title, "author": author, "limit": 10, "language": language,
                  "fields": "key,title,author_name,first_publish_year,language,series"}
        data = self.http.get(OPENLIBRARY, params) or {}
        hits = []
        for doc in data.get("docs") or []:
            series = (doc.get("series") or [""])[0]
            hits.append(BookHit(doc.get("title") or "", ", ".join((doc.get("author_name") or [])[:3]),
                                str(doc.get("first_publish_year") or ""), series, "",
                                ",".join((doc.get("language") or [])[:3]), "Open Library",
                                "https://openlibrary.org" + doc["key"] if doc.get("key") else ""))
        return hits
