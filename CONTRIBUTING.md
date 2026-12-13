# Contributing to 澄璨的Tela工作台 (Chengcan's Tela Studio)

Thank you for your interest in contributing!

## Development Guidelines
1. Keep runtime server dependencies inside `app/` **Python 3.10+ standard library only** so anyone can run from source without `pip install` (desktop packaging extras belong in `requirements-desktop.txt`).
2. Keep frontend assets in `app/web/` dependency-free (no external CDNs) so the studio works 100% offline.
3. Never commit model weights (`.safetensors`), engine binaries (`tela.exe`, CUDA DLLs), or personal `user_data/` configs.
4. Run smoke checks before opening a PR:
   ```powershell
   python -m py_compile app\engine_adapter.py app\downloader.py app\server.py app\desktop.py
   python app\desktop.py --smoke-test
   ```
