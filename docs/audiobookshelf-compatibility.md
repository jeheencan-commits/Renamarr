# Audiobookshelf compatibility validation record

**Status:** Folder-tree layout compatibility is manually verified by the project owner. Live ABS server/API behavior for book naming and chapter ordering remains unverified; automated application tests are the evidence available for those code paths.

**Reason:** The project owner has no Audiobookshelf instance available to connect to this development workflow and has directed development to proceed without waiting for live ABS checks. No ABS server response, library scan, or playback result is claimed.

## Disposition

| Check | Area | Current disposition |
| --- | --- | --- |
| T2 | Book/audiobook naming behavior specified in the developer handover plan | Waived as untestable in the current environment. Automated book parser, naming, and workflow tests are the substitute evidence; live ABS interpretation remains unverified. |
| T3 | Chapter/part naming and ordering behavior specified in the developer handover plan | Waived as untestable in the current environment. Automated multi-file, tag-order, natural-order, gap-warning, and reversible workflow tests are the substitute evidence; live ABS ordering remains unverified. |
| T4 | Folder-tree layout produced by the Folder Tree Builder | Owner-verified: the project owner manually checked the planned folder tree and confirmed that it works with Audiobookshelf. This is a manual layout verification, not a live ABS server/API test. Automated tree planning, collision, same-device, apply, and nested-folder Undo tests provide additional application evidence. |

T2/T3 remain waived external checks, **not** evidence that Audiobookshelf accepted the formats. T4 is separately owner-verified by manual inspection of the resulting folder tree.

## Current conservative conventions

The application retains the approved project conventions:

- Standalone books use the `Author/Title/Title.m4b` folder/file pattern (with the actual source extension retained).
- Series books are organised beneath author and series folders, with a book-specific folder and filename.
- Multi-file audiobook parts use `Part NN`, padded consistently within a book. Disc/track tags take precedence; natural filename ordering is the fallback. Gaps remain warnings.
- Dates displayed and stored by Renamerr use `yyyy-mm-dd`.
- The Folder Tree Builder plans the full target tree before changes. Apply uses the shared journaled executor; Undo must restore both files and removed source folders.
- Existing destinations are never overwritten and cross-volume moves are refused.

These conventions are application requirements and test targets; they are not represented as live-ABS-certified naming rules.

## Automated evidence already present in the repository

Relevant automated coverage includes:

- Book parser and metadata tests.
- Series-book decimal numbering and standalone-book naming.
- 24-part audiobook chapter naming and multi-disc tag ordering/gap warnings.
- Standalone and series book folder-tree generation.
- Manual grouping correction persistence across service instances.
- Tree-plan collision and outside-root rejection, same-device refusal, unknown-extra review, apply, and nested-folder Undo.
- GUI Library Organizer preview/apply and Book Grouping Split/Merge interactions.

The latest verified full CI run before this documentation-only record was GitHub Actions run #649 on commit `e176751`: success. The preceding code-validation run #648 reported 442 passed, 1 skipped, with the parser bake-off and Ruff passing.

## Release caveat

Do not describe T2/T3 as passed or Audiobookshelf as live-server/API-tested. The project owner has manually verified the Folder Tree Builder's planned layout (T4). Before a large real-library migration, the owner should still try a small representative sample in their own ABS library and confirm actual grouping/order. If ABS interprets a layout differently, adjust the relevant naming setting or template and keep the operation reversible. This caveat does not block continued implementation or Linux packaging work.
