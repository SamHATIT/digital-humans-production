#!/bin/bash
cd /root/workspace/wt-correctifs-vauclerc/backend
TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test exec env -u GITHUB_TOKEN -u ANTHROPIC_API_KEY /root/workspace/digital-humans-production/backend/venv/bin/python3 -m pytest -p no:cacheprovider "$@"
