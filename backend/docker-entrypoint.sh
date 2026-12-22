#!/bin/sh
# Entrypoint of the optional Docker image: the work is in start.sh (migrate, optional demo data, serve).
exec sh "$(dirname "$0")/start.sh"
