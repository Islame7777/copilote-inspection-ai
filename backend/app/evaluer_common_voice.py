"""Mesure locale WER et rejet d'intentions hors domaine sur Common Voice Spontaneous Speech FR."""
import argparse
import csv
import json
import os
import re
import statistics
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from app import evaluer_voix, voice, voice_commands


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset', default='/data/voix/sps-corpus-5.0-fr')
    parser.add_argument('--limit', type=int, default=30)
    parser.add_argument('--output', default='/tmp/vistara-common-voice-eval.json')
    args = parser.parse_args()
    root = Path(args.dataset)
    samples = []
    with (root / 'ss-corpus-fr.tsv').open(encoding='utf-8-sig', newline='') as handle:
        rows = csv.DictReader(handle, delimiter='\t')
        for row in rows:
            reference = (row.get('transcription') or '').strip()
            try:
                duration = int(row.get('duration_ms') or 0)
                votes = int(row.get('votes') or 0)
            except ValueError:
                continue
            audio = root / 'audios' / (row.get('audio_file') or '')
            if reference and votes >= 1 and 4000 <= duration <= 60000 and audio.is_file():
                samples.append((audio, reference))
            if len(samples) >= args.limit:
                break
    if len(samples) < args.limit:
        raise SystemExit(f'Only {len(samples)} validated, available samples; requested {args.limit}.')

    # Real spontaneous speech, but out-of-domain for industrial inspection.
    # The expected label is deliberately limited to the negative class.
    expected = ['inconnue'] * len(samples)
    rules = [voice_commands.extraire_commande(reference).action for _, reference in samples]
    lexicon = sorted({term.casefold() for term in voice.charger_lexique().get('termes', [])})
    raw_metrics = evaluer_voix.evaluer_mode(samples, False, None, lexicon)
    guided_metrics = evaluer_voix.evaluer_mode(samples, True, None, lexicon)

    llm = {"status": "unavailable"}
    base_url = os.getenv('OLLAMA_BASE_URL', 'http://host.docker.internal:11434').rstrip('/')
    model = os.getenv('OLLAMA_MODEL', 'qwen2.5:3b')
    prompt_rows = [{"id": i, "text": reference} for i, (_, reference) in enumerate(samples)]
    prompt = (
        "Classe chaque transcription française pour une application d'inspection industrielle. "
        "Intentions autorisées: detecter, question_image, afficher_heatmap, resumer, arreter, inconnue. "
        "Les textes de ce corpus sont des conversations générales sans image ni équipement; réponds inconnue "
        "sauf demande explicite d'une action de cette application. N'invente aucune intention. "
        "Retourne uniquement un objet JSON {\"items\":[{\"id\":0,\"intent\":\"inconnue\"}]}.\n" +
        json.dumps(prompt_rows, ensure_ascii=False)
    )
    try:
        body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                           "format": "json"}).encode('utf-8')
        req = urllib.request.Request(base_url + '/api/generate', data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as response:
            result = json.loads(response.read())
        parsed = json.loads(result.get('response', '{}'))
        llm_preds = {int(item['id']): item['intent'] for item in parsed.get('items', [])}
        correct = sum(llm_preds.get(i) == expected[i] for i in range(len(expected)))
        llm = {"status": "ok" if len(llm_preds) == len(expected) else "partial",
               "model": model, "accuracy": correct / len(expected),
               "predictions": [llm_preds.get(i) for i in range(len(expected))]}
    except Exception as exc:
        llm = {"status": "unavailable", "model": model, "reason": type(exc).__name__}

    rule_accuracy = sum(prediction == label for prediction, label in zip(rules, expected)) / len(expected)
    data = {
        "dataset": "Mozilla Common Voice Spontaneous Speech French",
        "dataset_license": "CC0 per bundled corpus README",
        "speech_is_real": True,
        "selection": {"validated_votes_min": 1, "duration_ms": [4000, 60000], "count": len(samples)},
        "intent_evaluation_scope": "negative-only: conversational clips outside industrial inspection domain; not a domain-command benchmark",
        "intent_expected": expected,
        "intent_rules": {"accuracy": rule_accuracy, "predictions": rules},
        "intent_local_llm": llm,
        "wer_without_lexicon": raw_metrics,
        "wer_with_domain_lexicon": guided_metrics,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "items": [{"audio_file": path.name, "reference": reference}
                  for path, reference in samples],
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({"output": str(target), "samples": len(samples),
                      "wer_plain": raw_metrics['wer_global'],
                      "wer_lexicon": guided_metrics['wer_global'],
                      "rules_accuracy": rule_accuracy, "llm": llm['status']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
