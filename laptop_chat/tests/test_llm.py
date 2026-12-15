import pytest

from chessmate_chat.llm import Conversation, LlmError, OllamaChat, TurnAssembler


def client(ollama, **kw):
    return OllamaChat(host=ollama.url, model="mistral-small3.2:24b", timeout=5, **kw)


def test_stream_returns_pieces_in_order(ollama):
    ollama.answer("Bon", "jour", " !")
    llm = client(ollama, options={"temperature": 0.3}, think=False)
    assert "".join(llm.stream([{"role": "user", "content": "Salut"}])) == "Bonjour !"
    sent = ollama.requests[-1]
    assert sent["stream"] is True and sent["think"] is False and sent["options"]["temperature"] == 0.3
    assert llm.last_stats["eval_count"] == 3


def test_think_not_sent_when_auto(ollama):
    ollama.answer("ok")
    list(client(ollama, think=None).stream([]))
    assert "think" not in ollama.requests[-1]


def test_ollama_error_line_raises(ollama):
    ollama.reply = [{"error": "model requires more system memory"}]
    with pytest.raises(LlmError, match="more system memory"):
        list(client(ollama).stream([]))


def test_garbage_reply_raises_llm_error_not_crash(ollama):
    ollama.reply = [b"<html>proxy error</html>"]
    with pytest.raises(LlmError, match="invalid data"):
        list(client(ollama).stream([]))


def test_stream_cut_before_done_raises(ollama):
    ollama.reply = [{"message": {"content": "Bon"}, "done": False}]
    with pytest.raises(LlmError, match="closed the stream"):
        list(client(ollama).stream([]))


def test_unreachable_server():
    with pytest.raises(LlmError, match="unreachable"):
        OllamaChat(host="http://127.0.0.1:9", timeout=2).check_model()


def test_check_model_explains_missing_model(ollama):
    ollama.models = ["mistral:latest"]
    with pytest.raises(LlmError, match="ollama pull mistral-small3.2:24b"):
        client(ollama).check_model()
    OllamaChat(host=ollama.url, model="mistral").check_model()   # ":latest" is implied


def test_conversation_memory_and_timeout():
    conv = Conversation("SYS", max_turns=2, timeout_s=10)
    conv.add("q1", "r1", now=0)
    conv.add("q2", "r2", now=1)
    conv.add("q3", "r3", now=2)                  # only the last 2 exchanges are kept
    msgs = conv.messages("q4", now=3)
    assert [m["content"] for m in msgs] == ["SYS", "q2", "r2", "q3", "r3", "q4"]
    assert [m["content"] for m in conv.messages("q5", now=100)] == ["SYS", "q5"]   # forgotten


def test_turn_assembler_joins_cut_sentences():
    asm = TurnAssembler(wait_s=2)
    assert asm.add("je voudrais savoir", final=False, now=0) is None
    assert asm.add("comment roquer", final=True, now=1) == "je voudrais savoir comment roquer"
    assert asm.add("bonjour", final=True, now=2) == "bonjour"


def test_turn_assembler_flushes_lonely_piece():
    asm = TurnAssembler(wait_s=2)
    asm.add("une longue phrase coupée", final=False, now=0)
    assert asm.flush_if_stale(now=1) is None
    assert asm.flush_if_stale(now=3) == "une longue phrase coupée"
    assert asm.add("", final=True, now=4) is None   # empty transcription: nothing to send
