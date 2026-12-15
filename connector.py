#!/usr/bin/env python3
"""Phone <-> Mac file bridge over the home Wi-Fi network.

    python3 connector.py                 # opens the Mac window in the browser
    python3 connector.py --dir ~/Desktop/inbox --port 9000
"""
from macbridge.cli import main

if __name__ == "__main__":
    main()
