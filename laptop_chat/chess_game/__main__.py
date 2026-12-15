"""python -m chess_game : play against Stockfish with Chessmate's comments."""
from __future__ import annotations

import argparse
import sys
import tkinter as tk
from tkinter import messagebox

from chess_game.analysis import Analyzer
from chess_game.commentator import DEFAULT_CONFIG, MODES, Commentator, GameChat, load_config, make_llm
from chess_game.game import StockfishEngine, find_stockfish
from chess_game.gui import ChessApp


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="chess_game", description="Chess against Stockfish, commented by Chessmate (LLM)")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="chess_config.toml")
    p.add_argument("--commentator-model", help="Ollama model that comments the moves")
    p.add_argument("--conversation-model", help="Ollama model that answers questions")
    p.add_argument("--mode", choices=MODES, default=MODES[-1], help="how the commentator gets the game")
    p.add_argument("--no-llm", action="store_true", help="play without comments")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config, {("commentator", "model"): args.commentator_model,
                                    ("conversation", "model"): args.conversation_model})
    root = tk.Tk()
    root.withdraw()
    try:
        engine = StockfishEngine(find_stockfish())
    except Exception as error:
        messagebox.showerror("CHESSMATE – lancement impossible", str(error), parent=root)
        root.destroy()
        return 1
    commentator = chat = analysis_engine = None
    if not args.no_llm:
        review = None
        if args.mode == "stockfish":
            # A second Stockfish only for the analysis, so it never delays the opponent's moves.
            analysis_engine = StockfishEngine(find_stockfish())
            review = Analyzer(analysis_engine.engine, depth=int(cfg["analysis"]["depth"])).review
        commentator = Commentator(make_llm(cfg, "commentator"), cfg["commentator"]["system_prompt"],
                                  mode=args.mode, review=review)
        chat = GameChat(make_llm(cfg, "conversation"))
        print(f"[info] Commentateur : {cfg['commentator']['model']} (mode {args.mode}) · "
              f"conversation : {cfg['conversation']['model']}")
    try:
        ChessApp(root, engine, commentator, chat, level=cfg["game"]["level"])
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
