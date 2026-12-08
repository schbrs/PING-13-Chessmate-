from chessmate_chat import app
from chessmate_chat.config import (DEFAULT_CONFIG, input_device_value, load_config, parse_args,
                                   think_value)
from chessmate_chat.llm import Conversation


class Recorder(app.Terminal):
    def __init__(self):
        super().__init__()
        self.out = []

    def _print(self, text, style="", end="\n"):
        self.out.append(text)


def test_shipped_config_loads_and_cli_overrides():
    cfg = load_config(DEFAULT_CONFIG, parse_args(["--source", "text", "--model", "mistral"]))
    assert cfg["audio"]["source"] == "text" and cfg["llm"]["model"] == "mistral"
    assert cfg["asr"]["model"] == "large-v3-turbo"
    assert "Chessmate" in cfg["llm"]["system_prompt"]


def test_cpu_whisper_switches_to_int8():
    cfg = load_config(DEFAULT_CONFIG, parse_args(["--asr-device", "cpu"]))
    assert cfg["asr"]["compute_type"] == "int8"


def test_small_converters():
    assert think_value("auto") is None and think_value("false") is False and think_value(True)
    assert input_device_value("") is None and input_device_value("3") == 3
    assert input_device_value("USB Mic") == "USB Mic"


def test_answer_prints_streamed_reply_and_remembers(ollama):
    ollama.answer("Avec ", "plaisir !")
    cfg = load_config(DEFAULT_CONFIG, parse_args(["--source", "text"]))
    cfg["llm"]["host"] = ollama.url
    llm, conv, ui = app.build_llm(cfg), Conversation("SYS"), Recorder()
    assert app.answer("On joue ?", llm, conv, ui, cfg) == "Avec plaisir !"
    assert "Vous : On joue ?" in ui.out and "Avec " in ui.out and "plaisir !" in ui.out
    assert conv.messages("et ?")[1:3] == [{"role": "user", "content": "On joue ?"},
                                          {"role": "assistant", "content": "Avec plaisir !"}]
    assert ollama.requests[-1]["options"]["num_ctx"] == 4096


def test_answer_on_llm_failure_prints_error_reply_and_keeps_going(ollama):
    ollama.reply = [{"error": "out of memory"}]
    cfg = load_config(DEFAULT_CONFIG, parse_args([]))
    cfg["llm"]["host"] = ollama.url
    ui = Recorder()
    assert app.answer("Salut", app.build_llm(cfg), Conversation("SYS"), ui, cfg) is None
    assert cfg["llm"]["error_reply"] in ui.out
    assert any("out of memory" in line for line in ui.out)
