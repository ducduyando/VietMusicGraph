# The Vietnamese Music Atlas

Design proposal for VietMusicGraph. **Bản đồ Nhạc Việt** is the Vietnamese product name in the prototype. The design uses the final backend from `73bb599` and is ready for direction review.

## What changed in the journey

The browser audit at 1440 × 960 and 390 × 844 showed a G0 landing page dominated by aggregate counts, a graph thumbnail and rankings. The existing navigation can default to different snapshots by screen. Projection is missing from its frontend scope type. Graph selection already works in Cytoscape, while the Explorer primarily reads evidence from the loaded slice and the assistant only routes artist selections. The final FastAPI contracts already provide projected-edge support, incident evidence, projection controls and path IDs.

The Atlas starts from a person or question. A listener can follow a credit from a portrait to a song, then open the underlying graph edge. Graph and SNA views retain the same scope. Research remains available in the current context through **Hỏi đồ thị**.

| Product reference | Pattern to carry forward |
| --- | --- |
| Apple Music | Make Vietnamese artist imagery and releases the entry point. Keep editorial ordering independent of ranking. [Vietnamese Music editorial hub](https://music.apple.com/vn/curator/apple-music-vietnamese-music/1708558134) |
| Spotify SongDNA | Offer short, legible jumps between a person, a track and the credit that connects them. [SongDNA](https://newsroom.spotify.com/2026-03-24/songdna-announcement-beta/) |
| Linear | Expose actions where the object is selected and make the same action reachable with a keyboard. [Contextual menus and shortcuts](https://linear.app/now/invisible-details) |
| The Pudding | Give each analytical view a question to answer. Put the unit, selection and comparison next to the chart that uses them. [How Music Is Remembered](https://pudding.cool/2020/04/music-challenge/) |

## Information architecture

| Surface | Primary job | Desktop | Mobile |
| --- | --- | --- | --- |
| **Khám phá** / Discover | Find an artist or editorial route | Asymmetric hero pairs a large Vietnamese headline with one documentary image. Two reading routes sit below. Global search is always in the masthead. | Headline, portrait and routes read in sequence. Four persistent destinations sit at the bottom. Search and Hỏi stay in the masthead. |
| **Nghệ sĩ** / Artist 360° | Understand one artist through credits, career and network position | Portrait and profile lead into a relationship map, evidence rail, career list and selected credits. | Profile leads with roles and next action. Graph and keyboard-equivalent list follow. Selecting a relationship opens the bottom evidence sheet. |
| **Đồ thị** / Graph Explorer | Follow, inspect and expand a relationship | Graph stage, compact scope controls and evidence rail. Focus view can widen the stage. | The graph keeps its own touch surface. Labels appear as zoom allows. Open the equivalent list to navigate with a keyboard. |
| **Atlas mạng** / Network Atlas | Compare artists, communities and graph versions | One ranking story and one G0/G2 comparison, with community drill-down below. | Metrics and comparisons stack. Ranking rows stay readable at 390 px. |
| **Hỏi đồ thị** / GraphRAG | Ask a scoped question and check the answer | Answer and sources sit side by side with selected paths below. | Read the answer and sources in order, then inspect the path on the graph. |

## Visual and interaction system

- **Palette**. Paper `#F4F1E8`, sheet `#FFFCF4`, ink `#25251F`, muted text `#5D5A4D`, graphite map `#302F27`, acid lime `#D7F942`. Lime identifies the primary action, active route or selected graph path and pairs with a label, underline or outline.
- **Typography**. Bricolage Grotesque for the masthead, feature type and story titles. Be Vietnam Pro for prose, numbers, navigation and controls. Both families use local Vietnamese and Latin font subsets. Verify diacritics with names such as Hoàng Thùy Linh and Mỹ Tâm.
- **Composition**. Full bleed within an editorial frame, a 12-column desktop system and a single mobile reading column. Graphite defines the graph workspace. Hairlines and whitespace organize content. Use graduated corner radii for controls, images and the feature frame.
- **Scope**. The default API tuple is `G2_TOPIC + working + music_credit`; its canonical snapshot ID is `career-relations-full-inference-g2`. Preserve the tuple across routes. Treat KG traversal as a local mode inside that tuple. Changing the tuple cancels stale requests and clears projection-specific selections. G0/G2 comparison queries each snapshot using the current policy and projection. Treat unavailable tables as explicit empty or error states.
- **Keyboard**. Ctrl/Cmd+K opens search. Arrow keys move through matches, Enter opens and Esc closes. Use native controls for scope and filters and a node/edge list alongside the canvas. The production interaction spec adds a contextual menu reachable by right-click, keyboard Menu or Shift+F10, with arrow navigation and focus restoration.
- **Motion**. Preserve positions on expansion and keep camera motion tied to user intent. Consider a native View Transition only for portrait-to-profile navigation. Use Motion for a sheet transition only if native behavior is insufficient. Honor reduced motion by skipping animation and the camera tween.
- **Evidence**. Lime selection carries no validation meaning. Render source-supported, inferred and human-reviewed states from the API. Keep source rights visible as separate metadata. Node source links are citations to records. A projected edge opens its supporting KG edges before showing their quotations and source links. An unavailable quote needs an explicit empty state.

## Reusable components for production

| Component | Responsibility |
| --- | --- |
| Atlas shell, ScopeBar, SearchDialog | Route state, applied scope, keyboard entry and focus restoration. |
| EditorialFeature, ArtistIdentity, CreditList | Portrait rights and attribution, profile heading, exact credit relationships. |
| GraphViewport, SemanticLabelLayer, GraphAccessibleList | Cytoscape adapter, stable expansion, focus, zoom breakpoints, keyboard equivalents. |
| EvidenceInspector, SourceLink, RelationshipStatus | Fetch details by node/edge ID, separate projection from KG evidence, render validated URLs only. |
| StoryMetric, RankingRows, CommunityReader | Query-backed ranking, k-core and comparison with unit and scope visible. |
| QuestionComposer, AnswerEvidence, PathSelector | Preserve current scope, handle fallback and abstention, highlight the exact backend path IDs. |

## Journeys and acceptance gates

| Journey | Acceptance before moving to the next screen |
| --- | --- |
| **1. Discover**. Start on G2, open the tlinh feature, or search for another artist. | Search uses the applied scope while typing and on Enter. Escape returns focus. Editorial order is not sold as popularity. Portrait credits and rights survive desktop and mobile layouts. Missing media has a typographic fallback. |
| **2. Artist 360°**. Open a credit, career relation or neighbor. | Profile, metrics and related edges agree on scope. Source links come from backend records. A projected credit exposes at least its backend support list or an explicit empty state. Identity links and inferred states retain their original meaning. |
| **3. Graph Explorer**. Expand a node, inspect a projected edge and follow a supporting KG edge. | Stable IDs preserve existing nodes and camera position. Back/forward restores the relevant neighborhood and selection. Semantic zoom reduces label density. Keyboard users can select, focus, expand and inspect the same objects. Touch targets and sheet focus work at 390 px. |
| **4. Network Atlas**. Switch metric, set a minimum k-core, then compare G0/G2 and open a community. | Comparisons share metric, policy and projection. No silent fallback when an analytical table is missing. Numbers and membership match the scoped API. Comparison and filtering remain keyboard accessible. |
| **5. GraphRAG**. Ask a question about the selected artist, choose a path and inspect the cited edge. | Select a path and verify that the highlighted entity and edge IDs match the response. Open citations from returned URLs. Show fallback and insufficient-evidence states explicitly. Switching scope clears the old answer and stale highlights. |

After direction approval, implement and test one screen at a time in that order. Continue with Artist 360° only after the Discover gate. The React, Vite, Cytoscape and FastAPI production architecture remains the implementation target.

## Local preview

The prototype is an isolated review surface. Its interaction samples use the local backend. It includes scoped search, a tlinh profile, graph expansion and contextual node actions, evidence and supporting edges, metric and core filters, a G0/G2 comparison, community selection, and citation/path selection. Full graph-history restoration, menu arrow-key navigation, production route synchronization and mobile inspector focus management are acceptance criteria for production.

1. Start the official application API following the [frontend handover at 73bb599](https://github.com/ducduyando/VietMusicGraph/blob/73bb599/docs/FRONTEND_HANDOVER.md). For the local preview, run the API on loopback port 8765 and set its official G2 data configuration. The review used deterministic fallback with the model disabled.
2. From the repository root, with the frontend dependencies installed, run `python docs/design/vietnamese-music-atlas/preview.py`. The helper defaults to port 8766 and proxies the loopback API on port 8765. Use `--api-port` if needed. Use `--cytoscape PATH` to point to `cytoscape.min.js` from a separate official checkout.
3. Open [the local prototype](http://127.0.0.1:8766/). The review surface, graph data and evidence stay on loopback.

Use the live review surface for desktop and mobile, including Discover and Artist 360°.

The local review surface references profile artwork directly from the official artist pages below. The artwork stays in its original colors. A name tile appears if the source image fails to load. These are media credits, separate from the backend evidence trail. Platform artwork is referenced remotely and is not bundled into the workspace.

| Artist | Official profile |
| --- | --- |
| tlinh | [Official YouTube artist channel](https://www.youtube.com/@tlinhofficial) |
| Suboi | [Apple Music artist profile](https://music.apple.com/vn/artist/suboi/400263502) |
| Hoàng Thùy Linh | [Apple Music artist profile](https://music.apple.com/vn/artist/ho%C3%A0ng-th%C3%B9y-linh/385693827) |
| Mỹ Tâm | [Apple Music artist profile](https://music.apple.com/vn/artist/m%E1%BB%B9-t%C3%A2m/1492507625) |
