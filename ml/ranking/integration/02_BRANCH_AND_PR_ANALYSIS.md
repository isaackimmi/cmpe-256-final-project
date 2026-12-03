# Branch and pull request analysis

## Integration base

Use the existing local `model_integration` branch at `e137ff7621da3f8008305b20b7b497a4dd1cc907`. On December 2, 2026 Pacific time, `git ls-remote origin` reported that exact commit for `refs/heads/main`. The local `HEAD`, `main`, and `origin/main` matched it. The worktree was clean at the start of the audit, and `model_integration` was local. The published branch heads and the five `refs/pull/*/head` refs matched the local objects, so the audit inspected them directly with Git without needing a fetch or checkout. [Integration base commit](https://github.com/isaackimmi/cmpe-256-final-project/commit/e137ff7621da3f8008305b20b7b497a4dd1cc907)

GitHub reports all five requested PRs as merged. Each head is an ancestor of the remote integration base and has zero commits unique to it relative to that base. `e137ff7` includes the destination integration, shared recommendation service, Gemini feedback, itinerary UI, cleaned-POI autocomplete, its installer, and the latest ranking adapter. The tree at the #16 branch head is identical to the tree at the merge commit. Use the merged base to preserve that ancestry. [PR #16](https://github.com/isaackimmi/cmpe-256-final-project/pull/16) · [PR #21](https://github.com/isaackimmi/cmpe-256-final-project/pull/21) · [PR #22](https://github.com/isaackimmi/cmpe-256-final-project/pull/22) · [PR #23](https://github.com/isaackimmi/cmpe-256-final-project/pull/23) · [PR #24](https://github.com/isaackimmi/cmpe-256-final-project/pull/24)

## Requested PRs

The base branch on all five PRs is `main`. The table pairs the live PR head with its first-parent merge on `main`. Commit history below describes the changes that accumulated in the stack. GitHub's PR discussions contained no entries for #12–#16 at the audit snapshot.

| PR and state | Head branch and commit | Merge commit | Scope introduced at the merge |
| --- | --- | --- | --- |
| [#12](https://github.com/isaackimmi/cmpe-256-final-project/pull/12) — merged | `docs/agent-backend-flow` · `7ef31ac50c3e6b6c62d251094716d46285a6e810` | `787a175612d2fe46bfe248fb2eca45b15a340347` | Documents explicit generation, pending and accepted preferences, session reset, full-pool eligibility, and future model boundaries. |
| [#13](https://github.com/isaackimmi/cmpe-256-final-project/pull/13) — merged | `refactor/recommendation-service` · `22b0106007c01af7567d6df8079f7ed44e88a0ed` | `695363b4145cc4f31b2e708536a98779e09db745` | Extracts the shared candidate, ordering, viewport, and formatting service. Preserves the sample output. |
| [#14](https://github.com/isaackimmi/cmpe-256-final-project/pull/14) — merged | `feat/agent-feedback-api` · `50c0c89de9bdec64cf2b9f5d8495bedf8f6a2694` | `841fb37972bbac9b162c8f87aa7d6a106c985ef3` | Adds explicit feedback generation, Gemini category interpretation, signed accepted context, provider error handling, and contextual browsing. |
| [#15](https://github.com/isaackimmi/cmpe-256-final-project/pull/15) — merged | `feat/agent-dialog` · `c5ffc557e10971f296df96383c6ffc62c27d8962` | `0ed0ba4921ce76abb222de8f8087906238cfe643` | Adds itinerary dialog, local voting, explicit Generate/Update and Retry, session and viewport request ownership, result and marker updates, and browser QA evidence. |
| [#16](https://github.com/isaackimmi/cmpe-256-final-project/pull/16) — merged | `feat/sqlite-destination-catalog` · `dacd0013d5c869963f25d36d22135fecd2d78820` | `e137ff7621da3f8008305b20b7b497a4dd1cc907` | Bundles the destination catalog, uses canonical IDs for search and both shared-service callers, adds alias/metro display and tests, and maps Kyoto and London fixtures to real region IDs. |

## Commit history and dependencies

Git's merge-base checks show the full head of each branch in the next branch's history through `#12 → #13 → #14 → #15 → #16`. Their adjacent left/right commit counts are `0/9`, `0/12`, `0/14`, and `0/18`. GitHub lists `6c072943c984bc50a471b7c5c1f71927b170380c` as the base SHA for #12–#15. PR #16 uses `70d30b6ba01c0f9272694181b2f23784d2d091f3`, whose history includes the #15 merge plus #21–#24.

| PR | Relevant commits in the branch history |
| --- | --- |
| #12 | `82aa43b` outlines the API and agent flow. `700b353`, `6158266`, and `43ab6af` evolve the policy around explicit generation, expired tokens, and the implemented signed session. `7ef31ac` finishes the document. |
| #13 | `d99d07c` extracts sample selection and formatting. `50cc263` separates the full pool, accepted ordering, and viewport filtering. `22b0106` incorporates the final #12 head. |
| #14 | `5e387e4` adds provider interpretation. `ec4fefd` implements signed accepted contexts and browsing reuse. `a0b8005` adds secret provisioning. `50c0c89` incorporates the final #13 head. |
| #15 | `f19b2c7` adds early feedback UI. `c673abe` moves votes to draft state and establishes explicit generation and persistent sessions. `302ab9e` adds the current marker and loading presentation. `fb4911f` incorporates #14 and `c5ffc55` records QA. |
| #16 | `707f199` adds SQLite runtime lookup. `6154aa5` narrows release scope to the runtime and provenance. `8ed5e63` wires canonical destination IDs through shared feedback and browsing. `dacd001` reconciles documentation and QA with cleaned-POI search. |

The final #12 specification and the implemented #14–#16 behavior govern this integration. Earlier #15 descriptions document vote-triggered calls and viewport resets, both superseded by explicit generation and persistent preferences. The research agent PRD predates the narrower feedback UI. The current app keeps votes pending until Generate/Update succeeds, reuses accepted context while browsing, and limits dialog output to a ranked place list. [Merged backend and agent contract](../../../docs/BACKEND_RECOMMENDATIONS_AND_AGENT.md) · [PR #15](https://github.com/isaackimmi/cmpe-256-final-project/pull/15) · [PR #16](https://github.com/isaackimmi/cmpe-256-final-project/pull/16)

## Adjacent integration work

| Work | Live head and integration status | Relevance |
| --- | --- | --- |
| Stage 1 [#5](https://github.com/isaackimmi/cmpe-256-final-project/pull/5) | `feat/p2-retrieval` at `ace2f57badb4089b3c884ccbd1cd65d04403227e`, merged by `656097fbaa5490ff9371ac608f866b2319c8f288` | Two-Tower and hybrid code and the old checkpoint are on the integration base. A serving retriever, its matching data, and checkpoint provenance still require Person 2's handoff. |
| Stage 2 [#10](https://github.com/isaackimmi/cmpe-256-final-project/pull/10), [#21](https://github.com/isaackimmi/cmpe-256-final-project/pull/21) | `feat/stage2-personalized-ranking` at `1e6726a23e755ea4c64f31d338039c734bc9e51e`, merged by `e2a5946a814e92811bb745fa4bcaa6400c4850bc`. `feature/stage2-ranking` at `2962a55d964b8f941d2aea91259f20b04b54a784`, merged by `6b8245a6de9fc7927ecaad8232fb867d7b62495e` | The newer ranking branch supplies the benchmark, run-bundle format, and planner-shaped ranker. It has zero commits unique to it relative to the integration base. |
| Real history search [#22](https://github.com/isaackimmi/cmpe-256-final-project/pull/22) and [#23](https://github.com/isaackimmi/cmpe-256-final-project/pull/23) | `feat/past-place-autocomplete` at `7eed767f13a7aa015214c0f6e33fdaa9b9ca9d06`, merged by `0a7621591d7148223f7d429c6ff546ef4c1d2492`. `feat/deploy-place-catalog` at `86cd12cc6decc6e80b5b0de1d1460197c8ff1f21`, merged by `e82566f931fd2d575d027f8ecfcb6c0245d17af1` | Search uses the cleaned POI export. The release download described as blocked in the historical #23 body is now published at the pinned URL. [Published release](https://github.com/isaackimmi/cmpe-256-final-project/releases/tag/places-2026-12-01-v1) |
| Search input focus [#24](https://github.com/isaackimmi/cmpe-256-final-project/pull/24) | `fix/search-input-focus` at `7cb4ab361e94a7ad4b58f1d5764a60c19f9305b6`, merged by `70d30b6ba01c0f9272694181b2f23784d2d091f3` | Preserves focus through autocomplete updates. This is the immediate base of #16. |
| Catalog build tooling [#20](https://github.com/isaackimmi/cmpe-256-final-project/pull/20) | Open. `chore/destination-catalog-tooling` at `6eb3212549b1924f8fd76e2e74826083e18718ad`, GitHub base `feat/sqlite-destination-catalog` | The tip commit adds offline build and verification scripts, a notebook, generated reports, and an export test. Its branch still contains two older #16 commits and split from current `main` at `65102f797ab2a60d40ed0b773db686e21e066b52`. This is a tooling follow-up for its owner to retarget. The runtime already ships the catalog. |

The proposed branch names `feat/p1-locality` and `feat/p3-ranking` in the modeling playbook were absent from the live remote listing. The matching merged work was located through #17–#19 and #10/#21. All five requested PR heads and the relevant Stage 1 and Stage 2 branches were accessible. [Modeling playbook](../../README.md) · [PR #17](https://github.com/isaackimmi/cmpe-256-final-project/pull/17) · [PR #18](https://github.com/isaackimmi/cmpe-256-final-project/pull/18) · [PR #19](https://github.com/isaackimmi/cmpe-256-final-project/pull/19)

## Overlaps and coordination

GitHub lists 1, 7, 18, 50, and 26 changed files for #12–#16 because stacked history appears in those PR diffs. Git's first-parent comparisons show 1, 6, 13, 32, and 26 changes, respectively. The shared overlap centers on the following files.

| Surface | Verified overlap | Integration consequence |
| --- | --- | --- |
| `backend/services/recommendations.py` and its tests | #13 introduces shared boundaries, #14 adds accepted-context reuse, and #16 replaces the destination lookup. #15 inherits the backend changes. | Coordinate the candidate and score interface with the backend owner. Both `recommend()` and `refine()` need the same full pool and ordering. |
| `backend/routes/recommendations.py`, `backend/schemas/recommendations.py`, `backend/services/accepted_context.py`, `backend/main.py`, `render.yaml` | #13 extracts the route work, #14 extends schemas and service startup/routing, #16 adds the destination startup check, and #23 adds the installer to the build. | Review model startup, response/source versions, token migration, dependency provisioning, and the existing catalog build sequence together. |
| `frontend/components/TripSetup.tsx`, `frontend/components/MapView.tsx`, `frontend/lib/types.ts`, `frontend/tests/itinerary.e2e.cjs` | #15 adds the itinerary workflow and #16 adjusts real destination display, map keys, and QA IDs. #22–#24 touch search behavior. | Coordinate the sample-trip seed, real POI labels, any history policy change, and E2E expectations with Person 4. The frontend already types `model_version` as a string. |
| Destination catalog and older #16 copies in #20 | The three branch-only commits include two precursors to the rebased #16; diffing the open branch from the old fork touches runtime catalog, route, README, and frontend paths also changed on `main`. | Merging the old branch tip as an integration base could reintroduce runtime overlap. Its tooling commit can be reviewed independently by its owner. |

There is no outstanding merge between the requested PRs and the recommended base. Before wiring inference, Person 1, Person 2, Person 3, and the backend/frontend owner need to agree on the artifact snapshot, supported regions, candidate contract, and session/version behavior. The necessary work is an artifact and interface handoff. [Integration plan](03_INTEGRATION_PLAN.md) · [Blockers](04_BLOCKERS_AND_DEPENDENCIES.md)
