"""
Gerador de Roteiros dedicado ao canal FAROL DOS SALMOS (Orações • Salmos • Palavra de Fé).

Diferencia o Farol dos Salmos do Subsolo Sagrado:
- PROÍBE tom de segredos, mistérios, curiosidades, teorias ou arqueologia clickbait.
- Gera exclusivamente orações guiadas, salmos meditados, versículos bíblicos e palavras
  de fé, consolo, esperança, gratidão e paz para o coração.
- Mantém assinatura 100% compatível com `main.py` (`gerar_roteiro_automatico`).
"""

from __future__ import annotations

import json
import os
import random
import re
from typing import Any

import requests

GEMINI_MODELOS = (
    os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.5-flash-lite",
)

PILARES_FE = [
    (
        "oracao_manha_esperanca",
        "Oração da manhã para entregar o dia nas mãos de Deus, renovar a esperança e trazer paz ao coração.",
        "Salmo 5:3 / Lamentações 3:22-23",
    ),
    (
        "salmo_protecao_refugio",
        "Meditação e oração baseada em um Salmo de proteção, livramento e abrigo para a família.",
        "Salmo 91 / Salmo 121 / Salmo 46",
    ),
    (
        "consolo_ansiedade_cansaco",
        "Palavra bíblica de acolhimento para quem está cansado, ansioso ou passando por um momento difícil.",
        "Mateus 11:28 / Filipenses 4:6-7 / Salmo 23",
    ),
    (
        "fe_dias_dificeis",
        "Mensagem de fé e encorajamento lembrando que Deus não abandona ninguém na tempestade.",
        "Isaías 41:10 / Salmo 34:18 / Josué 1:9",
    ),
    (
        "oracao_noite_paz",
        "Oração serena para o fim do dia, entregando preocupações, agradecendo e pedindo descanso em paz.",
        "Salmo 4:8 / Salmo 127:2",
    ),
    (
        "gratidao_bencao_familia",
        "Palavra de gratidão, bênção sobre o lar, saúde, trabalho e renovação espiritual.",
        "Números 6:24-26 / Salmo 103 / Provérbios 3:5-6",
    ),
]

TERMOS_PROIBIDOS_CURIOSIDADE = (
    "segredo",
    "segredos",
    "mistério",
    "misterio",
    "curiosidade",
    "curiosidades",
    "ninguém te contou",
    "ninguem te contou",
    "escondido",
    "oculto",
    "ocultos",
    "proibido",
    "proibidos",
    "arqueologia",
    "enigma",
    "código secreto",
    "codigo secreto",
    "teoria",
    "o que a igreja esconde",
)


def _extrair_json(texto: str) -> dict[str, Any]:
    limpo = (texto or "").strip()
    limpo = re.sub(r"^```(?:json)?\s*", "", limpo)
    limpo = re.sub(r"\s*```$", "", limpo)
    try:
        obj = json.loads(limpo)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        m = re.search(r"\{[\s\S]*\}", limpo)
        if not m:
            return {}
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}


def _contem_tom_curiosidade(titulo: str, narracao: str) -> bool:
    t_norm = (titulo or "").lower()
    n_norm = (narracao or "").lower()
    if any(termo in t_norm for termo in TERMOS_PROIBIDOS_CURIOSIDADE):
        return True
    if any(termo in n_norm[:260] for termo in TERMOS_PROIBIDOS_CURIOSIDADE):
        return True
    return False


def _chamar_gemini(prompt: str, api_key: str) -> str:
    for modelo in GEMINI_MODELOS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.75,
                "responseMimeType": "application/json",
            },
        }
        try:
            resp = requests.post(url, params={"key": api_key}, json=payload, timeout=45)
            if resp.status_code != 200:
                continue
            data = resp.json()
            cands = data.get("candidates", [])
            if isinstance(cands, list) and cands:
                parts = cands[0].get("content", {}).get("parts", [])
                if isinstance(parts, list) and parts:
                    return str(parts[0].get("text", ""))
        except Exception:
            continue
    return ""


def _chamar_groq(prompt: str, api_key: str) -> str:
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.75,
            },
            timeout=45,
        )
        if resp.status_code != 200:
            return ""
        data = resp.json()
        choices = data.get("choices", [])
        if isinstance(choices, list) and choices:
            return str(choices[0].get("message", {}).get("content", ""))
    except Exception:
        return ""
    return ""


def gerar_roteiro_automatico(
    cfg: dict[str, Any],
    formato: str = "shorts",
    titulos_ja_usados: list[str] | None = None,
) -> tuple[str | None, str | None]:
    """
    Gera um roteiro devocional (Oração, Salmo ou Palavra de Fé e Esperança)
    para o Farol dos Salmos, bloqueando qualquer desvio para curiosidades/segredos.
    """
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not gemini_key and not groq_key:
        print(" [AVISO] GEMINI_API_KEY e GROQ_API_KEY não definidas.")
        return None, None

    canal_cfg = cfg.get("canal", {}) if isinstance(cfg.get("canal"), dict) else {}
    canal_nome = str(canal_cfg.get("nome", "Farol dos Salmos"))
    eh_short = formato == "shorts"

    pilar_id, pilar_desc, pilar_refs = random.choice(PILARES_FE)

    evitar = ""
    if titulos_ja_usados:
        lista = "\n".join(f"- {t}" for t in titulos_ja_usados[-20:])
        evitar = f"\nNÃO repita nem faça variações parecidas com estes títulos já publicados:\n{lista}\n"

    if eh_short:
        regras_tamanho = (
            "Formato: YouTube Shorts devocional (35 a 50 segundos de fala serena).\n"
            "Escreva entre 75 e 110 palavras na narração.\n"
            "Estrutura: (1) abertura acolhedora direta ao coração de quem ouve, "
            "(2) um versículo ou trecho real da Bíblia/Salmo citado com clareza, "
            "(3) uma oração curta de fé e esperança, e (4) fechamento gentil convidando a responder 'Amém'."
        )
    else:
        regras_tamanho = (
            "Formato: Vídeo longo devocional de oração e meditação bíblica (3 a 5 minutos de fala calma).\n"
            "Escreva entre 420 e 620 palavras na narração.\n"
            "Estrutura: (1) acolhimento sereno para quem busca paz hoje, "
            "(2) leitura pausada de um Salmo ou passagem bíblica real, "
            "(3) reflexão prática de fé, esperança e consolo para a vida diária, "
            "(4) oração guiada sincera pela família, saúde e paz no coração, "
            "(5) encerramento amoroso convidando a escrever 'Amém' e compartilhar com alguém querido."
        )

    prompt = (
        f"Você é o escritor devocional do canal '{canal_nome}' (Orações • Salmos • Palavra de Fé).\n"
        f"Sua missão é levar paz, esperança, fé cristã genuína, oração e a Palavra da Bíblia às pessoas.\n"
        f"Tema sorteado hoje ({pilar_id}): {pilar_desc}\n"
        f"Referências sugeridas (escolha uma ou outra passagem bíblica real): {pilar_refs}\n"
        f"Idioma: Português do Brasil, acolhedor, humano, sereno e reverente.\n"
        f"{regras_tamanho}\n"
        f"{evitar}\n"
        f"PROIBIÇÕES ABSOLUTAS:\n"
        f"- NUNCA use tom de curiosidade, mistério, segredo oculto, arqueologia ou sensacionalismo.\n"
        f"- NUNCA use palavras como 'segredo', 'mistério', 'ninguém te contou', 'oculto', 'proibido' ou 'curiosidade'.\n"
        f"- Não invente versículos falsos: cite apenas passagens reais da Bíblia (Salmos, Evangelhos, Isaías, Provérbios, etc.).\n"
        f"- O título deve ter no máximo 72 caracteres, transmitir fé, paz ou oração (sem aspas e sem < ou >).\n"
        f"- A narração deve ser texto corrido pronto para leitura em voz alta (sem colchetes, sem asteriscos, sem emojis).\n"
        f"- Responda APENAS com um JSON válido neste formato exato:\n"
        f'{{"titulo": "...", "narracao": "..."}}'
    )

    for tentativa in range(1, 4):
        texto_resp = _chamar_gemini(prompt, gemini_key) if gemini_key else ""
        if not texto_resp and groq_key:
            texto_resp = _chamar_groq(prompt, groq_key)

        parsed = _extrair_json(texto_resp)
        titulo = str(parsed.get("titulo", "")).strip()
        narracao = str(parsed.get("narracao", "")).strip()

        if len(titulo) < 10 or len(narracao) < 60:
            print(f"    [AVISO] Tentativa {tentativa}: retorno curto ou inválido.")
            continue

        if _contem_tom_curiosidade(titulo, narracao):
            print(f"    [BLOQUEADO] Tentativa {tentativa} caiu em tom de curiosidade/segredo ('{titulo}'). Regenerando...")
            continue

        return titulo, narracao

    return None, None
