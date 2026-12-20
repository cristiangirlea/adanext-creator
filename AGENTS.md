# AdaNext Creator

Python 3.11+ and standard library. The media worker uses FFmpeg. Keep the offline
calculations in analysis.py, schema validation in schema.py, local rendering in
media.py and optional YouTube calls in youtube.py. creator.py handles CLI and stdio.

Use one claimed issue per branch and merge through a tested, reviewed PR.
Keep tools read-only by default and media under an explicit workspace.
Never expose publication through MCP. Never check in credentials, viewer data or footage.
Use synthetic examples. Run `python -B -m unittest -v` with FFmpeg available.
Use GitHub-hosted CI for this public repository. Run the private scrub check locally
before pushing. Keep user-facing changes in a separate CHANGELOG.md PR under Unreleased
after the code merges. Do not tag or publish releases without the owner's request.
