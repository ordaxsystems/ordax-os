# Files domain services

**Owner:** OrdaX OS host file/workspace services. The removable file-manager product belongs only to ordax-apps.

This module owns shared, platform-neutral policy for file-oriented context that is not filesystem I/O itself. The first service is the bounded local **Recentes** index.

Boundaries:

- filesystem reads and mutations remain behind `ordax.file-space/*` adapters;
- persistence mechanics remain behind `ordax.recent-files-store/1` adapters;
- the recent index stores only authorized logical paths, display names derived from those paths, and local access timestamps;
- absolute host paths, credentials and grants are never stored here; recent history stores no file contents (search stores only bounded, sanitized text excerpts in its local index);
- recent history is local context and is not account sync data;
- clearing or removing history never deletes a user file;
- policy belongs here once; platform adapters do not fork retention or ordering semantics.

Local search (`file-search.mjs`, `ordax.file-search/1`) indexes the same
device-local file space by name and bounded text content: accent/case-insensitive, multi-token, ranked, with snippets. It needs no account or
cloud, persists only through the local `ordax.file-search-store/1` adapter,
re-reads only new/changed text files (size+modifiedAt), and is fail-soft
(partial/session index instead of errors). Hidden entries, caches/build
trees and secret-looking names are never indexed; credential-looking lines
and private-key material never enter indexed content or snippets. The port
is handed to the verified Files component as `fileSearch` (optional for
older builds); clearing the index never deletes a user file.
