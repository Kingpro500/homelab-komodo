#!/usr/bin/env python3
"""Watchtower retired: this entry point must never recreate its container."""
import json
import sys
print(json.dumps({"ok": False, "status": "RETIRED", "app": "watchtower",
                 "execution_id": sys.argv[1] if len(sys.argv) > 1 else None,
                 "error": "Watchtower avviklet; versjonsfunn varsles gjennom n8n-digesten."}))
sys.exit(1)
