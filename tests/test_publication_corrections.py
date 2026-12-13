"""Local review reuse requires identical science and a new model correction verdict."""
import hashlib
import json
from types import SimpleNamespace

import pytest
from researchclaw.experiment.publication_evidence import review_corrections


def setup_review(root):
    for stage in ('stage-04', 'stage-19', 'stage-20'):
        (root / stage).mkdir()
    registry = root / 'stage-04/source_registry.json'
    registry.write_text('{"sources":[]}')
    before = {'experiment': {'data_sha256': 'executed'}, 'selection': {}, 'sources': {},
              'files': {'project/config.py': {'sha256': 'source', 'content': 'x = None'}}}
    prior = {'passed': True, 'score_1_to_10': 8, 'unresolved_major_issues': [],
             'citation_claims': [],
             'manuscript_sha256': hashlib.sha256(b'Old wording.').hexdigest(),
             'source_registry_sha256': hashlib.sha256(registry.read_bytes()).hexdigest(),
             'evidence_checks': [{'claim': 'Old wording.', 'supported': False,
                                  'evidence_path': 'project/config.py', 'evidence_ids': []}]}
    correction = {'edits': [{'old': 'Old wording.', 'new': 'Corrected wording.'}],
                  'source_paths': ['project/config.py']}
    for key, data in [('prior_review', prior), ('prior_context', before)]:
        path = root / f'stage-19/{key}.json'
        path.write_text(json.dumps(data))
        correction[key] = {'path': str(path.relative_to(root)),
                           'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    (root / 'stage-19/review-correction.json').write_text(json.dumps(correction))
    (root / 'stage-19/paper_revised.md').write_text('Corrected wording.')
    (root / 'stage-20/review-context.json').write_text(json.dumps(before))
    (root / 'stage-20/manuscript-statistics.json').write_text('{"body_words":2}')


@pytest.mark.parametrize('supported', [True, False])
def test_exact_correction_requires_actual_new_verdict(tmp_path, monkeypatch, supported):
    import researchclaw.ports as ports

    setup_review(tmp_path)
    context = {'complete_evidence': {'large': 'original'}}
    monkeypatch.setattr(ports, 'runtime', lambda: SimpleNamespace(context=context))

    class Model:
        def chat(self, messages, **kwargs):
            assert 'complete_evidence' not in context
            assert 'Corrected wording.' in messages[0]['content']
            return SimpleNamespace(model='gpt-6-astra', content=json.dumps({
                'passed': supported, 'unresolved_major_issues': [] if supported else ['Unresolved'],
                'checks': [{'index': 0, 'claim': 'Corrected wording.', 'supported': supported,
                            'evidence_path': 'project/config.py', 'evidence_ids': []}],
            }))

    response = review_corrections(tmp_path, tmp_path / 'stage-20', Model(), 6)
    ledger = json.loads(response.content)
    assert ledger['passed'] is supported
    assert ledger['evidence_checks'][0]['supported'] is supported
    assert ledger['score_1_to_10'] == 8
    assert ledger['review_basis']['score_basis'].startswith('Unchanged scientific assessment')
    assert context['complete_evidence'] == {'large': 'original'}


@pytest.mark.parametrize('change', ['science', 'manuscript'])
def test_changed_science_or_unlisted_prose_cannot_reuse_full_review(tmp_path, change):
    setup_review(tmp_path)
    if change == 'science':
        path = tmp_path / 'stage-20/review-context.json'
        data = json.loads(path.read_text())
        data['experiment']['data_sha256'] = 'changed'
        path.write_text(json.dumps(data))
    else:
        (tmp_path / 'stage-19/paper_revised.md').write_text('Unlisted. Corrected wording.')
    with pytest.raises(ValueError, match='changed|Unreviewed'):
        review_corrections(tmp_path, tmp_path / 'stage-20', None, 6)
