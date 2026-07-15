# Public Release Hygiene

The assembled repo was scanned before publication for common secret patterns including passwords, API keys, tokens, private keys, OAuth material, cookies, SSIDs, WPA/PSK strings, and webhooks.

Expected machine-specific identifiers are present:

- USB/CAN serial paths.
- Local network trusted-client ranges in `moonraker.conf`.
- Camera device by-id path.
- Beacon serial identifiers.

Those are part of the machine configuration and may need editing before reuse on another printer. No Wi-Fi password, GitHub token, SSH private key, or API credential is intentionally included.

