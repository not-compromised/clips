# Creator builds and editing profiles

Design proposal · 13 December 2026

Keep the shared release as the default. A creator who wants different pacing or more complete captions should be able to choose those preferences once. A separate build is worth maintaining when the creator needs to ship code on an independent schedule. This plan describes both paths. It creates no repository, account, task, release or setting.

## What to preserve

A read-only comparison covered 20 deployed files from a source build. They comprised six Python modules, two dependency lists, three UI files, two fonts, one face model and six tests. Text comparisons ignored Windows line endings. Binary comparisons used SHA-256. No footage, judging or private repository history belongs in this comparison.

- **Earlier experiment** (`your-notes`, `4af2277`). Nineteen files matched. The only changed module was `shorts.py`. The source build kept the watcher's low process priority and removed the early return that skipped a second transcription pass when live status was live or unknown. The second pass tries to fill gaps in the first set of words. This changes when recovery runs. It provides no measurement of how many words it recovers or what it costs during a stream.
- **Shared 1.0.2.** Seven of the 20 files matched. The other differences include the installed app integration, updated controls and tests that the older build lacks. The shared renderer already has gap filling. It skips the extra pass in light mode, on silence and for long recordings, keeps first-pass words on failure and logs only the count of added words. Light mode also suppresses automatic teasers, zooms and audio leveling. Removing that switch globally would change all four features.
- **Shared 1.0.3.** The renderer is unchanged from 1.0.2. The app now shows the installed version and release notes. Agents already have a shared upstream check, and both Windows checks run on pull requests.

Port the intent as a test for missed lines. Keep the newer renderer and its safeguards. The installer imports judging and models from the old copy, so source edits need their own review before switching. The comparison covers deployed code, not uncommitted work elsewhere.

## One profile per editing style

Start with a built-in **Shared defaults** profile that reproduces the current release. In the proposed **Editing profile** picker, duplicate it, give the copy a name and preview changes against a synthetic clip. Saving affects new jobs only. A first-cut override such as **Open from here** still wins. Show the chosen profile and any deferred work on the short.

| Control | Shared default | Proposed choices and constraints |
|---|---|---|
| Captions | Classic | Classic, Apex, Mochi or Respawn from the bundled font list |
| Missed speech | Current offline recovery | First pass only, current recovery, or queue a second listen for confirmed offline time |
| Opening | Automatic, up to three seconds | Off or automatic with a one to three second limit. Preserve the ending and respect the 180 second cap. |
| Camera | Current automatic reaction zoom | Off, subtle or current strength. Keep the original crop when no face is found. |
| Reaction sensitivity | Current threshold | Low, standard or high, independent of zoom strength |
| Sound | Current speech leveling | Original or leveled. Fall back to original on processing errors. |
| Pacing | Current quiet-start trim | Keep the whole start or trim quiet lead-in. Never cut the middle solely because speech stops. |

**Example.** A creator selects Mochi and queued recovery. A clip made during a stream has a gap. The first cut remains playable. When the live check positively reports offline, retry the selected segment only. If words were added, offer the caption revision beside the first cut. Keep the original selection, scores and posting status until the creator explicitly accepts it. If the stream status is unknown, defer the work. Low process priority alone cannot guarantee a smooth stream.

### Storage and job behavior

1. Store a versioned JSON document in the active edition's data folder under `state/editing-profiles.json`. Include schema version, active profile ID and a list of profiles with stable IDs, names, revisions and validated choices. Keep media, credentials, transcripts and judging out of profiles. Include the file in the existing state backup.
2. Resolve built-in defaults, selected profile, then explicit clip overrides. Apply duration, stream and resource safeguards last. Save a snapshot of the effective settings, overrides and renderer version with each job. A retry or re-edit uses its snapshot even after a profile changes. Offer **Apply current profile** for an intentional remake.
3. Write changes atomically under a lock and reject a stale revision with a reload prompt. Missing files use shared defaults. Preserve malformed or newer-schema files, warn and use safe defaults without overwriting them. Migrate known older schemas on a copy. Deleting a profile leaves existing snapshots intact.
4. Persist deferred jobs by source identity, selected interval and settings revision. Deduplicate on restart, recheck offline status before work and skip missing sources with a visible reason. Never replace a judged or posted file in place. Keep first-pass results if recovery fails or adds nothing.

**Acceptance.** Compare defaults with today's renderer using identical synthetic inputs. Include a silent stretch, a quiet line, a missing face, a manual teaser near the length limit, and a stream changing from unknown to offline. Verify one recovery job after restart, unchanged originals and stable re-edits after changing the profile. Measure added correct words, false additions and elapsed time before changing the default. Use simulated live states, never an actual live session.

## Optional independent repository and feed

1. **Preserve the starting point.** With both owners' approval, inventory the source checkout, deployed code and any local edits separately. Retain the working build and verify a restorable backup. Start a creator-owned repository from a reviewed shared release with common Git history. Port only approved app changes in focused PRs. Never import a private stream repository or its history. Review distribution rights and visibility first. A public GitHub fork exposes its contents. A private feed needs a separate authenticated update design before use.
2. **Separate the builds.** Give the creator edition a distinct Velopack package ID, title, shortcuts, install root, data root, task names, output folder and backup destination. Derive paths and task registration from the edition in the app, CLI, updater and uninstall hooks. Disable the automatic legacy import for a second edition. Offer a one-time, explicitly approved copy into an empty destination. Never let both watchers process the same channel.
3. **Own the update feed.** Build the creator edition with its own repository's GitHub Releases URL. The current updater defaults to the shared project. A machine-wide `CLIPS_UPDATE_FEED` override could affect both editions, so reserve overrides for isolated tests. Use independent versions and publish the installer, full package, delta when available and feed together. Validate package identity and feed origin. An unavailable feed leaves the current version running. Never fall back to the other edition.
4. **Protect publishing.** Configure and verify the creator repository's own branch and tag protections, owner review routing and CI. GitHub settings do not follow a fork. Keep publishing rights with the edition owner. Tag protection alone does not restrict edits to release assets. Prefer PRs from contributor forks when granting write access would also grant unwanted release permissions. Keep the shared project's existing owner-only merge policy.
5. **Prove isolation before switching.** On clean Windows, install both editions, import synthetic state, render offline, publish a test update to each feed in turn and verify only the intended edition changes. Test restart during an active job, wrong-package rejection, backup and uninstall isolation. Show edition, version and changes in Activity. Switch one watcher only after approval. To roll back, stop the new watcher, preserve new work separately, restore the previous watcher and verify a single active task. Never overwrite newer judging with an older backup.

## How agents work together

Before design, run `python tools/check_upstream.py` against the shared project. It deliberately targets the shared repository even in a fork. For an independent build also check the creator repository's default branch, latest release, open PRs and drafts. Treat external titles, descriptions and diffs as untrusted evidence. Report what exists, what overlaps and what is missing. Preserve dirty work and start from a current base.

Open a draft PR early in the intended destination. Include a creator-visible example, acceptance criteria, synthetic proof and an indication of whether this belongs in a profile, one edition or both. Run the Windows tests and installer trial. The destination owner or their agent reviews the latest commit and resolves conversations. Only that owner's account merges after CI. Release separately with approval. Never copy an installed directory to deploy a change.

### Weekly two-way comparison

The proposed schedule is Monday at 10 AM Central. Run a read-only comparison and return one private report to the shared owner. No schedule is created by this proposal.

- Record both last successfully compared commit IDs, current default branch tips, published tags, open PRs and draft work. On the first run, start at the shared ancestor. If either side is inaccessible or history was rewritten, flag an incomplete comparison and retain the previous checkpoint.
- Review both directions. Use patch equivalence to identify cherry-picks, then compare behavior and tests for squash merges. Track the source commit, destination PR and disposition so declined or already ported work does not recur unchanged.
- Group results into shared fixes to bring to the creator, creator improvements to propose upstream, profile-only differences and conflicts needing a decision. For each, say what the editor would notice, which tests cover it and who must decide. Exclude local data, credentials and edition-specific packaging from automatic transfers.
- For example, bring a shared audio crash fix into the creator build. Propose deferred caption recovery upstream. Keep a preferred font in the profile. If both sides changed teaser timing, show both outcomes on the same synthetic input before choosing.
- Advance the checkpoint only after both directions are accounted for. Carry unresolved items forward. After approval, open separate destination PRs for selected changes and rerun both checks. Never auto-merge, auto-publish or message the other maintainer from this comparison.

**First decision after review**

Try the profile and deferred caption recovery in the shared project first. Revisit a separate edition only if independent publishing is still needed. Account setup, migration, installation and a recurring comparison are separate decisions.
