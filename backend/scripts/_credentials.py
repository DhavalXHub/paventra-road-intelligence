"""Credentials for the manual helper scripts in this folder.

They are read from the environment and never hard-coded:

    PAVENTRA_COORDINATOR_EMAIL
    PAVENTRA_COORDINATOR_PASSWORD
"""
import json
import os
import sys


def coordinator_login_body() -> bytes:
    """JSON body for POST /api/v1/auth/login, built from the environment."""
    try:
        email = os.environ["PAVENTRA_COORDINATOR_EMAIL"]
        password = os.environ["PAVENTRA_COORDINATOR_PASSWORD"]
    except KeyError as exc:
        sys.exit(f"Set {exc.args[0]} (and the matching coordinator e-mail/password variables) before running this script.")
    return json.dumps({"email": email, "password": password}).encode()
