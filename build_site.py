#!/usr/bin/env python3
"""Coleta cursos de tecnologia, aplica as regras e gera dist/index.html.

Regras de aceitação:
  * cursos livres ou de férias, pagos ou gratuitos (o site tem filtro de gratuidade);
  * online: assíncrono (qualquer horário) OU turma ao vivo a partir das 18:30;
  * presencial: somente em Guarulhos, VERIFICADO (preço e horário conferidos), com início a partir das 18:30;
  * idioma: português ou inglês; área de tecnologia.

Uso:  python build_site.py [--no-check]
"""
import json, re, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
UA = {"User-Agent": "Mozilla/5.0 (compatible; CursosTechBot/1.0)"}
MIN_START = "18:30"
LANGS = {"Português", "Inglês"}

AREAS = {
    "Programação": ["python", "javascript", "java", "programa", "código", "desenvolvimento", "web", "html", "css", "react", "node", "sql", "algorit", "software", "git", "coding", "developer"],
    "Dados e IA": ["dados", "data ", "machine learning", "inteligência artificial", "analytics", "power bi", "generative", " ia ", " ai "],
    "Redes e Infraestrutura": ["rede", "network", "cabeamento", "linux", "servidor", "infraestrutura", "devops"],
    "Cibersegurança": ["segurança", "security", "cyber", "hacking"],
    "Nuvem": ["cloud", "nuvem", "azure", "aws"],
    "Hardware e Montagem": ["hardware", "montagem", "manutenção de comput", "microcomput", "eletrônica"],
    "Design e UX": ["ux", "ui/", "design"],
}


# ---------- coletores ----------
def collect_manual():
    return json.loads((ROOT / "courses_manual.json").read_text(encoding="utf-8"))


def collect_ms_learn():
    """Catálogo público da Microsoft Learn (trilhas), em pt-br e en-us."""
    out = []
    for locale, lang in (("pt-br", "Português"), ("en-us", "Inglês")):
        r = requests.get("https://learn.microsoft.com/api/catalog/",
                         params={"locale": locale, "type": "learningPaths"}, headers=UA, timeout=60)
        r.raise_for_status()
        for p in r.json().get("learningPaths", []):
            out.append({
                "title": p.get("title"), "provider": "Microsoft Learn",
                "mode": "online", "language": lang, "free": True,
                "certificate": False, "schedule": "assincrono",
                "url": p.get("url"), "description": (p.get("summary") or "")[:220],
            })
    return out


def collect_html_sources():
    out = []
    cfg = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    for s in cfg:
        if not s.get("enabled"):
            continue
        r = requests.get(s["url"], headers=UA, timeout=30)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for el in soup.select(s["item"]):
            t = el.select_one(s["title"])
            a = el.select_one(s.get("link", "a"))
            if not t or not a or not a.get("href"):
                continue
            c = dict(s["defaults"])
            c.update(title=t.get_text(" ", strip=True), url=urljoin(s["url"], a["href"]))
            out.append(c)
    return out


COLLECTORS = [("manual", collect_manual), ("ms_learn", collect_ms_learn), ("html", collect_html_sources)]


# ---------- regras ----------
def classify(c):
    if c.get("area"):
        return c["area"]
    text = f" {c.get('title','')} {c.get('description','')} ".lower()
    for area, kws in AREAS.items():
        if any(k in text for k in kws):
            return area
    return None


def evening_ok(c):
    if c.get("schedule") == "assincrono":
        return True
    t = c.get("start_time")
    return bool(t and re.fullmatch(r"\d{2}:\d{2}", t) and t >= MIN_START)


def reject_reason(c):
    if not c.get("title") or not c.get("url"):
        return "sem título/link"
    if c.get("free") not in (True, False):
        return "preço não informado"
    if c.get("language") not in LANGS:
        return "idioma"
    if not c.get("area"):
        return "fora da área de tecnologia"
    if c.get("mode") == "presencial":
        if c.get("city") != "Guarulhos":
            return "presencial fora de Guarulhos"
        if not c.get("verified"):
            return "presencial não verificado"
    if not evening_ok(c):
        return "horário antes das 18:30 ou desconhecido"
    return None


def dead_link(url):
    try:
        r = requests.head(url, headers=UA, timeout=12, allow_redirects=True)
        if r.status_code in (405, 403):
            r = requests.get(url, headers=UA, timeout=12, stream=True)
        return r.status_code in (404, 410)
    except requests.RequestException:
        return False  # sem como julgar: mantém


# ---------- pipeline ----------
def main():
    check = "--no-check" not in sys.argv
    raw, log = [], []
    for name, fn in COLLECTORS:
        try:
            items = fn()
            log.append(f"[ok] {name}: {len(items)} itens")
            raw += items
        except Exception as e:
            log.append(f"[ERRO] {name}: {e}")

    kept, dropped, seen = [], [], set()
    for c in raw:
        c["area"] = classify(c)
        why = reject_reason(c)
        key = (c.get("url") or "").rstrip("/").lower()
        if not why and key in seen:
            why = "duplicado"
        if why:
            dropped.append((c.get("title"), c.get("provider"), why))
            continue
        seen.add(key)
        kept.append(c)

    if check:
        with ThreadPoolExecutor(8) as ex:
            dead = list(ex.map(lambda c: dead_link(c["url"]), kept))
        for c, d in zip(list(kept), dead):
            if d:
                kept.remove(c)
                dropped.append((c["title"], c.get("provider"), "link quebrado"))

    kept.sort(key=lambda c: (c["mode"] != "online", c["area"], c["title"]))
    today = dt.date.today().isoformat()
    for c in kept:
        c["certificate"] = c.get("certificate")
        c["vacation"] = bool(c.get("vacation"))
        c.setdefault("description", "")

    DIST.mkdir(exist_ok=True)
    (DIST / "courses.json").write_text(json.dumps({"updated": today, "courses": kept}, ensure_ascii=False, indent=1), encoding="utf-8")
    html = (ROOT / "template.html").read_text(encoding="utf-8")
    html = html.replace("__DATA__", json.dumps({"updated": today, "courses": kept}, ensure_ascii=False).replace("</", "<\\/"))
    (DIST / "index.html").write_text(html, encoding="utf-8")

    rep = ["RELATÓRIO " + today, *log, f"\nPublicados: {len(kept)} | Descartados: {len(dropped)}\n"]
    rep += [f"- {t} ({p}): {w}" for t, p, w in dropped]
    (DIST / "report.txt").write_text("\n".join(rep), encoding="utf-8")
    print("\n".join(rep[:4]))


if __name__ == "__main__":
    main()
