"""Grounded, explicitly extractive fallback; never impersonates a language model."""
import re
import unicodedata


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if unicodedata.category(c) != 'Mn')


def is_inventory(chunk):
    m = chunk.get('metadata') or {}
    kind = normalized(str(m.get('record_type', '')))
    text = chunk.get('text') or ''
    return ('inventario' in kind or 'manifest' in str(m.get('record_id', '')).lower()
            or len(re.findall(r'\b\d+ bytes\b', text)) >= 2)


def rank_content(question, chunks, terms, limit=8):
    needles = [normalized(t) for t in terms]
    ranked = []
    for index, chunk in enumerate(chunks):
        if is_inventory(chunk):
            continue
        text = normalized(chunk.get('text') or '')
        overlap = sum(bool(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', text)) for t in needles)
        # Unrelated vector neighbours must not masquerade as supporting evidence.
        if needles and not overlap:
            continue
        ranked.append((-overlap, index, chunk))
    ranked.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in ranked[:limit]]


def extractive_answer(question, chunks, terms):
    needles = [normalized(t) for t in terms]
    passages = []
    seen = set()
    for number, chunk in enumerate(chunks, 1):
        if is_inventory(chunk):
            continue
        text = chunk.get('text') or ''
        for sentence in re.split(r'(?<=[.!?])\s+|\n+', text):
            sentence = re.sub(r'\s+', ' ', sentence).strip()
            key = normalized(sentence)
            if len(sentence) < 35 or key in seen:
                continue
            score = sum(bool(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', key)) for t in needles)
            if not score or sentence.endswith('?'):
                continue
            if any(x in key for x in ('source_path', 'sha256', 'duplicate_content', 'copied_to')):
                continue
            seen.add(key)
            passages.append((-score, number, sentence))
    passages.sort(key=lambda x: (x[0], x[1]))
    if not passages:
        return 'No encuentro un fragmento con contenido suficiente para responder a esa pregunta. No voy a sustituirlo por una respuesta genérica. Prueba indicando el concepto o documento concreto.'
    lines = ['He encontrado estos pasajes relacionados en tus fuentes (extractos, no una respuesta generada por IA):']
    for _, number, sentence in passages[:3]:
        meta = chunks[number - 1].get('metadata') or {}
        source = meta.get('source_name') or meta.get('patient_code') or 'Fuente guardada'
        excerpt = sentence if len(sentence) <= 900 else sentence[:900] + '…'
        lines.append(f'\n[{number}] {source}\n«{excerpt}»')
    return '\n'.join(lines)
