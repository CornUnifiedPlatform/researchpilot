"""Bind reporting supplements and non-measurement facts to their real source files."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

from researchclaw.experiment.evidence import file_sha256


def value_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def review_corrections(root, stage_dir, llm, threshold):
    """Recheck exact edits after a full review, keeping unchanged science reviewed."""
    request = root / 'stage-19/review-correction.json'
    if not request.is_file():
        return None
    correction = json.loads(request.read_text())

    def prior_file(key):
        item = correction[key]
        path = root / item['path']
        path.resolve().relative_to(root.resolve())
        if file_sha256(path) != item['sha256']:
            raise ValueError('Prior review input changed')
        return json.loads(path.read_text())

    previous = prior_file('prior_review')
    before_context = prior_file('prior_context')
    current_context = json.loads((stage_dir / 'review-context.json').read_text())
    if (previous.get('passed') is not True or previous.get('unresolved_major_issues')
            or previous.get('score_1_to_10', 0) < threshold
            or any(c.get('support') != 'supported' for c in previous['citation_claims'])):
        raise ValueError('Correction review requires a substantive passed full review')
    if previous['source_registry_sha256'] != file_sha256(root / 'stage-04/source_registry.json'):
        raise ValueError('Sources changed after the full review')
    for key in ('experiment', 'selection', 'sources'):
        if before_context[key] != current_context[key]:
            raise ValueError('Scientific evidence changed after the full review')
    def stable_files(context):
        return {k: v for k, v in context['files'].items()
                if k != 'stage-20/manuscript-statistics.json'}
    if stable_files(before_context) != stable_files(current_context):
        raise ValueError('Reviewed source artifacts changed')
    manuscript = (root / 'stage-19/paper_revised.md').read_text()
    restored = manuscript
    for edit in reversed(correction['edits']):
        if restored.count(edit['new']) != 1:
            raise ValueError('Correction must identify one exact text replacement')
        restored = restored.replace(edit['new'], edit['old'], 1)
    if hashlib.sha256(restored.encode()).hexdigest() != previous['manuscript_sha256']:
        raise ValueError('Unreviewed manuscript changes exceed the listed corrections')
    checks = previous['evidence_checks']
    selected = [i for i, check in enumerate(checks)
                if check.get('supported') is not True
                or 'manuscript-statistics' in check.get('evidence_path', '')]
    source_paths = correction['source_paths']
    source_text = {p: current_context['files'][p] for p in source_paths}
    payload = {
        'edits': correction['edits'],
        'checks_to_replace': [{'index': i, **checks[i]} for i in selected],
        'source_files': source_text,
        'current_statistics': json.loads((stage_dir / 'manuscript-statistics.json').read_text()),
        'prior_scientific_score': previous['score_1_to_10'],
    }
    from researchclaw.ports import runtime
    context = runtime().context
    full_evidence = context.pop('complete_evidence', None)
    try:
        response = llm.chat([{'role': 'user', 'content':
            'The full scientific review passed with no major issues. Hash checks establish '
            'identical study data, sources and every manuscript byte except '
            'the listed exact edits. '
            'Review these corrections and current counting metadata only against the supplied '
            'source text. Do not repeat the full review or invent new editorial requirements. '
            'Return JSON {passed:bool,unresolved_major_issues:[string],editorial_notes:[string],'
            'checks:[{index:int,claim:string,evidence_path:string,evidence_ids:[], '
            'supported:bool,detail:string}]}. '
            'Return exactly one corrected check for every supplied index. Preserve unsupported '
            'status when a correction is not substantiated. Word counts are descriptive.\n'
            + json.dumps(payload, ensure_ascii=False)}],
            system='Verify local corrections against unchanged, executed scientific sources.',
            json_mode=True, max_tokens=4000)
    finally:
        if full_evidence is not None:
            context['complete_evidence'] = full_evidence
    delta = json.loads(response.content)
    (stage_dir / 'correction_review_response.json').write_text(
        json.dumps(delta, ensure_ascii=False, indent=2) + '\n')
    replacements = delta.get('checks', [])
    if (len(replacements) != len(selected)
            or {c.get('index') for c in replacements} != set(selected)):
        raise ValueError('Correction reviewer did not address the exact pending checks')
    for check in checks:
        check['evidence_ids'] = check.pop('original_evidence_ids', check.get('evidence_ids', []))
    for item in replacements:
        item = dict(item)
        index = item.pop('index')
        checks[index] = item
    previous['passed'] = delta.get('passed') is True
    previous['unresolved_major_issues'] = delta.get('unresolved_major_issues', [])
    previous['prior_editorial_notes'] = previous.get('editorial_notes', [])
    previous['editorial_notes'] = delta.get('editorial_notes', [])
    previous['review_basis'] = {
        'type': 'full_review_with_verified_local_corrections',
        'prior_manuscript_sha256': previous['manuscript_sha256'],
        'prior_review': correction['prior_review'], 'prior_context': correction['prior_context'],
        'corrections': correction['edits'], 'rechecked_indices': selected,
        'correction_review_model': response.model,
        'score_basis': 'Unchanged scientific assessment from the prior full review',
    }
    previous['review_history'] = [correction['prior_review'], correction['prior_context']]
    return SimpleNamespace(content=json.dumps(previous, ensure_ascii=False), model=response.model)


def bind_review_facts(root, checks, valid_measurements, selection, result_artifact):
    """A boolean/configuration/source citation is evidence, not a numeric measurement."""
    records = {}
    parsed = {}
    hashes = {}
    project = selection['selected_project']

    def bind(name, pointer=''):
        if name == 'data/evidence.json':
            # This is the supplied review context, not the later package manifest.
            source = root / 'stage-20/review-context.json'
            packaged = 'data/review-context.json'
        elif name in {'data/manuscript-statistics.json', 'current_statistics'}:
            source = root / 'stage-20/manuscript-statistics.json'
            packaged = 'data/manuscript-statistics.json'
        elif name.startswith('code/'):
            source = root / project / name[5:]
            packaged = name
        elif name == 'data/results.json' and (
            pointer == '/fit_attempt_diagnostics' or pointer.startswith('/fit_attempt_diagnostics/')
        ):
            # Diagnostic counts are derived from the unchanged fit records and
            # exist in the decoded model view, not at a raw-results JSON pointer.
            source = root / 'stage-20/review-context.json'
            packaged = 'data/review-context.json'
            pointer = '/experiment/structured_results' + pointer
        elif name == 'data/results.json':
            source = root / result_artifact['path']
            packaged = name
        elif name.startswith('data/publication-'):
            source = root / 'stage-14' / Path(name).name
            packaged = name
        elif name.startswith('artifacts/'):
            source = root / project / name
            packaged = 'code/' + name
        else:
            source = root / name
            if name.startswith(project + '/'):
                packaged = 'code/' + name[len(project) + 1:]
            elif name.startswith('stage-14/publication-'):
                packaged = 'data/' + Path(name).name
            else:
                packaged = ''
        if source.is_symlink() or any(p.is_symlink() for p in source.parents):
            raise ValueError('Evidence source cannot be a symbolic link')
        source.resolve().relative_to(root.resolve())
        if source not in hashes:
            hashes[source] = file_sha256(source)
        digest = hashes[source]
        packaged = packaged or f'data/review-sources/{digest[:16]}-{source.name}'
        record = {'id': 'r:' + packaged + ('#' + pointer if pointer else ''),
                  'type': 'artifact_fact', 'original_path': str(source.relative_to(root)),
                  'source': {'path': packaged, 'sha256': digest}}
        if pointer:
            if not pointer.startswith('/'):
                raise ValueError('Evidence pointer must be an original JSON pointer')
            if source not in parsed:
                parsed[source] = json.loads(source.read_text())
            value = parsed[source]
            for part in pointer[1:].split('/'):
                part = part.replace('~1', '/').replace('~0', '~')
                value = value[int(part)] if isinstance(value, list) else value[part]
            record['source']['pointer'] = pointer
            record['value_sha256'] = value_digest(value)
        records[record['id']] = record
        return record['id']

    for check in checks:
        original = check.get('evidence_ids', [])
        resolved = []
        for identifier in original:
            if identifier in valid_measurements:
                resolved.append(identifier)
            elif isinstance(identifier, str) and identifier.startswith('r:'):
                # Artifact identities use the same exact file/pointer resolver
                # as evidence_path; the prefix alone is never evidence.
                name, _, pointer = identifier[2:].partition('#')
                resolved.append(bind(name, pointer))
            elif isinstance(identifier, str) and identifier.startswith('m/'):
                # The model sometimes labels counts/booleans as measurements.
                # Resolve the exact original pointer, without inventing values.
                path = ('data/publication-reporting.json'
                        if identifier.startswith('m/analyses/publication_reporting/')
                        else 'data/results.json')
                resolved.append(bind(path, identifier[1:]))
            else:
                raise ValueError(f'Unknown evidence identity: {identifier}')
        if not resolved:
            paths = re.findall(
                r'(?:data/(?:results\.json|evidence\.json|manuscript-statistics\.json|'
                r'publication-[^\s;,#]+)|current_statistics|stage-\d+/[^\s;,#]+|(?:code|artifacts)/[^\s;,#]+)'
                r'(?:#[^\s;,]+)?', check.get('evidence_path', ''))
            for path in paths:
                path = path.split('::')[0].rstrip(').')
                name, _, pointer = path.partition('#')
                try:
                    resolved.append(bind(name, pointer if pointer.startswith('/') else ''))
                except (OSError, ValueError, KeyError, IndexError, TypeError):
                    continue
        check['original_evidence_ids'] = original
        check['evidence_ids'] = list(dict.fromkeys(resolved))
    return list(records.values())


def manuscript_statistics(root, destination):
    """Report actual word/recency counts; these are editorial metadata, not study results."""
    manuscript = (root / 'stage-19/paper_revised.md').read_text()
    registry = json.loads((root / 'stage-04/source_registry.json').read_text())
    prose = re.sub(r'```.*?```|~~~.*?~~~|\$\$.*?\$\$|\\\[.*?\\\]', '',
                   manuscript, flags=re.S)
    prose = re.sub(r'\\begin\{(equation\*?|align\*?|algorithm\*?)\}.*?\\end\{\1\}',
                   '', prose, flags=re.S)
    sections = {}
    name = 'Title'
    for line in prose.splitlines():
        if line.startswith('# '):
            name = line[2:].strip()
            sections.setdefault(name, 0)
        elif not (line.lstrip().startswith(('##', '|', '![')) or re.match(
            r'^\s*(?:\*\*)?(?:Table|Figure|Algorithm)\s+S?\d+[a-z]?\s*[.:]', line
        )):
            sections[name] = sections.get(name, 0) + len(line.split())
    body_names = ('Introduction', 'Related Work', 'Method', 'Experiments', 'Results',
                  'Discussion', 'Limitations', 'Conclusion')
    body = re.split(r'^#{1,2}\s+References\s*$', manuscript, flags=re.M)[0]
    groups = re.findall(r'\[([^\]]+)\]', body)
    cited = [s for s in registry['sources'] if any(
        re.search(r'(?<![\w-])' + re.escape(s['cite_key']) + r'(?![\w-])', group)
        for group in groups)]
    from datetime import UTC, datetime
    year = datetime.now(UTC).year
    recent = [s['cite_key'] for s in cited if year - 2 <= int(s.get('year') or 0) <= year]
    output = {
        'policy': 'Whitespace-delimited prose tokens in Introduction through Conclusion. '
                  'Exclude headings, tables, captions, image alternative text, displayed '
                  'equations, algorithm pseudocode, code blocks, title, abstract, availability, '
                  'supplement and references. Inline mathematics remains in prose.',
        'body_words': sum(sections.get(n, 0) for n in body_names),
        'section_words': {n: sections.get(n, 0) for n in body_names},
        'recent_window_inclusive': [year - 2, year], 'cited_source_count': len(cited),
        'recent_source_count': len(recent), 'recent_cite_keys': recent,
        'recency_note': 'Descriptive only; relevant older literature is retained.',
        'manuscript_sha256': file_sha256(root / 'stage-19/paper_revised.md'),
    }
    destination.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    return output
