"""Phone <-> Mac file bridge over the home Wi-Fi network.

    qr        QR code encoder
    settings  what is remembered between runs (pairing token, save folder)
    macos     everything that touches macOS (dialogs, clipboard, notifications)
    state     files on offer, transfers in progress, where received files go
    server    the HTTP server both devices talk to
    cli       command line entry point
"""
