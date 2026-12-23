"""
Gerador de Roteiros v3.1 dedicado ao canal FAROL DOS SALMOS (Orações • Salmos • Palavra de Fé).

Compatível 100% com `main.py` v2 do Farol dos Salmos:
- Retorna exatamente 4 valores: `(titulo, texto_narracao, descricao_unica, texto_thumb)`.
- Usa cascata atualizada Gemini (`gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-3.5-flash-lite`,
  `gemini-2.0-flash`) + fallback Groq (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`).
- Bloqueia qualquer tom de segredos, mistérios, curiosidades ou arqueologia.
- Inclui catálogo devocional curado de fallback para nunca falhar por limite temporário de API.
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
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-2.0-flash",
)

GROQ_MODELOS = (
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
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
)

CATALOGO_FALLBACK_SHORT: list[dict[str, str]] = [
    {
        "titulo": "Oração do Salmo 91 Para Proteger Sua Casa e Sua Família Hoje",
        "texto_thumb": "SALMO 91 HOJE",
        "descricao": "Receba esta oração inspirada no Salmo 91 para trazer paz, proteção e esperança para o seu lar. Escreva Amém nos comentários.",
        "narracao": (
            "Feche os olhos por um instante e receba esta palavra de paz. "
            "No Salmo noventa e um, a Escritura nos lembra: aquele que habita no esconderijo do Altíssimo, à sombra do Onipotente descansará. "
            "Senhor, neste momento eu entrego a minha casa, a minha família e cada preocupação que pesa no meu peito em Tuas mãos. "
            "Guarda os nossos caminhos, acalma a ansiedade e renova a nossa esperança hoje. "
            "Se esta oração falou ao seu coração, escreva Amém nos comentários e compartilhe com quem precisa de paz."
        ),
    },
    {
        "titulo": "Uma Palavra do Salmo 23 Para Acalmar o Coração Cansado",
        "texto_thumb": "PAZ NO CORAÇÃO",
        "descricao": "Uma breve meditação no Salmo 23 para renovar suas forças e lembrar que você não caminha sozinho. Deixe seu Amém.",
        "narracao": (
            "Se o seu coração hoje está cansado, escute esta promessa do Salmo vinte e três: "
            "O Senhor é o meu pastor, nada me faltará. Ainda que eu ande pelo vale da sombra da morte, não temerei mal algum, porque Tu estás comigo. "
            "Pai, restaura hoje as forças de quem está quase desistindo. Traz alívio para a mente agitada, direção para as decisões difíceis e paz verdadeira para o lar. "
            "Receba essa bênção sobre a sua vida e digite Amém nos comentários."
        ),
    },
    {
        "titulo": "Oração da Manhã: Entregue Seus Planos nas Mãos de Deus",
        "texto_thumb": "ORAÇÃO DA MANHÃ",
        "descricao": "Comece o dia com fé e esperança com esta oração inspirada em Lamentações 3:22-23 e Salmo 5. Compartilhe com quem você ama.",
        "narracao": (
            "Antes que a correria do dia comece, entregue o seu caminho ao Senhor. "
            "A Bíblia nos assegura que as misericórdias de Deus se renovam a cada manhã e grande é a Sua fidelidade. "
            "Senhor, abençoa este novo dia, abre portas onde parece não haver saída, protege o nosso trabalho e guarda quem amamos de todo mal. "
            "Que a Tua paz caminhe à nossa frente em cada passo. Se você crê, escreva Amém nos comentários."
        ),
    },
    {
        "titulo": "Não Temas: A Promessa de Isaías 41:10 Para Dias Difíceis",
        "texto_thumb": "NÃO TEMAS",
        "descricao": "Palavra bíblica de fé e coragem baseada em Isaías 41:10 para fortalecer sua alma em tempos difíceis.",
        "narracao": (
            "Quando o medo tentar falar mais alto hoje, lembre-se do que está escrito em Isaías quarenta e um, versículo dez: "
            "Não temas, porque Eu sou contigo; não te assombres, porque Eu sou o teu Deus; Eu te fortaleço e te ajudo. "
            "Senhor, sustenta agora quem atravessa uma tempestade silenciosa. Transforma o choro em esperança e a incerteza em confiança firme na Tua presença. "
            "Receba esta palavra de fé hoje e escreva Amém nos comentários."
        ),
    },
]

CATALOGO_FALLBACK_LONGO: list[dict[str, str]] = [
    {
        "titulo": "Oração do Salmo 91 e Salmo 23 Para Acalmar a Ansiedade e Abençoar Seu Lar",
        "texto_thumb": "SALMO 91 E 23",
        "descricao": "Reserve alguns minutos de silêncio para ouvir esta oração guiada e meditação nos Salmos 91 e 23, pedindo paz, proteção e renovação para sua família.",
        "narracao": (
            "Respire fundo por um instante e deixe de lado, agora, o peso das preocupações que acompanharam o seu dia. "
            "Este é um momento de silêncio, de fé e de descanso na presença de Deus. "
            "Muitas vezes o coração se agita diante das incertezas, das contas, da saúde de quem amamos ou do cansaço acumulado. "
            "Mas a Palavra de Deus continua sendo um farol seguro em meio à noite mais escura. "
            "No Salmo noventa e um, somos convidados a confiar sem medo: aquele que habita no esconderijo do Altíssimo, à sombra do Onipotente descansará. "
            "Direi do Senhor: Ele é o meu Deus, o meu refúgio, a minha fortaleza, e nEle confiarei. "
            "Essa promessa não diz que nunca enfrentaremos ventos fortes, mas garante que não atravessaremos nenhum vale sozinhos. "
            "E o Salmo vinte e três completa esse consolo dizendo: O Senhor é o meu pastor, nada me faltará. "
            "Ele refrigera a minha alma e me guia pelas veredas da justiça por amor do Seu nome. "
            "Quero convidar você a unir o seu coração em oração comigo agora. "
            "Senhor nosso Deus, Pai de misericórdia e paz, nós colocamos diante de Ti cada pessoa que está ouvindo esta oração neste momento. "
            "Tu conheces as lutas silenciosas, as lágrimas escondidas e os pedidos que ainda não foram ditos em voz alta. "
            "Estende a Tua mão poderosa sobre este lar. Traz cura onde há dor, provisão onde há escassez, reconciliação onde há distância e serenidade onde a ansiedade tem roubado o sono. "
            "Livra esta família de todo mal, fortalece a fé de quem estava quase sem forças e acende novamente a chama da esperança. "
            "Nós Te agradecemos porque a Tua graça nos basta e a Tua fidelidade permanece para sempre. "
            "Em nome de Jesus, amém. Se esta oração trouxe paz ao seu coração, escreva Amém nos comentários e envie este vídeo para alguém que precisa ouvir uma palavra de fé hoje."
        ),
    }
]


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
                print(f"    [AVISO Gemini {modelo}] HTTP {resp.status_code}")
                continue
            data = resp.json()
            cands = data.get("candidates", [])
            if isinstance(cands, list) and cands:
                parts = cands[0].get("content", {}).get("parts", [])
                if isinstance(parts, list) and parts:
                    return str(parts[0].get("text", ""))
        except Exception as exc:
            print(f"    [AVISO Gemini {modelo}] {exc}")
            continue
    return ""


def _chamar_groq(prompt: str, api_key: str) -> str:
    for modelo in GROQ_MODELOS:
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": modelo,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.75,
                },
                timeout=45,
            )
            if resp.status_code != 200:
                print(f"    [AVISO Groq {modelo}] HTTP {resp.status_code}")
                continue
            data = resp.json()
            choices = data.get("choices", [])
            if isinstance(choices, list) and choices:
                return str(choices[0].get("message", {}).get("content", ""))
        except Exception as exc:
            print(f"    [AVISO Groq {modelo}] {exc}")
            continue
    return ""


def _fallback_curado(
    eh_short: bool,
    titulos_ja_usados: list[str] | None = None,
) -> tuple[str, str, str, str]:
    usados = {(t or "").strip().lower() for t in (titulos_ja_usados or [])}
    lista = CATALOGO_FALLBACK_SHORT if eh_short else CATALOGO_FALLBACK_LONGO
    livres = [item for item in lista if item["titulo"].strip().lower() not in usados]
    escolhido = random.choice(livres if livres else lista)
    return (
        escolhido["titulo"],
        escolhido["narracao"],
        escolhido["descricao"],
        escolhido["texto_thumb"],
    )


def gerar_roteiro_automatico(
    cfg: dict[str, Any],
    formato: str = "shorts",
    titulos_ja_usados: list[str] | None = None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """
    Gera um roteiro devocional (Oração, Salmo ou Palavra de Fé e Esperança)
    retornando exatamente 4 valores: `(titulo, texto_narracao, descricao_unica, texto_thumb)`.
    """
    canal_cfg = cfg.get("canal", {}) if isinstance(cfg.get("canal"), dict) else {}
    canal_nome = str(canal_cfg.get("nome", "Farol dos Salmos"))
    eh_short = formato == "shorts"

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not gemini_key and not groq_key:
        print("    [AVISO] Sem GEMINI_API_KEY/GROQ_API_KEY — usando oração curada de fallback.")
        return _fallback_curado(eh_short, titulos_ja_usados)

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
        f"Referências sugeridas (escolha uma passagem bíblica real): {pilar_refs}\n"
        f"Idioma: Português do Brasil, acolhedor, humano, sereno e reverente.\n"
        f"{regras_tamanho}\n"
        f"{evitar}\n"
        f"PROIBIÇÕES ABSOLUTAS:\n"
        f"- NUNCA use tom de curiosidade, mistério, segredo oculto, arqueologia ou sensacionalismo.\n"
        f"- NUNCA use palavras como 'segredo', 'mistério', 'ninguém te contou', 'oculto', 'proibido' ou 'curiosidade'.\n"
        f"- Cite apenas passagens reais da Bíblia.\n"
        f"- O título deve ter no máximo 72 caracteres, transmitir fé, paz ou oração.\n"
        f"- 'texto_thumb' deve ter de 2 a 4 palavras em MAIÚSCULAS para a capa (ex.: 'SALMO 91 HOJE', 'PAZ NO CORAÇÃO').\n"
        f"- 'descricao' deve ter 2 frases acolhedoras convidando a comentar 'Amém'.\n"
        f"- A narração deve ser texto corrido pronto para leitura em voz alta (sem colchetes, sem asteriscos, sem emojis).\n"
        f"- Responda APENAS com um JSON válido neste formato exato:\n"
        f'{{"titulo": "...", "narracao": "...", "descricao": "...", "texto_thumb": "..."}}'
    )

    for tentativa in range(1, 4):
        texto_resp = _chamar_gemini(prompt, gemini_key) if gemini_key else ""
        if not texto_resp and groq_key:
            texto_resp = _chamar_groq(prompt, groq_key)

        parsed = _extrair_json(texto_resp)
        titulo = str(parsed.get("titulo", "")).strip()
        narracao = str(parsed.get("narracao", "")).strip()
        descricao = str(parsed.get("descricao", "")).strip() or (
            f"{titulo}. Receba esta palavra de fé e esperança e escreva Amém nos comentários."
        )
        texto_thumb = str(parsed.get("texto_thumb", "")).strip().upper() or "PALAVRA DE FÉ"

        if len(titulo) < 10 or len(narracao) < 60:
            print(f"    [AVISO] Tentativa {tentativa}: retorno curto ou inválido.")
            continue

        if _contem_tom_curiosidade(titulo, narracao):
            print(f"    [BLOQUEADO] Tentativa {tentativa} caiu em tom de curiosidade ('{titulo}'). Regenerando...")
            continue

        return titulo, narracao, descricao, texto_thumb

    print("    [FALLBACK] APIs indisponíveis no momento — usando oração devocional curada.")
    return _fallback_curado(eh_short, titulos_ja_usados)