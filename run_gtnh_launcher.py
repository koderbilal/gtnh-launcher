"""PyInstaller entry point (the package's own __main__ uses relative imports)."""

from gtnh_launcher.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
