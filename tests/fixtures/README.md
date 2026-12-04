# Synthetic fixtures

All names, identifiers, credits, competitions and events in these files are invented
test inputs. They are **not** downloaded Spotify/Wikipedia data and establish no
facts about Vietnamese artists. API-shaped JSON tests parsing only. The distinct
`fixture:` namespace, `is_fixture=True`, separate run directory and import guard
prevent these examples from passing a live smoke gate.

`performer_confirmations` is an empty external review sidecar, **not a Spotify
response field**. Artist list order does not imply a performer or featured role.
Wikipedia examples provide explicit structured roles for parser tests. Duplicate
composer/lyricist assertions intentionally test deduplication.
