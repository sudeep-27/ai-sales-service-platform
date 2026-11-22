Approved knowledge documents for the assistant and service guidance (ADR-038).

* One Markdown file per document, with the front matter described in
  app/knowledge/chunking.py. Only "status: approved" documents are searched.
* A heading can narrow who may read its section: "## Checks {audience=technician}".
  Audiences: customer (everyone signed in) < staff < technician (technicians and admins).
* Load or refresh them with: uv run python -m app.scripts.knowledge_ingest
  (the seed script does this too). Unchanged files are skipped; a document an admin
  withdrew stays withdrawn until its version changes.
* These files are SAMPLE wording written for the Voltline demo. A real business must
  replace them with its own approved policies before going live.
* Keep prices, discounts and dates out of these documents: those come from the catalogue,
  quotations and the schedule, so they cannot disagree.
