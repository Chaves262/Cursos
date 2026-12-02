# Cursos de Tecnologia (gratuitos, após 18:30)

## Rodar localmente
    pip install -r requirements.txt
    python build_site.py          # gera dist/index.html, courses.json e report.txt
    python build_site.py --no-check   # sem verificar links

## Atualização diária
1. Suba esta pasta para um repositório no GitHub.
2. Settings → Pages → Source: "GitHub Actions".
3. O workflow `.github/workflows/daily.yml` roda todo dia e republica o site.

## Como ampliar
- `courses_manual.json`: cursos curados à mão (campos: title, provider, area, mode, city, language, free, certificate, schedule, start_time, verified, url).
- `sources.json`: catálogos que podem ser lidos automaticamente via seletores CSS (respeite robots.txt e termos de uso).
- Presenciais só entram com `"verified": true`, `"city": "Guarulhos"`, `"free": true` e `"start_time"` >= "18:30".
- `dist/report.txt` lista tudo que foi descartado e o motivo.
