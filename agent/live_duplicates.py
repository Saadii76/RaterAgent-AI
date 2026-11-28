"""Conservative exact-URL duplicate detection on a captured RaterHub result set.

This identifies only matching destination URLs. It never changes the RaterHub
duplicate controls or decides whether near-identical pages are duplicates.
"""
from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlparse,parse_qs,urlencode,parse_qsl


def normalized_destination(raw: str)->str|None:
    if not isinstance(raw,str):return None
    uri=urlparse(raw)
    if uri.scheme not in ("http","https") or not uri.hostname:return None
    if uri.hostname.lower() in ("google.com","www.google.com") and uri.path=="/evaluation/url":
        q=parse_qs(uri.query).get("q",[])
        if len(q)==1:
            raw=q[0]
            uri=urlparse(raw)
    if uri.scheme not in ("http","https") or not uri.hostname:return None
    host=uri.hostname.lower().removeprefix("www.")
    path=uri.path.rstrip("/") or "/"
    query=dict((key,val) for key,val in parse_qsl(uri.query)
               if not key.lower().startswith(("utm_","fbclid","gclid")))
    if host=="youtube.com":
        if path.startswith("/shorts/"):
            return "youtube.com/video/"+path.split("/")[2]
        if path=="/watch" and query.get("v"):
            return "youtube.com/video/"+query["v"]
    return host+path+("?" + urlencode(sorted(query.items())) if query else "")


def find_exact_duplicates(cards: list[dict])->list[list[str]]:
    grouped=defaultdict(list)
    for card in cards:
        ids={normalized_destination(link.get("href","")) for link in card.get("hrefs",[])}
        for key in ids-{None}:
            grouped[key].append(str(card.get("id","")))
    return [sorted(set(group)) for group in grouped.values() if len(set(group))>1]
