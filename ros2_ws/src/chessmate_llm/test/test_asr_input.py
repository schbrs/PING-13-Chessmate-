from chessmate_llm.asr_input import SentenceAssembler, parse_asr_message


def test_parse_voice_json():
    msg = '{"text": " Bonjour Chessmate ", "confidence": 0.9, "final": true}'
    assert parse_asr_message(msg) == ('Bonjour Chessmate', True)


def test_parse_non_final_chunk():
    assert parse_asr_message('{"text": "je voudrais", "final": false}') == ('je voudrais', False)


def test_parse_json_without_final_key_is_final():
    assert parse_asr_message('{"text": "Salut", "confidence": 0.8}') == ('Salut', True)


def test_parse_partial_key():
    assert parse_asr_message('{"text": "je", "partial": true}') == ('je', False)


def test_parse_plain_text():
    assert parse_asr_message("  On fait une partie ? ") == ('On fait une partie ?', True)


def test_parse_broken_json_is_kept_as_text():
    assert parse_asr_message('{pas du json') == ('{pas du json', True)


def test_final_sentence_passes_through():
    a = SentenceAssembler()
    assert a.push('Bonjour', True, now=0.0) == 'Bonjour'


def test_chunks_are_merged_until_final():
    a = SentenceAssembler()
    assert a.push('je voudrais savoir', False, now=0.0) is None
    assert a.push('comment roque le roi', True, now=1.0) == 'je voudrais savoir comment roque le roi'
    assert a.flush_if_stale(now=100.0) is None


def test_stale_chunk_is_flushed():
    a = SentenceAssembler(timeout_s=4.0)
    a.push('je voudrais savoir', False, now=0.0)
    assert a.flush_if_stale(now=3.0) is None
    assert a.flush_if_stale(now=4.5) == 'je voudrais savoir'
    assert a.flush_if_stale(now=10.0) is None


def test_empty_final_releases_pending_chunk():
    a = SentenceAssembler()
    a.push('je voudrais', False, now=0.0)
    assert a.push('', True, now=1.0) == 'je voudrais'
