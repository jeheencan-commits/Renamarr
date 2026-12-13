"""Plain-English user-facing messages for the Renamerr application."""

MESSAGES = {
    "step_add": "1  Add",
    "step_review": "2  Review",
    "step_apply": "3  Apply",
    "add_title": "Add media folders",
    "drop_hint": "Drop folders here, or choose Add Folder.",
    "type_label": "Type:",
    "add_folder": "Add Folder…",
    "remove_selected": "Remove Selected",
    "scan_folders": "Scan Folders",
    "folder_dialog": "Add media folder",
    "review_select_all": "Select All",
    "review_select_none": "Select None",
    "review_only_green": "Only Green",
    "review_step_by_step": "Step-by-step",
    "review_search_again": "Search again…",
    "review_details_hint": "Select an item to see its match and review notes.",
    "review_no_match": "No confirmed match",
    "apply_title": "Apply changes",
    "apply_empty_summary": "No rename plan is ready.",
    "undo_last_batch": "Undo Last Batch",
    "apply_changes": "Apply Approved Changes",
    "rename_preview_tab": "Rename preview",
    "metadata_checks_tab": "Metadata checks",
    "media_types": ("Auto", "Movies", "TV", "Books", "Audiobooks"),
    "scan_running": "Scanning folders. No files will be changed.",
    "scan_failed": "Folder scan failed. No files were changed.",
    "no_plan_ready": "No rename plan is ready yet. Confirm the matches before applying changes.",
    "scan_summary": "Scanned {count} supported media files. No files changed.",
    "plan_ready": "{count} operations are ready. Review the names and selections before applying.",
    "no_checked_items": "Select at least one green item before applying changes.",
    "confirm_apply": (
        "Apply {count} file and folder changes? Existing files will never be overwritten."
    ),
    "apply_success": "Applied {count} operations. You can undo this batch.",
    "apply_blocked": "Safety checks stopped the batch before any files were changed.",
    "undo_success": "The selected batch was undone.",
    "undo_running": "Undoing the selected batch…",
    "audit_title": "Library Audit",
    "audit_tools_menu": "Tools",
    "audit_action": "Library Audit…",
    "audit_year_unknown": "year unknown",
    "audit_scan_first": "Scan a library folder before running the audit.",
    "audit_running": "Auditing the selected library…",
    "audit_complete": "Library audit complete: {count} findings.",
    "audit_fix_running_summary": "Applying {count} audit fixes.",
    "audit_fix_running": "Applying approved audit fixes…",
    "audit_summary": "{count} audit findings. Fixes are previewed before any files change.",
    "audit_headers": ("Code", "Severity", "Location", "Finding", "Suggested action", "Fix"),
    "audit_completeness_title": "Episode Completeness",
    "audit_completeness_headers": ("Show", "Season", "Aired", "Found", "Missing"),
    "audit_completeness_button": "Completeness report",
    "audit_preview_fix_button": "Preview fix",
    "audit_close": "Close",
    "audit_library_location": "Library",
    "audit_style_double_spaces": "double spaces",
    "audit_style_curly_quotes": "curly quotes",
    "audit_style_trailing_dot": "trailing dot or space",
    "audit_style_mixed_separators": "mixed separators",
    "audit_style_illegal_chars": "illegal filename characters",
    "audit_fix_preview_title": "Preview Audit Fix",
    "audit_current_name": "Current name",
    "audit_proposed_name": "Proposed name",
    "audit_no_safe_fix": "No safe automatic fix",
    "audit_already_matches": "This item already matches the current naming rules.",
    "audit_none_missing": "None",
    "audit_au001_message": "Current name: {current}; expected: {expected}.",
    "audit_au001_suggestion": "Build a preview plan to rename this item to the current template.",
    "audit_au002_message": (
        "Duplicate episode S{season:02d}E{episode:02d} for {series} ({year}): {others}."
    ),
    "audit_au002_suggestion": (
        "Choose which duplicate file to keep; Renamerr will not delete either file."
    ),
    "audit_au003_message": (
        "Season {season:02d} is missing {missing}. "
        "{present} of {aired} aired episodes found."
    ),
    "audit_au003_suggestion": (
        "Review the missing episode list; unaired episodes are not counted."
    ),
    "audit_au004_message": (
        "Season folder format differs from the current setting. "
        "Current: {current}; expected: {expected}."
    ),
    "audit_au004_suggestion": "Build a preview plan to update this season folder.",
    "audit_au005_message": "Filename style issue: {problems}.",
    "audit_au005_suggestion": (
        "Use the current filename style settings to normalize this name."
    ),
    "audit_manual_fix_error": (
        "This audit finding needs a user decision and cannot be fixed automatically."
    ),
    "audit_stale_error": (
        "The item no longer has a safe expected name. Rescan the library."
    ),
    "audit_style_fix_error": (
        "The current filename style would leave this name empty. Rename it manually."
    ),
    "audit_completeness_unavailable": "Completeness data could not be loaded for {show}.",
    "audit_completeness_suggestion": (
        "Check the TMDb connection and try the audit again."
    ),
    "video_tree_tv_identity": (
        "A TV season needs a confirmed series, first-air year and season number."
    ),
    "video_tree_season_year_conflict": (
        "Episodes in one season have conflicting season-year values."
    ),
    "tree_root_symlink": "Choose the real library folder, not a symbolic link.",
    "tree_invalid_target_path": "A target folder cannot contain parent-folder references.",
    "tree_different_devices": (
        "These folders are on different drives. Move them onto the same drive first."
    ),
    "tree_target_outside_root": "A target folder must be inside the selected library root.",
    "tree_missing_source": (
        "A source file is no longer in the scanned folder. Rescan before planning."
    ),
    "tree_duplicate_source": "A file was assigned to more than one library unit.",
    "tree_invalid_target_name": "A target filename cannot contain folder separators.",
    "tree_target_collision": "A file with this name already exists in the target folder.",
    "tree_case_only_folder": (
        "Reusing existing folder '{existing}' instead of '{requested}' "
        "because names differ only by case."
    ),
    "tree_ambiguous_folder": "More than one existing folder matches this target name.",
    "tree_unknown_extra": "Choose whether to move, leave, or skip this extra file.",
    "tree_invalid_extra_choice": "Choose Move with book, Leave, or Skip for each extra file.",
    "tree_rmdir_confirmation": (
        "This plan will remove source folders after moving their files. "
        "Confirm this before applying."
    ),
    "tree_extra_skipped": "An extra file was skipped and will remain in its source folder.",
    "sc001_author_folder_audio": "An audio file sits directly inside an author folder.",
    "sc002_multiple_single_file_books": "{count} single-file books share one folder.",
    "sc003_series_folder_mismatch": (
        "The series folder name does not match the series name on its book folders."
    ),
    "sc004_chapter_track_gap": "This multi-file book has gaps in its track numbers.",
    "sc005_similar_author_folders": (
        "Author folders '{first}' and '{second}' have very similar names."
    ),
    "sc006_wrong_book_depth": (
        "This book folder is at the wrong depth; check its author and series folders."
    ),
    "sc001_author_folder_audio_suggestion": "Create a book folder beneath the author folder.",
    "sc002_multiple_single_file_books_suggestion": "Give each single-file book its own folder.",
    "sc003_series_folder_mismatch_suggestion": (
        "Rename or merge the series folder after reviewing the book identities."
    ),
    "sc004_chapter_track_gap_suggestion": (
        "Review chapter ordering and missing tracks before applying changes."
    ),
    "sc005_similar_author_folders_suggestion": (
        "Review the author names and merge only if they identify the same author."
    ),
    "sc006_wrong_book_depth_suggestion": (
        "Use Author/Series/Book for series titles or Author/Book for standalone titles."
    ),
    "library_organizer_op_move": "Move",
    "library_organizer_op_mkdir": "Create folder",
    "library_organizer_op_rmdir": "Remove empty folder",
    "library_organizer_confirmation_required": "Confirmation required",
    "library_organizer_column_operation": "Operation",
    "library_organizer_column_source": "Source",
    "library_organizer_column_destination": "Destination",
    "library_organizer_column_details": "Details",
    "library_organizer_media_count": "{count} media files",
    "library_organizer_choose_root": "Choose an existing library root folder.",
    "library_organizer_batch_label": "Renamerr library organization",
    "library_organizer_title": "Library Organizer",
    "library_organizer_root": "Library root",
    "library_organizer_browse": "Browse…",
    "library_organizer_preview": "Build tree preview",
    "library_organizer_apply": "Apply organization",
    "library_organizer_remove_empty": "Remove empty source folders (requires confirmation)",
    "library_organizer_preview_first": "Build a tree preview before applying.",
    "library_organizer_unassigned_extra": (
        "This extra file shares a folder with multiple units and was left in place "
        "because its destination is ambiguous."
    ),
    "library_organizer_ready": "{count} library units are ready.",
    "library_organizer_no_units": (
        "No confirmed movie, TV-season, or book units are ready to organize."
    ),
    "library_organizer_conflicts": "Resolve the red conflicts before applying this plan.",
    "library_organizer_unknown": "Choose Move with book, Leave, or Skip for each extra file.",
    "library_organizer_applied": (
        "Library organization completed. The batch is available in Undo history."
    ),
    "library_organizer_failed": "Library organization could not be completed.",
    "library_organizer_running": "Applying the library organization plan…",
    "library_organizer_action": "Library Organizer…",
    "library_organizer_extra_file": "Extra file",
    "library_organizer_extra_owner": "Associated unit",
    "library_organizer_extra_action": "Action",
    "library_organizer_choose_action": "Choose…",
    "library_organizer_move_extra": "Move with book",
    "library_organizer_leave_extra": "Leave",
    "library_organizer_skip_extra": "Skip",
    "library_organizer_auto_label": "Automatic",
    "book_grouping_auto_label": "Automatic",
    "book_grouping_manual_split_label": "Manual split",
    "book_grouping_manual_merge_label": "Manual merge",
    "book_grouping_multi_file_label": "Multi-file book",
    "book_grouping_single_file_label": "Single-file book",
    "book_grouping_dialog_title": "Book Grouping Corrections",
    "book_grouping_library_root": "Library root",
    "book_grouping_source_folder": "Source folder",
    "book_grouping_browse": "Browse…",
    "book_grouping_scan": "Scan folders",
    "book_grouping_directory": "Source directory",
    "book_grouping_files": "Files",
    "book_grouping_decision": "Grouping decision",
    "book_grouping_confidence": "Confidence",
    "book_grouping_split_button": "Split into separate books",
    "book_grouping_merge_button": "Merge as one book",
    "book_grouping_reset_button": "Use automatic grouping",
    "book_grouping_action": "Book Grouping Corrections…",
    "book_grouping_scan_first": "Choose a library root and source folder, then scan.",
    "book_grouping_select_directory": "Select a source-directory row first.",
    "book_grouping_saved": "The grouping choice has been saved.",
    "book_grouping_no_files": "No supported book or audiobook files were found.",
    "book_grouping_manual_split": (
        "This directory was previously marked as separate single-file books."
    ),
    "book_grouping_manual_merge": (
        "This directory was previously marked as one multi-file book."
    ),
    "book_grouping_single_file_review": (
        "A single-file audiobook is mixed with other audio files; "
        "review their separation."
    ),
    "book_grouping_distinct_albums": "Distinct album tags indicate separate books.",
    "book_grouping_no_track_tags": (
        "No track-number tags were found; decide whether these files form one book."
    ),
    "book_grouping_missing_tracks": (
        "Some chapter track numbers are missing; review the natural filename fallback."
    ),
    "book_grouping_missing_identity": (
        "One or more chapter files still need a confirmed title or author."
    ),
    "book_plan_conflicting_series": (
        "Files in this group have conflicting series names. Confirm the correct series."
    ),
    "book_plan_conflicting_number": (
        "Files in this group have conflicting series numbers. Confirm the correct book number."
    ),
    "book_plan_missing_identity": (
        "A book needs a confirmed title and author before it can be renamed."
    ),
    "book_plan_missing_source": (
        "One or more book files are no longer in the scanned folder. Rescan before planning."
    ),
    "book_plan_mixed_folders": (
        "All files in one book group must be in the same source folder."
    ),
    "book_plan_duplicate_file": "A file was assigned to more than one book group.",
    "book_plan_single_file_count": (
        "A single-file book group must contain exactly one file."
    ),
    "book_plan_track_gap": "Track-number gap{disc}: missing {missing}. Review chapter order.",
    "hardcover_token_action": "Hardcover API token…",
    "hardcover_token_title": "Hardcover API token",
    "hardcover_token_prompt": (
        "Paste your Hardcover API token. Renamerr stores it only in your "
        "operating system's credential store when available."
    ),
    "hardcover_token_saved_title": "Hardcover token saved",
    "hardcover_token_saved": "The token was saved in your OS credential store.",
    "hardcover_quota_exceeded": (
        "Hardcover daily request limit reached ({limit:,}). "
        "Try again after the UTC day resets."
    ),
    "hardcover_token_session_title": "Token for this session",
    "hardcover_token_session": (
        "Secure credential storage is unavailable. The token will be kept "
        "in memory until Renamerr closes; it was not written to a settings file."
    ),
    "metadata_tab_intro": (
        "Use the Add step to choose folders. Select a video here to check its match; "
        "no files change during review."
    ),
}
