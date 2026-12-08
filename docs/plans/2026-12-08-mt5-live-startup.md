# Restore Live MT5 Startup Implementation Plan

**Goal:** Launch the real MetaTrader 5 terminal before the web app and ensure candle requests only use a running terminal.
**Architecture:** The launcher uses a Python version supported by the MetaTrader5 wheel, loads runtime dependencies from `.deps314`, starts the configured terminal, and opens the browser after Uvicorn is ready. The data loader refuses to initialize or reattach when the terminal process is closed.
**Resilience & Lifecycle Strategy:** Startup validates dependencies and the terminal executable; duplicate terminal launches are avoided; candle fetches fail clearly when MT5 is closed; no simulated market data is used.
---

### Task 1: Runtime and launcher
**Files:**
- Modify: `start_live.py`
- Modify: `start_live.bat`
- Modify: `config/settings.py`
- Test: `tests/test_start_live.py`

- [ ] Write a failing test that the launcher starts the configured MT5 terminal when it is closed.
- [ ] Run the focused test and confirm it fails.
- [ ] Select Python 3.14 and `.deps314`, restore mandatory MT5 imports, launch MT5 before Uvicorn, and open the browser after Uvicorn is ready.
- [ ] Run the focused launcher test and verify it passes.

### Task 2: Terminal connection lifecycle
**Files:**
- Modify: `data/mt5_loader.py`
- Test: `tests/test_mt5_loader.py`

- [ ] Write failing tests for refusing initial connection and reconnect when the terminal process is closed.
- [ ] Run the focused tests and confirm they fail.
- [ ] Guard connect and reattach using the terminal process state; return a connection error when closed.
- [ ] Run the MT5 loader tests and verify they pass.

### Final verification
- Install Python 3.14 and the requirements into `.deps314`.
- Launch `start_live.bat`; confirm MT5 opens before the browser and the FastAPI root responds.
- Confirm candle requests fail while MT5 is closed and resume after it is opened.
