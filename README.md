# Tetris

Classic ASCII Tetris in a single Python file, using only the standard library (`curses`).

## Requirements

- Python 3
- A Unix-like terminal (Linux / macOS). On Windows, install the third-party `windows-curses` package first.

No other dependencies.

## Run

```sh
python3 tetris.py
```

Optional flag:

```sh
python3 tetris.py --ghost   # start with the ghost piece visible
```

## Controls

| Key | Action |
|---|---|
| ← / `A` | Move left |
| → / `D` | Move right |
| ↓ / `S` | Soft drop |
| Space | Hard drop |
| ↑ / `X` | Rotate clockwise |
| `Z` | Rotate counter-clockwise |
| `C` | Hold piece |
| `G` | Toggle ghost piece |
| `P` | Pause |
| `Q` | Quit |
| `R` | Restart (on the game-over screen) |

## Features

- 10×20 board, all seven tetrominoes, 7-bag randomizer
- Hold piece, next-piece preview, ghost piece
- Lock delay (0.5 s, up to 15 resets) and simple wall kicks
- Cascading line clears: blocks fall per column after a clear, and chain clears score extra
- Levels: speed increases every 10 lines
- High score persisted to `highscore.txt` next to the script

## Scoring

| Lines cleared | Points |
|---|---|
| 1 | 100 |
| 2 | 300 |
| 3 | 500 |
| 4 | 800 |

Line-clear points are multiplied by the current level and by the chain number (1, 2, …) for cascades. Soft drop scores 1 point per cell, hard drop 2 points per cell.

## Code layout

`tetris.py` is split into two parts:

- `TetrisGame` — pure game logic (board, pieces, movement, scoring), with no `curses` dependency, so it can be unit-tested directly.
- The `curses` UI (`draw`, `main`) — rendering and input handling only.
