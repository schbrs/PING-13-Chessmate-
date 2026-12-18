"""python -m chess_game : play against Chessmate (moves by Stockfish, words by the LLM)."""
from __future__ import annotations

import argparse
import sys
import tkinter as tk
from tkinter import messagebox

from chess_game.analysis import Analyzer
from chessmate_chat.config import DEFAULT_CONFIG as CHAT_CONFIG, load_config as load_chat_config
from chess_game.commentator import DEFAULT_CONFIG, MODES, load_config, make_llm, persona
from chess_game.game import StockfishEngine, find_stockfish
from chess_game.gui import ChessApp
from chess_game.partner import Partner, TalkPolicy


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="chess_game", description="Chess against Chessmate (Stockfish + LLM)")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="chess_config.toml")
    p.add_argument("--model", help="Ollama model of Chessmate (default: [partner] model)")
    p.add_argument("--mode", choices=MODES, default=MODES[-1],
                   help="stockfish: Chessmate also gets the analysis of your moves; alone: only the position")
    p.add_argument("--no-llm", action="store_true", help="play without Chessmate talking")
    p.add_argument("--voice", choices=("robot", "local", "off"),
                   help="push-to-talk microphone (default: [voice] source)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config, {("partner", "model"): args.model, ("voice", "source"): args.voice})
    root = tk.Tk()
    root.withdraw()
    try:
        engine = StockfishEngine(find_stockfish())
    except Exception as error:
        messagebox.showerror("CHESSMATE – lancement impossible", str(error), parent=root)
        root.destroy()
        return 1
    partner = analysis_engine = None
    if not args.no_llm:
        review = None
        if args.mode == "stockfish":
            # A second Stockfish only for the analysis, so it never delays the opponent's moves.
            analysis_engine = StockfishEngine(find_stockfish())
            review = Analyzer(analysis_engine.engine, depth=int(cfg["analysis"]["depth"])).review
        partner = Partner(make_llm(cfg, "partner"), persona(), cfg["partner"]["rules"], mode=args.mode, review=review)
        print(f"[info] Chessmate : {cfg['partner']['model']} (mode {args.mode})")
    try:
        g = cfg["game"]
        voice = None
        if partner and cfg["voice"]["source"] != "off":
            voice = dict(cfg["voice"], asr=load_chat_config(CHAT_CONFIG)["asr"])
        ChessApp(root, engine, partner, TalkPolicy.from_config(cfg["talk"]), level=g["level"], clock=g["clock"],
                 move_delay_s=float(g["move_delay_s"]), voice=voice)
    except Exception:
        engine.close()
        root.destroy()
        raise
    root.deiconify()
    try:
        root.mainloop()
    finally:
        if analysis_engine:
            analysis_engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
