"""
Agente Visual Temático (Híbrido: Pexels/Pixabay com validação estrita -> Wikimedia Commons + Ken Burns).

Resolve o problema de vídeos genéricos desconectados do roteiro (ex.: barco/marina enquanto
o narrador fala das 11 igrejas esculpidas na rocha em Lalibela, Etiópia).

Regra de decisão por cena:
1. Tenta primeiro VÍDEO no Pexels / Pixabay com a query específica da cena.
   - Se a cena for de entidade real específica (lugar, monumento, pessoa, evento), o vídeo só é
     aceito se o termo obrigatório aparecer nas tags/descrição/URL do clipe (evita falsos positivos).
2. Se não existir vídeo real validado para aquela cena, cai automaticamente para FOTO REAL
   em alta resolução no Wikimedia Commons (API gratuita, sem chave) e anima com efeito
   Ken Burns cinematográfico (zoom/pan suave via FFmpeg).
3. Retorna a mesma estrutura de lista `[{"caminho_local": ..., "fonte": ..., "credito": ...}]`
   compatível com `src.transformador_video.montar_video_unico` (sem mudar regras de Shorts).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT_WIKIMEDIA = "SubsoloMediaAgent/1.0 (https://github.com/Peterlimaluz; automated-documentary-broll)"
TEMP_VISUAL_DIR = Path("temp") / "visual_tematico"

TAGS_BLOQUEADAS_PADRAO = {
    "skateboard",
    "neon tunnel",
    "purple tunnel",
    "marina",
    "yacht",
    "boat",
    "wedding",
    "bride",
    "groom",
    "party",
    "beach",
    "bikini",
    "halloween",
    "pumpkin",
    "smiling",
    "selfie",
    "tiktok",
    "cartoon",
    "anime",
}


def _normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _baixar_arquivo(url: str, destino: Path, headers: dict[str, str] | None = None, timeout: int = 35) -> bool:
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            conteudo = resp.read()
        if len(conteudo) < 8_000:
            return False
        destino.write_bytes(conteudo)
        return True
    except Exception:
        return False


def _limpar_html(texto: str) -> str:
    return re.sub(r"<[^>]+>", "", texto or "").strip()


# ---------------------------------------------------------------------------
# 1. PLANEJADOR DE CENAS (Gemini / Groq com fallback heurístico local)
# ---------------------------------------------------------------------------
def planejar_cenas_visuais(
    titulo: str,
    roteiro: str,
    qtd_cenas: int = 6,
    nicho: str = "",
) -> list[dict[str, str]]:
    """
    Analisa título + roteiro e gera um plano cena a cena em inglês indicando:
    - tipo: 'entidade_especifica' (monumento, cidade, pessoa, objeto histórico) ou 'conceito_acao'
    - entidade_obrigatoria: palavra-chave em inglês que precisa existir no vídeo para não ser falso positivo
    - query_video: busca literal para Pexels/Pixabay
    - query_wikimedia: busca exata para Wikimedia Commons
    - movimento: 'zoom_in' | 'zoom_out' | 'pan_left' | 'pan_right'
    """
    prompt = f"""
Você é um diretor de fotografia de documentários. Analise o título e roteiro abaixo e crie
exatamente {qtd_cenas} diretivas visuais em ordem cronológica para ilustrar fielmente cada parte.

TÍTULO: {titulo}
NICHO: {nicho}
ROTEIRO:
{roteiro[:2500]}

REGRAS OBRIGATÓRIAS:
1. Retorne APENAS um JSON válido no formato de lista de objetos.
2. Todas as queries devem estar em INGLÊS.
3. Para lugares reais, monumentos, eventos históricos ou pessoas específicas (ex.: Lalibela, Petra,
   Chilavert, Voyager 1, Copacabana), use "tipo": "entidade_especifica" e preencha
   "entidade_obrigatoria" com o nome principal curto em minúsculas (ex.: "lalibela", "petra", "voyager").
4. Para ações/atmosferas gerais (ex.: chuva na pedra, vela acesa, construção, dinheiro), use
   "tipo": "conceito_acao" e "entidade_obrigatoria": "".
5. "query_wikimedia" deve usar o nome enciclopédico exato (ex.: "Bete Giyorgis Lalibela",
   "Rock-Hewn Churches of Lalibela Ethiopia").
6. Alterne "movimento" entre: "zoom_in", "zoom_out", "pan_left", "pan_right".

FORMATO JSON EXATO:
[
  {{
    "tipo": "entidade_especifica",
    "entidade_obrigatoria": "lalibela",
    "query_video": "Lalibela Ethiopia rock church",
    "query_wikimedia": "Bete Giyorgis Lalibela Ethiopia",
    "movimento": "zoom_in"
  }}
]
""".strip()

    raw_json = _chamar_llm_json(prompt)
    cenas_parseadas = _extrair_lista_json(raw_json)
    if cenas_parseadas:
        return cenas_parseadas[:qtd_cenas]

    return _plano_heuristico_local(titulo, roteiro, qtd_cenas)


def _chamar_llm_json(prompt: str) -> str:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        for modelo in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"):
            try:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{modelo}:generateContent?key={urllib.parse.quote(gemini_key)}"
                )
                payload = json.dumps({
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
                }).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=25) as resp:
                    body = json.loads(resp.read().decode("utf-8", errors="replace"))
                cands = body.get("candidates", [])
                if isinstance(cands, list) and cands:
                    parts = cands[0].get("content", {}).get("parts", [])
                    if isinstance(parts, list) and parts:
                        return str(parts[0].get("text", ""))
            except Exception:
                continue

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            payload = json.dumps({
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {groq_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            choices = body.get("choices", [])
            if isinstance(choices, list) and choices:
                return str(choices[0].get("message", {}).get("content", ""))
        except Exception:
            pass

    return ""


def _extrair_lista_json(texto: str) -> list[dict[str, str]]:
    if not texto:
        return []
    limpo = texto.strip()
    limpo = re.sub(r"^```(?:json)?\s*", "", limpo)
    limpo = re.sub(r"\s*```$", "", limpo)
    try:
        obj = json.loads(limpo)
    except Exception:
        match = re.search(r"\[[\s\S]*\]", limpo)
        if not match:
            return []
        try:
            obj = json.loads(match.group(0))
        except Exception:
            return []

    if not isinstance(obj, list):
        return []

    movimentos = ("zoom_in", "zoom_out", "pan_left", "pan_right")
    saida: list[dict[str, str]] = []
    for idx, item in enumerate(obj):
        if not isinstance(item, dict):
            continue
        q_vid = str(item.get("query_video", "")).strip()
        q_wiki = str(item.get("query_wikimedia", "")).strip() or q_vid
        if not q_vid and not q_wiki:
            continue
        tipo = str(item.get("tipo", "conceito_acao")).strip()
        if tipo not in ("entidade_especifica", "conceito_acao"):
            tipo = "conceito_acao"
        mov = str(item.get("movimento", movimentos[idx % len(movimentos)])).strip()
        if mov not in movimentos:
            mov = movimentos[idx % len(movimentos)]
        saida.append({
            "tipo": tipo,
            "entidade_obrigatoria": _normalizar(str(item.get("entidade_obrigatoria", ""))),
            "query_video": q_vid or q_wiki,
            "query_wikimedia": q_wiki,
            "movimento": mov,
        })
    return saida


def _plano_heuristico_local(titulo: str, roteiro: str, qtd_cenas: int) -> list[dict[str, str]]:
    """Fallback caso não haja chave de LLM no ambiente."""
    movimentos = ("zoom_in", "zoom_out", "pan_left", "pan_right")
    palavras_cap = re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕ][a-záéíóúâêôãõ]{3,}\b", f"{titulo} {roteiro}")
    entidades = list(dict.fromkeys(p for p in palavras_cap if p.lower() not in {"como", "porque", "quando", "onde", "para", "sobre", "comente"}))
    base_query = " ".join(entidades[:3]) or titulo[:60]
    cenas: list[dict[str, str]] = []
    for idx in range(qtd_cenas):
        ent = entidades[idx % len(entidades)].lower() if entidades else ""
        cenas.append({
            "tipo": "entidade_especifica" if ent else "conceito_acao",
            "entidade_obrigatoria": ent,
            "query_video": base_query,
            "query_wikimedia": base_query,
            "movimento": movimentos[idx % len(movimentos)],
        })
    return cenas


# ---------------------------------------------------------------------------
# 2. CAMADA 1: VÍDEO PEXELS / PIXABAY COM VALIDAÇÃO ESTRITA DE RELEVÂNCIA
# ---------------------------------------------------------------------------
def _texto_tem_bloqueio(texto: str, bloqueios: set[str]) -> bool:
    t = _normalizar(texto)
    return any(b in t for b in bloqueios if b)


def _video_passa_relevancia(
    meta_texto: str,
    tipo: str,
    entidade_obrigatoria: str,
    bloqueios: set[str],
) -> bool:
    """
    Evita o falso positivo clássico: se a cena pede 'lalibela' e o Pixabay devolve
    um barco em Dubrovnik porque bateu só na palavra 'church' ou 'city', rejeita!
    """
    if _texto_tem_bloqueio(meta_texto, bloqueios):
        return False
    if tipo == "entidade_especifica" and entidade_obrigatoria:
        tokens = [tok for tok in re.split(r"[\s\-_]+", _normalizar(entidade_obrigatoria)) if len(tok) >= 3]
        t_norm = _normalizar(meta_texto)
        if tokens and not all(tok in t_norm for tok in tokens):
            return False
    return True


def _buscar_video_pexels(
    query: str,
    formato: str,
    tipo: str,
    entidade_obrigatoria: str,
    bloqueios: set[str],
    usados: set[str],
    pasta_saida: Path,
) -> dict[str, Any] | None:
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
        return None
    orient = "portrait" if formato == "shorts" else "landscape"
    url = (
        f"https://api.pexels.com/videos/search?query={urllib.parse.quote(query)}"
        f"&orientation={orient}&per_page=10"
    )
    try:
        data = _http_get_json(url, headers={"Authorization": api_key})
    except Exception:
        return None

    videos = data.get("videos", [])
    if not isinstance(videos, list):
        return None

    for vid in videos:
        if not isinstance(vid, dict):
            continue
        vid_id = f"pexels_{vid.get('id')}"
        if vid_id in usados:
            continue
        dur = float(vid.get("duration", 0) or 0)
        if dur < 4:
            continue
        meta_texto = f"{vid.get('url', '')} {vid.get('user', {}).get('name', '')}"
        if not _video_passa_relevancia(meta_texto, tipo, entidade_obrigatoria, bloqueios):
            continue

        arquivos = vid.get("video_files", [])
        if not isinstance(arquivos, list):
            continue
        candidatos = [
            f for f in arquivos
            if isinstance(f, dict)
            and f.get("file_type") == "video/mp4"
            and int(f.get("width", 0) or 0) >= 720
            and f.get("link")
        ]
        if not candidatos:
            continue
        escolhido = sorted(candidatos, key=lambda x: int(x.get("width", 0) or 0))[0]
        destino = pasta_saida / f"{vid_id}.mp4"
        if _baixar_arquivo(str(escolhido["link"]), destino):
            usados.add(vid_id)
            return {
                "caminho_local": str(destino),
                "fonte": "pexels",
                "id": vid_id,
                "credito": f"Video: Pexels ({vid.get('url', '')})",
            }
    return None


def _buscar_video_pixabay(
    query: str,
    tipo: str,
    entidade_obrigatoria: str,
    bloqueios: set[str],
    usados: set[str],
    pasta_saida: Path,
) -> dict[str, Any] | None:
    api_key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return None
    url = (
        f"https://pixabay.com/api/videos/?key={urllib.parse.quote(api_key)}"
        f"&q={urllib.parse.quote(query)}&video_type=film&per_page=10&safesearch=true"
    )
    try:
        data = _http_get_json(url)
    except Exception:
        return None

    hits = data.get("hits", [])
    if not isinstance(hits, list):
        return None

    for hit in hits:
        if not isinstance(hit, dict):
            continue
        vid_id = f"pixabay_{hit.get('id')}"
        if vid_id in usados:
            continue
        dur = float(hit.get("duration", 0) or 0)
        if dur < 4:
            continue
        meta_texto = f"{hit.get('tags', '')} {hit.get('pageURL', '')}"
        if not _video_passa_relevancia(meta_texto, tipo, entidade_obrigatoria, bloqueios):
            continue

        videos_obj = hit.get("videos", {})
        if not isinstance(videos_obj, dict):
            continue
        escolhido = videos_obj.get("medium") or videos_obj.get("large") or videos_obj.get("small")
        if not isinstance(escolhido, dict) or not escolhido.get("url"):
            continue
        destino = pasta_saida / f"{vid_id}.mp4"
        if _baixar_arquivo(str(escolhido["url"]), destino):
            usados.add(vid_id)
            return {
                "caminho_local": str(destino),
                "fonte": "pixabay",
                "id": vid_id,
                "credito": f"Video: Pixabay ({hit.get('pageURL', '')})",
            }
    return None


# ---------------------------------------------------------------------------
# 3. CAMADA 2: FOTO REAL NO WIKIMEDIA COMMONS + KEN BURNS (FFMPEG)
# ---------------------------------------------------------------------------
def _buscar_foto_wikimedia(
    query: str,
    usados: set[str],
    pasta_saida: Path,
) -> dict[str, Any] | None:
    """Busca foto real em alta resolução no Wikimedia Commons (sem precisar de API key)."""
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": "6",
        "gsrlimit": "12",
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1920",
        "format": "json",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    try:
        data = _http_get_json(url, headers={"User-Agent": USER_AGENT_WIKIMEDIA})
    except Exception:
        return None

    pages = data.get("query", {}).get("pages", {})
    if not isinstance(pages, dict):
        return None

    for page_id, page in pages.items():
        if not isinstance(page, dict):
            continue
        wiki_id = f"wikimedia_{page_id}"
        if wiki_id in usados:
            continue
        titulo_arq = str(page.get("title", "")).lower()
        # Ignora mapas, brasões, logos e diagramas de texto
        if any(p in titulo_arq for p in ("map", "logo", "flag", "coat_of_arms", "diagram", "chart", ".svg", ".pdf")):
            continue

        infos = page.get("imageinfo", [])
        if not isinstance(infos, list) or not infos:
            continue
        info = infos[0]
        if not isinstance(info, dict):
            continue
        mime = str(info.get("mime", "")).lower()
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        largura = int(info.get("width", 0) or 0)
        altura = int(info.get("height", 0) or 0)
        if largura < 800 or altura < 500:
            continue

        img_url = str(info.get("thumburl") or info.get("url") or "")
        if not img_url:
            continue

        ext = ".png" if mime == "image/png" else ".jpg"
        destino = pasta_saida / f"{wiki_id}{ext}"
        if _baixar_arquivo(img_url, destino, headers={"User-Agent": USER_AGENT_WIKIMEDIA}):
            usados.add(wiki_id)
            extmeta = info.get("extmetadata", {}) if isinstance(info.get("extmetadata"), dict) else {}
            autor = _limpar_html(str(extmeta.get("Artist", {}).get("value", ""))) or "Wikimedia Commons"
            licenca = _limpar_html(str(extmeta.get("LicenseShortName", {}).get("value", ""))) or "CC/PD"
            return {
                "caminho_foto": str(destino),
                "id": wiki_id,
                "credito": f"Foto: {autor} ({licenca}) via Wikimedia Commons",
            }
    return None


def converter_foto_para_clipe_ken_burns(
    caminho_foto: str,
    caminho_saida: str,
    duracao_seg: float = 5.0,
    formato: str = "shorts",
    movimento: str = "zoom_in",
    fps: int = 30,
) -> str:
    """
    Transforma uma foto real em clipe MP4 com movimento de câmera cinematográfico (Ken Burns),
    pronto para entrar diretamente no `montar_video_unico()`.
    """
    largura, altura = (1080, 1920) if formato == "shorts" else (1920, 1080)
    frames = max(30, int(round(duracao_seg * fps)))

    # Escala prévia com margem (1.25x) para zoom/pan sem bordas pretas e sem trepidação
    w_pre = int(largura * 1.25)
    h_pre = int(altura * 1.25)

    if movimento == "zoom_out":
        z_expr = f"max(1.0,1.18-0.18*on/{frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif movimento == "pan_left":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*(1-on/{frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif movimento == "pan_right":
        z_expr = "1.14"
        x_expr = f"(iw-iw/zoom)*(on/{frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    else:  # zoom_in
        z_expr = f"min(1.18,1.0+0.18*on/{frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    filtro = (
        f"scale={w_pre}:{h_pre}:force_original_aspect_ratio=increase,"
        f"crop={w_pre}:{h_pre},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={largura}x{altura}:fps={fps},"
        f"eq=contrast=1.06:brightness=-0.02:saturation=1.05,"
        f"vignette=PI/6,"
        f"format=yuv420p"
    )

    Path(caminho_saida).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", caminho_foto,
        "-vf", filtro,
        "-t", str(duracao_seg),
        "-an",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        caminho_saida,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return caminho_saida


# ---------------------------------------------------------------------------
# 4. FUNÇÃO PRINCIPAL (PLUG-AND-PLAY NO main.py OU pipeline_longo_v4.py)
# ---------------------------------------------------------------------------
def capturar_midia_tematica(
    titulo: str,
    roteiro: str,
    cfg: dict[str, Any],
    formato: str = "shorts",
    qtd_desejada: int = 8,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Orquestrador visual por cena:
    1. Planeja queries específicas em inglês a partir do título e roteiro.
    2. Para cada cena: tenta VÍDEO no Pexels/Pixabay (com filtro estrito de entidade).
    3. Se não achar vídeo compatível, busca FOTO REAL no Wikimedia Commons e gera clipe Ken Burns.
    4. Retorna (clipes, creditos_descricao) pronto para `montar_video_unico()`.
    """
    edicao = cfg.get("edicao", {}) if isinstance(cfg.get("edicao"), dict) else {}
    cap_cfg = cfg.get("captura", {}) if isinstance(cfg.get("captura"), dict) else {}
    canal_cfg = cfg.get("canal", {}) if isinstance(cfg.get("canal"), dict) else {}

    duracao_corte = float(
        edicao.get("duracao_corte_short_seg", 4.0)
        if formato == "shorts"
        else edicao.get("duracao_corte_longo_seg", 6.5)
    )
    fps = int(edicao.get("fps", 30))
    nicho = str(canal_cfg.get("nicho", ""))

    bloqueios = set(TAGS_BLOQUEADAS_PADRAO)
    extras = cap_cfg.get("tags_bloqueadas_extras", [])
    if isinstance(extras, list):
        bloqueios.update(_normalizar(str(x)) for x in extras if x)

    pasta_run = TEMP_VISUAL_DIR / hashlib.md5(f"{titulo}_{formato}".encode("utf-8")).hexdigest()[:10]
    pasta_run.mkdir(parents=True, exist_ok=True)

    cenas = planejar_cenas_visuais(titulo=titulo, roteiro=roteiro, qtd_cenas=qtd_desejada, nicho=nicho)
    clipes: list[dict[str, Any]] = []
    creditos: list[str] = []
    usados: set[str] = set()

    for idx, cena in enumerate(cenas):
        tipo = cena["tipo"]
        entidade = cena["entidade_obrigatoria"]
        q_vid = cena["query_video"]
        q_wiki = cena["query_wikimedia"]
        mov = cena["movimento"]

        # Passo 1: tenta VÍDEO real (Pexels -> Pixabay) com validação estrita de relevância
        achado = _buscar_video_pexels(q_vid, formato, tipo, entidade, bloqueios, usados, pasta_run)
        if not achado:
            achado = _buscar_video_pixabay(q_vid, tipo, entidade, bloqueios, usados, pasta_run)

        if achado:
            print(f" [VISUAL {idx + 1}/{len(cenas)}] Vídeo validado ({achado['fonte']}): {q_vid}")
            clipes.append(achado)
            continue

        # Passo 2: não achou vídeo real daquele tema -> vai para FOTO REAL no Wikimedia + Ken Burns
        foto = _buscar_foto_wikimedia(q_wiki, usados, pasta_run)
        if foto:
            clipe_kb = pasta_run / f"kb_{idx:03d}_{foto['id']}.mp4"
            try:
                converter_foto_para_clipe_ken_burns(
                    caminho_foto=foto["caminho_foto"],
                    caminho_saida=str(clipe_kb),
                    duracao_seg=duracao_corte + 1.0,
                    formato=formato,
                    movimento=mov,
                    fps=fps,
                )
                print(f" [VISUAL {idx + 1}/{len(cenas)}] Foto real Wikimedia + Ken Burns ({mov}): {q_wiki}")
                clipes.append({
                    "caminho_local": str(clipe_kb),
                    "fonte": "wikimedia_ken_burns",
                    "id": foto["id"],
                    "credito": foto["credito"],
                })
                creditos.append(str(foto["credito"]))
                continue
            except Exception as exc:
                print(f" [AVISO] Falha no Ken Burns para {q_wiki}: {exc}")

        # Passo 3: fallback sem trava de entidade apenas para não deixar cena vazia
        if tipo == "entidade_especifica":
            achado_fb = _buscar_video_pexels(q_vid, formato, "conceito_acao", "", bloqueios, usados, pasta_run)
            if not achado_fb:
                achado_fb = _buscar_video_pixabay(q_vid, "conceito_acao", "", bloqueios, usados, pasta_run)
            if achado_fb:
                print(f" [VISUAL {idx + 1}/{len(cenas)}] Fallback vídeo ({achado_fb['fonte']}): {q_vid}")
                clipes.append(achado_fb)

    return clipes, list(dict.fromkeys(creditos))