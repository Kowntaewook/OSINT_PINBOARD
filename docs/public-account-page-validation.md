# Instagram and Facebook public-page check

2026-12-03. The installed `maigret==0.6.7` site rules could not confirm known public Instagram and Facebook accounts in this environment: Instagram's probe reported an unavailable 404, and Facebook's probe encountered response decompression failure. That makes a Maigret `AVAILABLE` result unsafe as proof that an Instagram or Facebook username is absent.

The username check now requests the platform's public profile URL directly with a bounded HTML response, without requiring the optional Maigret package. It records `found` only when both the canonical URL and `og:url` name the exact requested profile and `og:title` is present. Generic pages, redirects, non-200 responses, and missing metadata remain `unknown`; 401, 403, and 429 are `blocked`. GitHub, GitLab, and Reddit still use optional Maigret site rules. The check does not request private content, log in, or use the X API.

| Site | Public test handle | HTTP | Stored result |
| --- | --- | ---: | --- |
| Instagram | `instagram` | 200 | `found`, exact metadata |
| Instagram | `zzpinboard2026unlikelyxx` | 200 | `unknown`, generic page |
| Facebook | `facebook` | 200 | `found`, exact metadata |
| Facebook | `zzpinboard2026unlikelyxx` | 200 | `unknown`, generic page |

These were live page observations on 2026-12-03, not permanent platform guarantees. Page markup, rate limits, location, or login walls may change the result. `found` confirms a public page for a username, not who owns the account. `unknown` cannot establish absence, especially for private, blocked, or unindexed accounts. Unit tests cover exact metadata, generic 200 pages, off-site metadata, access restrictions, and redirects.
