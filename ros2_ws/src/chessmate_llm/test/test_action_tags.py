from chessmate_llm.action_tags import extract_actions


def test_no_tag():
    assert extract_actions('Bien joué !') == ('Bien joué !', [])


def test_single_tag():
    text, actions = extract_actions('Bien joué ! 【[{"cmd":"nod"}]】')
    assert text == 'Bien joué !'
    assert actions == [{'cmd': 'nod'}]


def test_tag_mid_sentence_and_dict_form():
    text, actions = extract_actions('Bonjour 【{"cmd":"wave"}】 on joue ?')
    assert text == 'Bonjour on joue ?'
    assert actions == [{'cmd': 'wave'}]


def test_malformed_tag_is_removed():
    text, actions = extract_actions('Hmm… 【[{cmd:nod}]】')
    assert text == 'Hmm…'
    assert actions == []
