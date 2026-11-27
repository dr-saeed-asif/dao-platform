# corpus_v2/incoming

Put real governance PDFs here (multi-page), each with a human-written sidecar `<name>.proposal.json`:

```json
{"daoId": "...", "title": "...", "purpose": "...", "description": "...",
 "proposalType": "STANDARD|TREASURY|PARAMETER_CHANGE|MEMBERSHIP|OTHER",
 "options": ["...", "..."], "startsAt": "ISO-8601", "endsAt": "ISO-8601"}
```

The agent never writes these files. Then run `python ../pipeline.py validate`. See `../README.md`.
